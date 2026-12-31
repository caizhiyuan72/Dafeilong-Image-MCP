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
import threading
import tomllib
import warnings
from contextlib import closing
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import urlsplit

KEY_FILE = 'credentials.dat'
KEY_ENV = 'DFL_IMAGE_API_KEY'
PAID_ENV = 'DFL_IMAGE_ALLOW_PAID'
SOURCE_ENV = 'DFL_IMAGE_SOURCE'
MODEL_ENV = 'DFL_IMAGE_MODEL'
DEFAULT_BASE_URL = 'https://ccc.caizhiyuanyuan.top/v1'
DEFAULT_MODEL = 'gpt-image-2.6-1k'
MAX_MODEL_LENGTH = 256
MAX_LIST_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class Config:
    key: str | None = field(repr=False)
    paid: bool
    base_url: str = field(default=DEFAULT_BASE_URL, repr=False)
    model: str = field(default=DEFAULT_MODEL, repr=False)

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


class SwitchError(CredentialError):
    """Only fixed, non-sensitive messages may be used for these errors."""


SWITCH_UNAVAILABLE = ('CC Switch custom API configuration is unavailable or ambiguous. '
                      'Check the saved Codex provider and restart Codex.')
SWITCH_AUTH = ('A supported provider-bound bearer token is required. '
               'Upgrade CC Switch or use the separate manual installation. '
               'Global auth.json, OAuth and environment-key bindings are unsupported.')
SWITCH_MODEL = ('Set DFL_IMAGE_MODEL to the image model ID in the CC Switch MCP '
                'environment and restart Codex.')
SWITCH_CHANGED = ('The saved provider, authentication or image settings changed. '
                  'Restart Codex and confirm the new API session before generating.')
SWITCH_FIELDS = frozenset({
    'name', 'base_url', 'experimental_bearer_token', 'wire_api',
    'requires_openai_auth', 'request_max_retries', 'stream_max_retries',
    'stream_idle_timeout_ms', 'supports_websockets', 'websocket_connect_timeout_ms',
})
OFFICIAL_DOMAINS = (
    'openai.com', 'chatgpt.com', 'openai.org', 'openai.azure.com',
    'oaistatic.com', 'oaiusercontent.com', 'chat.com',
)


def image_source():
    value = os.environ.get(SOURCE_ENV)
    if value is None:
        return 'legacy'
    if value not in ('manual', 'env', 'ccswitch'):
        raise CredentialError('Invalid DFL_IMAGE_SOURCE. No credential source selected.')
    return value


def custom_provider_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value):
        return False
    compact = re.sub(r'[-_]', '', value.casefold())
    if compact in ('', 'default', 'unknown', 'builtin', 'azure', 'ollama', 'lmstudio'):
        return False
    return not any(word in compact for word in (
        'openai', 'chatgpt', 'official', 'oauth', 'codex', 'proxy', 'localhost'))


def official_host(host):
    host = host.lower().rstrip('.')
    return any(host == domain or host.endswith('.' + domain)
               for domain in OFFICIAL_DOMAINS)


def _switch_endpoint(value):
    try:
        endpoint = normalize_base_url(value)
        url = urlsplit(endpoint)
        host = url.hostname or ''
    except (CredentialError, ValueError):
        raise SwitchError(SWITCH_UNAVAILABLE) from None
    # This check is entirely offline. Actual DNS results are checked at dispatch.
    if (url.scheme != 'https' or official_host(host) or '.' not in host or
            host.endswith(('.localhost', '.local', '.localdomain', '.internal', '.lan', '.home')) or
            not re.fullmatch(r'[a-z][a-z0-9-]*', host.rsplit('.', 1)[-1]) or
            any(label in ('openai', 'chatgpt', 'localhost', 'oauth')
                for label in host.split('.'))):
        raise SwitchError(SWITCH_UNAVAILABLE)
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return endpoint
    raise SwitchError(SWITCH_UNAVAILABLE)


def _switch_token(table):
    # A provider-local literal is the only binding we can verify without looking
    # into other accounts, authentication stores or unrelated environment keys.
    if (set(table) - SWITCH_FIELDS or
            table.get('requires_openai_auth', False) is not False):
        raise SwitchError(SWITCH_AUTH)
    token = table.get('experimental_bearer_token')
    if (not _valid_key(token) or not re.fullmatch(r'[A-Za-z0-9._~+/-]+=*', token) or
            token.casefold() in ('none', 'null', 'dummy', 'placeholder', 'proxy_managed',
                                 'cc_switch_proxy', 'ccswitch_proxy', 'oauth', 'chatgpt') or
            token.startswith(('eyJ', 'ya29.', 'oauth-'))):
        raise SwitchError(SWITCH_AUTH)
    return token


