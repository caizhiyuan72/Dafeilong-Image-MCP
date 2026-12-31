"""Private Dafeilong credentials. Never print or return secrets through MCP."""
import ctypes
import getpass
import http.client
import ipaddress
import json
import os
import re
import stat
import tempfile
import warnings
from contextlib import closing
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import urlsplit

KEY_FILE = 'credentials.dat'
KEY_ENV = 'DFL_IMAGE_API_KEY'
PAID_ENV = 'DFL_IMAGE_ALLOW_PAID'
DEFAULT_BASE_URL = 'https://ccc.caizhiyuanyuan.top/v1'
DEFAULT_MODEL = 'gpt-image-2.6-1k'
MAX_MODEL_LENGTH = 256
MAX_LIST_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class Config:
    key: str | None = field(repr=False)
    paid: bool
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL

    @property
    def public_model(self):
        return '[redacted]' if self.key and self.key in self.model else self.model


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


def normalize_base_url(value):
    error = 'Invalid Base URL. Use HTTPS or loopback HTTP without credentials, query or fragment.'
    if (not isinstance(value, str) or not 1 <= len(value) <= 2048 or
            not value.isascii() or not value.isprintable() or
            any(ch in value for ch in ' \\@?#%')):
        raise CredentialError(error)
    try:
        url = urlsplit(value)
        host = url.hostname or ''
        port = url.port
    except ValueError:
        raise CredentialError(error) from None
    if url.scheme not in ('https', 'http') or not host or port == 0:
        raise CredentialError(error)
    authority = '[' + host + ']' if ':' in host else host
    if port is not None:
        authority += ':' + str(port)
    if authority != url.netloc.lower():
        raise CredentialError(error)
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        if (len(host) > 253 or any(not re.fullmatch(
                r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
                for label in host.split('.'))):
            raise CredentialError(error) from None
        loopback = host == 'localhost'
    if url.scheme == 'http':
        if not loopback:
            raise CredentialError(error)
        # Pin plaintext localhost to a literal loopback address.
        if host == 'localhost':
            authority = '127.0.0.1' + (':' + str(port) if port is not None else '')
    path = url.path
    if (not re.fullmatch(r"[A-Za-z0-9._~!$&'()*+,;=:/-]*", path) or
            '//' in path or any(part in ('.', '..') for part in path.split('/'))):
        raise CredentialError(error)
    path = path.rstrip('/') or '/v1'
    result = url.scheme + '://' + authority + path
    if len(result) > 2048:
        raise CredentialError(error)
    return result


def _valid_model(model):
    return (isinstance(model, str) and 1 <= len(model) <= MAX_MODEL_LENGTH and
            model.isprintable() and model == model.strip())


def _model_ids(document, key):
    data = document.get('data') if isinstance(document, dict) else None
    if not isinstance(data, list):
        return []
    result = []
    seen = set()
    for item in data:
        model = item.get('id') if isinstance(item, dict) else None
        if (not _valid_model(model) or model in seen or key in model):
            continue
        seen.add(model)
        result.append(model)
    return result


def fetch_models(base_url, key):
    # Direct connections have no redirect, proxy, netrc or retry handling.
    url = urlsplit(normalize_base_url(base_url))
    if not _valid_key(key):
        raise CredentialError('Invalid API key.')
    connection = (http.client.HTTPSConnection if url.scheme == 'https'
                  else http.client.HTTPConnection)
    try:
        with closing(connection(url.hostname, url.port, timeout=15)) as client:
            client.request('GET', url.path + '/models', headers={
                'Authorization': 'Bearer ' + key,
                'Accept': 'application/json',
                'Accept-Encoding': 'identity',
                'Connection': 'close',
            })
            with closing(client.getresponse()) as response:
                if response.status != 200:
                    return []
                raw = response.read(MAX_LIST_BYTES + 1)
                if len(raw) > MAX_LIST_BYTES:
                    return []
        return _model_ids(json.loads(raw.decode('utf-8-sig')), key)
    except (OSError, http.client.HTTPException, ValueError, RecursionError, OverflowError):
        # Suppress response bodies, exception details and authentication data.
        return []


def _looks_like_image(model):
    name = model.casefold()
    return any(token in name for token in (
        'image', 'dall-e', 'dalle', 'flux', 'stable-diffusion',
        'sdxl', 'midjourney', 'imagen', 'seedream', '文生图', '绘图'))


def choose_model(models, base_url, key):
    candidates = [model for model in models if _looks_like_image(model)]
    visible = candidates or models
    if not models:
        print('No usable model list. Discovery may be unsupported or unavailable.')
    elif not candidates:
        print('No image-like names found. Showing all available IDs.')
    print('Model names do not confirm image support, access or pricing.')
    while visible:
        print('Image-like names (unverified):' if visible is candidates else 'All model IDs:')
        for number, model in enumerate(visible, 1):
            print(f'{number}. {model}')
        choice = input('Model number, A for all, M for manual entry: ').strip().lower()
        if choice == 'a':
            visible = models
            continue
        if choice == 'm':
            break
        if choice.isascii() and choice.isdecimal() and len(choice) <= 9:
            number = int(choice)
            if 1 <= number <= len(visible):
                return visible[number - 1]
        print('Enter a displayed number, A or M.')
    default = DEFAULT_MODEL if base_url == DEFAULT_BASE_URL else None
    while True:
        hint = ' [' + default + ']' if default and key not in default else ''
        model = input('Manual image model ID' + hint + ': ')
        if not model and hint:
            model = default
        if _valid_model(model) and key not in model:
            return model
        print('Enter a valid model ID of up to 256 printable characters.')


def save(root, key, allowed, base_url=DEFAULT_BASE_URL, model=DEFAULT_MODEL):
    root = _check_root(root)
    if not _valid_key(key) or type(allowed) is not bool:
        raise CredentialError('Invalid API key or permission value.')
    base_url = normalize_base_url(base_url)
    if not _valid_model(model):
        raise CredentialError('Invalid image model ID.')
    path = root / KEY_FILE
    _check_file(path)
    payload = json.dumps({'version': 2, 'key': key, 'paid': allowed,
                          'base_url': base_url, 'model': model},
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
    config = read_saved_config(root)
    return config.key, config.paid


def read_saved_config(root):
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
        return Config(None, False)
    try:
        header, payload = path.read_bytes().split(b'\n', 1)
        if os.name == 'nt' and header == b'DFL-DPAPI-1':
            payload = _dpapi(payload, decrypt=True)
        elif os.name != 'nt' and header == b'DFL-PRIVATE-1':
            pass
        else:
            raise CredentialError('Credential format does not match this operating system.')
        record = json.loads(payload)
        if (not isinstance(record, dict) or type(record.get('version')) is not int or
                not _valid_key(record.get('key')) or type(record.get('paid')) is not bool):
            raise ValueError
        if record['version'] == 1:
            return Config(record['key'], record['paid'])
        if record['version'] != 2 or not _valid_model(record.get('model')):
            raise ValueError
        base_url = normalize_base_url(record['base_url'])
        if base_url != record['base_url']:
            raise ValueError
        return Config(record['key'], record['paid'], base_url, record['model'])
    except (CredentialError, PermissionError):
        raise
    except Exception:
        raise CredentialError('Cannot read the private credential file. Set the key again.') from None


def resolve(root):
    config = resolve_config(root)
    return config.key, config.paid


def resolve_config(root):
    # Select the entire credential record from exactly one source.
    if KEY_ENV in os.environ:
        key = os.environ[KEY_ENV].strip()
        if not key:
            return Config(None, False)
        if not _valid_key(key):
            raise CredentialError('Invalid DFL_IMAGE_API_KEY.')
        return Config(key, os.environ.get(PAID_ENV) == '1')
    config = read_saved_config(root)
    if PAID_ENV in os.environ and os.environ[PAID_ENV] != '1':
        return replace(config, paid=False)
    return config


def set_interactive(root):
    import sys
    root = _check_root(root)
    if any((directory / '.git').exists() for directory in (root, *root.parents)):
        raise CredentialError('Do not store credentials inside a Git working tree.')
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise CredentialError('Run set-key yourself in an interactive terminal with hidden input.')
    value = input('OpenAI-compatible Base URL [' + DEFAULT_BASE_URL + ']: ')
    base_url = normalize_base_url(value or DEFAULT_BASE_URL)
    print('Model discovery will send your key once to GET ' + base_url + '/models', flush=True)
    print('Verify this address before entering the key. Ctrl+C cancels setup.', flush=True)
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)
        try:
            key = getpass.getpass('Image API key (hidden): ').strip()
        except getpass.GetPassWarning:
            raise CredentialError('Hidden input is unavailable. No key was stored.') from None
    if not _valid_key(key):
        raise CredentialError('Invalid or empty API key. No changes made.')
    models = fetch_models(base_url, key)
    model = choose_model(models, base_url, key)
    print('Selected image model: ' + model)
    print('Image requests send prompts to the selected site and may incur charges.')
    print('Type ALLOW to authorize paid image calls for eligible tasks until revoked.')
    print('Any other answer saves the configuration with paid generation disabled.')
    allowed = input('Permission: ') == 'ALLOW'
    save(root, key, allowed, base_url, model)
    print('Private configuration saved. Paid generation ' + ('enabled.' if allowed else 'disabled.'))


def disable(root):
    config = read_saved_config(root)
    if config.key:
        save(root, config.key, False, config.base_url, config.model)
    print('Saved paid permission disabled. Environment overrides must be removed separately.')


def clear(root):
    root = _check_root(root)
    path = root / KEY_FILE
    _check_file(path)
    if path.exists():
        path.unlink()
    print('Saved credential removed. Environment variables were not changed.')
