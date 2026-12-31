"""Private Dafeilong credentials. Never print or return secrets through MCP."""
import ctypes
import getpass
import json
import os
import stat
import tempfile
import warnings
from pathlib import Path

KEY_FILE = 'credentials.dat'
KEY_ENV = 'DFL_IMAGE_API_KEY'
PAID_ENV = 'DFL_IMAGE_ALLOW_PAID'


class CredentialError(RuntimeError):
    pass


class CredentialAccessDenied(CredentialError):
    pass


def require_standard_user():
    # Elevated writes can leave Administrators as owner under OWNER RIGHTS ACLs.
    if os.name == 'nt' and ctypes.WinDLL('shell32').IsUserAnAdmin():
        raise CredentialError('Use a non-administrator PowerShell under the same Windows '
                              'account as Codex. No changes made.')


def is_link(path):
    path = Path(path)
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, 'st_file_attributes', 0) & 0x400
    )


def _dpapi(data, decrypt=False):
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [('cbData', wintypes.DWORD),
                    ('pbData', ctypes.POINTER(ctypes.c_ubyte))]

    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p,
                         ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                         wintypes.DWORD, ctypes.POINTER(Blob)]
    function.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    result = Blob()
    try:
        # CRYPTPROTECT_UI_FORBIDDEN. Deliberately omit LOCAL_MACHINE.
        if not function(ctypes.byref(source), None, None, None, None, 1,
                        ctypes.byref(result)):
            raise CredentialError('Windows DPAPI operation failed for this user.')
        return ctypes.string_at(result.pbData, result.cbData)
    finally:
        ctypes.memset(buf, 0, len(data))
        if result.pbData:
            ctypes.memset(result.pbData, 0, result.cbData)
            kernel.LocalFree(ctypes.cast(result.pbData, ctypes.c_void_p))


def _check_root(root):
    root = Path(root)
    if is_link(root) or not root.is_dir():
        raise CredentialError('Invalid private installation directory.')
    if os.name != 'nt':
        info = root.stat()
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
            raise CredentialError('Private installation directory must belong to you and have mode 0700.')
    return root


def _check_file(path):
    if is_link(path):
        raise CredentialError('Refusing a linked credential file.')
    if path.exists():
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 65536:
            raise CredentialError('Invalid credential file.')
        if os.name != 'nt' and (info.st_uid != os.getuid() or
                               stat.S_IMODE(info.st_mode) & 0o077):
            raise CredentialError('Credential file must belong to you and have mode 0600.')


def _valid_key(key):
    return (isinstance(key, str) and 1 <= len(key) <= 8192 and
            all(33 <= ord(ch) <= 126 for ch in key))


def save(root, key, allowed):
    root = _check_root(root)
    if not _valid_key(key) or type(allowed) is not bool:
        raise CredentialError('Invalid API key or permission value.')
    path = root / KEY_FILE
    _check_file(path)
    payload = json.dumps({'version': 1, 'key': key, 'paid': allowed},
                         separators=(',', ':')).encode('utf-8')
    if os.name == 'nt':
        payload = b'DFL-DPAPI-1\n' + _dpapi(payload)
    else:
        payload = b'DFL-PRIVATE-1\n' + payload
    fd, temporary = tempfile.mkstemp(prefix='.dfl-secret-', dir=root)
    try:
        with os.fdopen(fd, 'wb') as stream:
            if os.name != 'nt':
                os.fchmod(stream.fileno(), 0o600)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        _check_file(path)
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def read_saved(root):
    try:
        return _read_saved(root)
    except PermissionError:
        raise CredentialAccessDenied('Access denied to the local credential store. '
                                     'Check its owner and permissions under the Codex account.') from None


def _read_saved(root):
    root = _check_root(root)
    path = root / KEY_FILE
    _check_file(path)
    if not path.exists():
        return None, False
    try:
        header, payload = path.read_bytes().split(b'\n', 1)
        if os.name == 'nt' and header == b'DFL-DPAPI-1':
            payload = _dpapi(payload, decrypt=True)
        elif os.name != 'nt' and header == b'DFL-PRIVATE-1':
            pass
        else:
            raise CredentialError('Credential format does not match this operating system.')
        record = json.loads(payload)
        if (record.get('version') != 1 or not _valid_key(record.get('key')) or
                type(record.get('paid')) is not bool):
            raise ValueError
        return record['key'], record['paid']
    except (CredentialError, PermissionError):
        raise
    except Exception:
        raise CredentialError('Cannot read the private credential file. Set the key again.') from None


def resolve(root):
    # Environment keys never inherit consent from a different saved account.
    if KEY_ENV in os.environ:
        key = os.environ[KEY_ENV].strip()
        if not key:
            return None, False
        if not _valid_key(key):
            raise CredentialError('Invalid DFL_IMAGE_API_KEY.')
        return key, os.environ.get(PAID_ENV) == '1'
    key, allowed = read_saved(root)
    if PAID_ENV in os.environ and os.environ[PAID_ENV] != '1':
        allowed = False
    return key, allowed


def set_interactive(root):
    import sys
    root = _check_root(root)
    if any((directory / '.git').exists() for directory in (root, *root.parents)):
        raise CredentialError('Do not store credentials inside a Git working tree.')
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise CredentialError('Run set-key yourself in an interactive terminal with hidden input.')
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        try:
            key = getpass.getpass('Dafeilong image-enabled API key (hidden): ').strip()
        except getpass.GetPassWarning:
            raise CredentialError('Hidden input is unavailable. No key was stored.') from None
    if not _valid_key(key):
        raise CredentialError('Invalid or empty API key. No changes made.')
    print('Image requests send prompts to ccc.caizhiyuanyuan.top and may incur charges.')
    print('Type ALLOW to authorize paid image calls for eligible tasks until revoked.')
    print('Any other answer saves the key with paid generation disabled.')
    allowed = input('Permission: ').strip() == 'ALLOW'
    save(root, key, allowed)
    print('Private key saved. Paid generation ' + ('enabled.' if allowed else 'disabled.'))


def disable(root):
    key, _ = read_saved(root)
    if key:
        save(root, key, False)
    print('Saved paid permission disabled. Environment overrides must be removed separately.')


def clear(root):
    root = _check_root(root)
    path = root / KEY_FILE
    _check_file(path)
    if path.exists():
        path.unlink()
    print('Saved credential removed. Environment variables were not changed.')