@dataclass(frozen=True, repr=False)
class SwitchBinding:
    provider: str
    name: str
    endpoint_literal: str
    config: Config


def _switch_binding(document):
    if not isinstance(document, dict):
        raise SwitchError(SWITCH_UNAVAILABLE)
    provider = document.get('model_provider')
    providers = document.get('model_providers')
    if (not custom_provider_id(provider) or not isinstance(providers, dict) or
            any(key in document for key in (
                'profile', 'openai_base_url', 'chatgpt_base_url', 'auth_command',
                'auth', 'experimental_bearer_token', 'env_key')) or
            document.get('forced_login_method', 'api') != 'api'):
        raise SwitchError(SWITCH_UNAVAILABLE)
    table = providers.get(provider)
    if not isinstance(table, dict):
        raise SwitchError(SWITCH_UNAVAILABLE)
    name = table.get('name', provider)
    if (not isinstance(name, str) or not name.strip() or len(name) > 256 or
            not name.isprintable() or any(word in name.casefold() for word in (
                'chatgpt', 'official', 'oauth', 'proxy', '官方', '代理')) or
            name.strip().casefold() in ('openai', 'codex', 'unknown', 'default')):
        raise SwitchError(SWITCH_UNAVAILABLE)
    if table.get('wire_api', 'responses') not in ('responses', 'chat'):
        raise SwitchError(SWITCH_UNAVAILABLE)
    literal = table.get('base_url')
    endpoint = _switch_endpoint(literal)
    token = _switch_token(table)
    model = os.environ.get(MODEL_ENV, '')
    if not model and endpoint == DEFAULT_BASE_URL:
        model = DEFAULT_MODEL
    if not _valid_model(model) or token in model:
        raise SwitchError(SWITCH_MODEL)
    if token in endpoint:
        raise SwitchError(SWITCH_AUTH)
    config = Config(token, os.environ.get(PAID_ENV) == '1', endpoint, model)
    return SwitchBinding(provider, name, literal, config)


def switch_config_path():
    raw = os.environ.get('CODEX_HOME')
    home = Path(raw).expanduser() if raw else Path.home() / '.codex'
    if (not home.is_absolute() or '..' in home.parts or
            (os.name == 'nt' and str(home).startswith('\\\\'))):
        raise SwitchError(SWITCH_UNAVAILABLE)
    return home / 'config.toml'


def read_switch_binding(path):
    try:
        path = Path(path)
        if (is_link(path.parent) or is_link(path) or not path.is_file() or
                path.stat().st_size > 4 * 1024 * 1024):
            raise SwitchError(SWITCH_UNAVAILABLE)
        with path.open('rb') as stream:
            raw = stream.read(4 * 1024 * 1024 + 1)
        if len(raw) > 4 * 1024 * 1024:
            raise SwitchError(SWITCH_UNAVAILABLE)
        document = tomllib.loads(raw.decode('utf-8-sig'))
        return _switch_binding(document)
    except SwitchError:
        raise
    except Exception:
        raise SwitchError(SWITCH_UNAVAILABLE) from None


class CCSwitchSession:
    """Bind once at MCP startup. A detected change permanently closes this session."""

    def __init__(self):
        self._lock = threading.Lock()
        self._initial = None
        self._failure = SWITCH_UNAVAILABLE
        try:
            if image_source() != 'ccswitch':
                return
            self._path = switch_config_path()
            self._initial = read_switch_binding(self._path)
            self._failure = None
        except SwitchError as exc:
            self._failure = str(exc)
        except Exception:
            self._failure = SWITCH_UNAVAILABLE

    def current(self):
        with self._lock:
            if self._failure is not None:
                raise SwitchError(self._failure)
            try:
                if (image_source() != 'ccswitch' or switch_config_path() != self._path or
                        read_switch_binding(self._path) != self._initial):
                    raise SwitchError(SWITCH_CHANGED)
            except Exception:
                self._failure = SWITCH_CHANGED
                self._initial = None
                raise SwitchError(SWITCH_CHANGED) from None
            return self._initial.config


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


def resolve_config(root, *, session=None):
    # Select one complete record. An existing session may never fall back.
    if session is not None:
        return session.current()
    source = image_source()
    if source == 'ccswitch':
        raise SwitchError('CC Switch requires a bound MCP process. Restart Codex.')
    if source == 'env' or (source == 'legacy' and KEY_ENV in os.environ):
        key = os.environ.get(KEY_ENV, '').strip()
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
