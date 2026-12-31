"""Dafeilong Image MCP user-scope installer. Requires Python 3.11+."""
import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

if sys.version_info < (3, 11):
    raise SystemExit('Python 3.11 or newer is required.')

import tomllib

SOURCE = Path(__file__).resolve().parent
if str(SOURCE) not in sys.path:
    sys.path.insert(0, str(SOURCE))
import credentials

NAME = 'dafeilong_image_assets'
SKILL = 'dafeilong-image-assets'
INSTALL_DIR = 'dafeilong-image-mcp'
OWNER = 'caizhiyuan72/Dafeilong-Image-MCP:1'
RUNTIME = ('server.py', 'credentials.py', 'probe.py', 'requirements.txt')
MANAGED = (*RUNTIME, 'SKILL.md')
BEGIN = '# BEGIN DAFEILONG_IMAGE_ASSETS MANAGED V1'
END = '# END DAFEILONG_IMAGE_ASSETS MANAGED V1'


class InstallError(RuntimeError):
    pass


def digest(data):
    return hashlib.sha256(data).hexdigest()


def home_path(value=None):
    raw = value or os.environ.get('CODEX_HOME') or str(Path.home() / '.codex')
    return Path(raw).expanduser().resolve()


def check_directory(path):
    if credentials.is_link(path) or (path.exists() and not path.is_dir()):
        raise InstallError('Refusing linked or invalid directory: ' + str(path))


def read_file(path):
    if credentials.is_link(path):
        raise InstallError('Refusing linked file: ' + str(path))
    if not path.exists():
        return None
    if not path.is_file():
        raise InstallError('Expected a regular file: ' + str(path))
    return path.read_bytes()


def atomic(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
    fd, temporary = tempfile.mkstemp(prefix='.dfl-write-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            if os.name != 'nt':
                os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


class Changes:
    def __init__(self):
        self.written = []

    def put(self, path, before, after):
        if read_file(path) != before:
            raise InstallError('File changed concurrently; stopped: ' + str(path))
        if before != after:
            atomic(path, after)
            self.written.append((path, before, after))

    def rollback(self):
        failed = []
        for path, before, after in reversed(self.written):
            try:
                if read_file(path) != after:
                    failed.append(str(path))
                else:
                    atomic(path, before)
            except Exception:
                failed.append(str(path))
        if failed:
            raise InstallError('Automatic rollback incomplete. Inspect: ' + ', '.join(failed))


@contextlib.contextmanager
def transaction():
    changes = Changes()
    try:
        yield changes
    except BaseException:
        changes.rollback()
        raise


def empty_state():
    return {'owner': OWNER, 'environment': '', 'requirements': '', 'hashes': {}}


def state_bytes(state):
    return (json.dumps(state, sort_keys=True, indent=2) + '\n').encode('utf-8')


def load_state(root):
    check_directory(root)
    if not root.exists():
        return empty_state(), None
    raw = read_file(root / 'managed.json')
    if raw is None:
        raise InstallError('Existing installation directory is not owned by this installer. No changes made.')
    try:
        state = json.loads(raw)
        if state['owner'] != OWNER:
            raise ValueError
        env = state['environment']
        if env and not re.fullmatch(r'venv-[a-f0-9]{16}', env):
            raise ValueError
        hashes = state['hashes']
        if not isinstance(hashes, dict) or (hashes and set(hashes) != set(MANAGED)):
            raise ValueError
        if hashes and not env:
            raise ValueError
        if any(not re.fullmatch(r'[a-f0-9]{64}', value) for value in hashes.values()):
            raise ValueError
        if state['requirements'] and not re.fullmatch(r'[a-f0-9]{64}', state['requirements']):
            raise ValueError
    except Exception:
        raise InstallError('Unrecognized installation manifest. No changes made.') from None
    return state, raw


def initialize_root(root):
    root.mkdir(mode=0o700)
    if os.name != 'nt':
        root.chmod(0o700)
    atomic(root / 'managed.json', state_bytes(empty_state()))


@contextlib.contextmanager
def installation_lock(root):
    path = root / '.install.lock'
    try:
        handle = path.open('x', encoding='ascii')
    except FileExistsError:
        raise InstallError('Another installation may be running. Inspect the installation lock before retrying.') from None
    try:
        with handle:
            handle.write(str(os.getpid()))
        yield
    finally:
        path.unlink(missing_ok=True)


def python_in(directory):
    if os.name == 'nt':
        return directory / 'Scripts' / 'python.exe'
    return directory / 'bin' / 'python'


def child_environment(home, cli=False):
    if cli:
        allowed = {'PATH', 'PATHEXT', 'SYSTEMROOT', 'WINDIR', 'COMSPEC',
                   'TEMP', 'TMP', 'TMPDIR', 'LOCALAPPDATA', 'APPDATA',
                   'PROGRAMFILES', 'PROGRAMFILES(X86)', 'LANG', 'LC_ALL',
                   'USER', 'USERNAME', 'SYSTEMDRIVE'}
        env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
        env['HOME'] = str(home)
        env['USERPROFILE'] = str(home)
    else:
        env = {k: v for k, v in os.environ.items()
               if not k.upper().startswith(('DFL_', 'OPENAI_', 'PYTHONPATH', 'PYTHONHOME'))}
    env['CODEX_HOME'] = str(home)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    return env


def run_command(args, home, label, timeout=120, cli=False, cwd=None):
    try:
        result = subprocess.run([str(arg) for arg in args],
                                cwd=str(cwd or home), env=child_environment(home, cli),
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, timeout=timeout, check=False,
                                shell=False)
    except subprocess.TimeoutExpired:
        raise InstallError(label + ' timed out.') from None
    except OSError:
        raise InstallError(label + ' could not start. Check the executable path and permissions.') from None
    if result.returncode != 0:
        raise InstallError(label + ' failed (exit ' + str(result.returncode) + '). Output suppressed to protect credentials.')
    return result.stdout


def windows_package_candidates():
    if os.name != 'nt':
        return []
    shell = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    if not shell.is_file():
        return []
    script = ("[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
              "Get-AppxPackage -Name OpenAI.Codex | ForEach-Object { $_.InstallLocation }")
    try:
        with tempfile.TemporaryDirectory(prefix='dfl-discovery-') as temporary:
            raw = run_command([shell, '-NoProfile', '-NonInteractive', '-Command', script],
                              Path(temporary), 'Codex package discovery', timeout=15, cli=True)
        roots = [Path(line.strip()) for line in raw.decode('utf-8-sig').splitlines() if line.strip()]
    except (InstallError, UnicodeError, OSError):
        return []
    return [root / relative for root in roots for relative in
            ('app/resources/codex.exe', 'resources/codex.exe', 'app/codex.exe')]


def find_codex(explicit=None):
    if explicit:
        path = Path(explicit).expanduser().absolute()
        if not path.is_file() or (os.name == 'nt' and path.suffix.lower() != '.exe'):
            raise InstallError('--codex must point to an existing native Codex executable.')
        if os.name != 'nt' and not os.access(path, os.X_OK):
            raise InstallError('Specified Codex CLI is not executable.')
        return path
    if os.name == 'nt':
        candidates = []
        local = os.environ.get('LOCALAPPDATA')
        if local:
            base = Path(local)
            candidates.extend(base / item for item in (
                'Programs/Codex/resources/codex.exe', 'OpenAI/Codex/bin/codex.exe',
                'OpenAI/Codex/resources/codex.exe', 'Microsoft/WindowsApps/codex.exe'))
        candidates.extend(windows_package_candidates())
        found = shutil.which('codex.exe')
        if found:
            candidates.append(Path(found))
    else:
        found = shutil.which('codex')
        candidates = ([Path(found)] if found else []) + [
            Path('/Applications/Codex.app/Contents/Resources/codex'),
            Path.home() / 'Applications/Codex.app/Contents/Resources/codex',
            Path.home() / '.local/bin/codex', Path('/opt/homebrew/bin/codex'),
            Path('/usr/local/bin/codex')]
    for path in candidates:
        try:
            if path.is_file() and (os.name == 'nt' or os.access(path, os.X_OK)):
                return path.absolute()
        except OSError:
            continue
    return None


def registration(root, environment):
    return {'command': str(python_in(root / environment)),
            'args': ['-I', '-B', str(root / 'server.py')],
            'startup_timeout_sec': 45, 'tool_timeout_sec': 240}


def cli_validate(cli, entry):
    # Never let the CLI rewrite the user's actual config or see their key.
    with tempfile.TemporaryDirectory(prefix='dfl-codex-') as temp:
        isolated = Path(temp)
        run_command([cli, 'mcp', 'add', NAME, '--', entry['command'], *entry['args']],
                    isolated, 'codex mcp add (isolated validation)', timeout=45, cli=True)
        try:
            config = tomllib.loads((isolated / 'config.toml').read_text(encoding='utf-8-sig'))
            actual = config['mcp_servers'][NAME]
            if actual.get('command') != entry['command'] or actual.get('args') != entry['args']:
                raise ValueError
        except Exception:
            raise InstallError('The Codex CLI did not create the expected isolated stdio registration.') from None


def toml_string(value):
    return json.dumps(value, ensure_ascii=False).replace(chr(127), '\\u007f')


def registration_block(entry):
    args = ', '.join(toml_string(value) for value in entry['args'])
    content = ('\n' + BEGIN + '\n[mcp_servers.' + NAME + ']\ncommand = ' +
               toml_string(entry['command']) + '\nargs = [' + args + ']\n' +
               'startup_timeout_sec = 45\ntool_timeout_sec = 240\n' + END + '\n')
    if tomllib.loads(content)['mcp_servers'][NAME] != entry:
        raise InstallError('Cannot serialize the MCP registration safely.')
    return content.encode('utf-8')


def parse_config(raw):
    try:
        parsed = tomllib.loads(raw.decode('utf-8-sig'))
        if not isinstance(parsed.get('mcp_servers', {}), dict):
            raise ValueError
        return parsed
    except (ValueError, UnicodeError):
        raise InstallError('config.toml is invalid or unsupported. It was not overwritten.') from None


def without_ours(parsed):
    result = dict(parsed)
    servers = dict(result.get('mcp_servers', {}))
    servers.pop(NAME, None)
    if servers:
        result['mcp_servers'] = servers
    else:
        result.pop('mcp_servers', None)
    return result


def split_config(raw, previous):
    raw = raw or b''
    parsed = parse_config(raw)
    existing = parsed.get('mcp_servers', {}).get(NAME)
    has_marker = BEGIN.encode() in raw or END.encode() in raw
    if existing is None and not has_marker:
        return raw, False
    if previous is None or existing != previous:
        raise InstallError('MCP name conflict or modified registration. Existing configuration was preserved.')
    block = registration_block(previous)
    matches = [candidate for candidate in (block, block.replace(b'\n', b'\r\n')) if candidate in raw]
    if len(matches) != 1 or raw.count(BEGIN.encode()) != 1 or raw.count(END.encode()) != 1:
        raise InstallError('Managed MCP block was modified. Refusing to replace or remove it.')
    clean = raw.replace(matches[0], b'', 1)
    remainder = parse_config(clean)
    if NAME in remainder.get('mcp_servers', {}) or without_ours(parsed) != without_ours(remainder):
        raise InstallError('Removing the managed block would affect unrelated configuration.')
    return clean, True


def add_config(clean, entry):
    original = parse_config(clean)
    updated = clean + registration_block(entry)
    parsed = parse_config(updated)
    if (parsed.get('mcp_servers', {}).get(NAME) != entry or
            without_ours(original) != without_ours(parsed)):
        raise InstallError('Refusing a configuration change that affects unrelated settings.')
    return updated


def prepare_environment(root, home, state, requirements, wheelhouse, rebuild):
    req_hash = digest(requirements)
    previous = state['environment']
    if previous:
        check_directory(root / previous)
    if (not rebuild and previous and state['requirements'] == req_hash and
            python_in(root / previous).is_file()):
        return previous
    import secrets
    name = 'venv-' + secrets.token_hex(8)
    directory = root / name
    directory.mkdir(mode=0o700)
    run_command([sys.executable, '-I', '-m', 'venv', directory], home,
                'Python virtual environment creation', timeout=180)
    python = python_in(directory)
    if not python.is_file():
        raise InstallError('The new virtual environment has no Python executable.')
    args = [python, '-I', '-m', 'pip', '--disable-pip-version-check',
            '--no-input', 'install', '--no-compile']
    if wheelhouse:
        wheels = Path(wheelhouse).expanduser().resolve()
        if not wheels.is_dir():
            raise InstallError('--wheelhouse must be an existing directory.')
        args.extend(['--no-index', '--find-links', wheels])
    with tempfile.TemporaryDirectory(prefix='dfl-pip-', dir=root) as temp:
        req_path = Path(temp) / 'requirements.txt'
        req_path.write_bytes(requirements)
        run_command([*args, '-r', req_path], home,
                    'Dependency installation; check Python compatibility and package availability',
                    timeout=900)
    return name


def probe(root, home, environment):
    check_directory(root / environment)
    python = python_in(root / environment)
    if not python.is_file():
        raise InstallError('Installed Python is missing. Reinstall with --rebuild.')
    result = run_command([python, '-I', '-B', root / 'probe.py'], home,
                         'Offline MCP initialize and tools/list', timeout=60)
    if b'DFL_TOOLS_OK' not in result.splitlines():
        raise InstallError('The offline MCP probe did not confirm generate_image.')


def target_paths(home, root):
    return {**{name: root / name for name in RUNTIME},
            'SKILL.md': home / 'skills' / SKILL / 'SKILL.md'}


def source_files():
    sources = {name: SOURCE / name for name in RUNTIME}
    sources['SKILL.md'] = SOURCE / 'skills' / SKILL / 'SKILL.md'
    result = {name: read_file(path) for name, path in sources.items()}
    if any(not data for data in result.values()):
        raise InstallError('Incomplete source checkout. Required runtime or Skill file is missing.')
    return result


def inspect_files(home, root, state):
    paths = target_paths(home, root)
    check_directory(home / 'skills')
    check_directory(paths['SKILL.md'].parent)
    before = {name: read_file(path) for name, path in paths.items()}
    for name, data in before.items():
        if data is not None and digest(data) != state['hashes'].get(name):
            raise InstallError('Unowned or locally modified file was preserved: ' + str(paths[name]))
    return paths, before


def inspect_config(home, root, state):
    config = home / 'config.toml'
    old = read_file(config)
    previous = registration(root, state['environment']) if state['hashes'] else None
    clean, present = split_config(old, previous)
    return config, old, clean, present


def install(home, root, args):
    files = source_files()
    state, raw_state = load_state(root)
    paths, before = inspect_files(home, root, state)
    config, old_config, clean, present = inspect_config(home, root, state)
    env = prepare_environment(root, home, state, files['requirements.txt'],
                              args.wheelhouse, args.rebuild)
    entry = registration(root, env)
    new_config = add_config(clean, entry)
    if present and env == state['environment']:
        new_config = old_config
    cli = None if args.no_cli else find_codex(args.codex)
    if cli:
        cli_validate(cli, entry)
        print('Codex CLI registration validated in an isolated CODEX_HOME.')
    else:
        print('Using the validated stdio TOML registration without a CLI subprocess.')
    paths['SKILL.md'].parent.mkdir(parents=True, exist_ok=True)
    check_directory(home / 'skills')
    check_directory(paths['SKILL.md'].parent)
    new_state = {'owner': OWNER, 'environment': env,
                 'requirements': digest(files['requirements.txt']),
                 'hashes': {name: digest(data) for name, data in files.items()}}
    with transaction() as changes:
        for name in RUNTIME:
            changes.put(paths[name], before[name], files[name])
        probe(root, home, env)
        changes.put(paths['SKILL.md'], before['SKILL.md'], files['SKILL.md'])
        changes.put(config, old_config, new_config)
        changes.put(root / 'managed.json', raw_state, state_bytes(new_state))
    print('Installed MCP: ' + NAME)
    print('Skill: ' + str(paths['SKILL.md']))
    print('Runtime: ' + str(root))
    print('Offline initialize and tools/list: OK (generate_image).')
    print('No image request was made. Restart Codex after setup.')


def status(home, root):
    state, _ = load_state(root)
    if not state['hashes']:
        raise InstallError('Dafeilong Image MCP is not installed in this CODEX_HOME.')
    paths, before = inspect_files(home, root, state)
    if any(data is None for data in before.values()):
        raise InstallError('A managed file is missing. Run install to restore it.')
    _, _, _, present = inspect_config(home, root, state)
    if not present:
        raise InstallError('MCP registration missing. Run install to restore it.')
    print('CODEX_HOME: ' + str(home))
    print('MCP: ' + NAME + ' (registered)')
    print('Skill: ' + str(paths['SKILL.md']))
    print('Python: ' + str(python_in(root / state['environment'])))
    probe(root, home, state['environment'])
    print('Offline initialize and tools/list: OK (generate_image).')
    if os.environ.get(credentials.SOURCE_ENV) == 'ccswitch':
        print('CC Switch mode requires the running MCP binding. Check get_image_connection_mode in Codex.')
        print('No credential store or provider was queried by this status check.')
        return
    try:
        selected = credentials.resolve_config(root)
    except credentials.CredentialAccessDenied as exc:
        raise InstallError(str(exc) + ' No API request was sent.') from None
    except Exception:
        raise InstallError('Credential file or environment is invalid. No API request was sent.') from None
    mode = credentials.image_source()
    use_env = mode == 'env' or (mode == 'legacy' and credentials.KEY_ENV in os.environ)
    source = 'current shell environment' if use_env else 'private store'
    print('Key: ' + ('configured via ' + source if selected.key else 'not configured'))
    if selected.key:
        endpoint = 'default' if selected.base_url == credentials.DEFAULT_BASE_URL else 'custom'
        print('Image endpoint: ' + endpoint)
        print('Image model: ' + selected.public_model)
    print('Paid permission: ' + ('enabled' if selected.key and selected.paid else 'disabled'))
    print('No image request was made. API validity and account balance were not checked.')


def uninstall(home, root):
    state, raw_state = load_state(root)
    if not state['hashes']:
        print('Already unregistered.')
        return
    paths, before = inspect_files(home, root, state)
    config, old_config, clean, present = inspect_config(home, root, state)
    inactive = dict(state, hashes={})
    with transaction() as changes:
        if present:
            changes.put(config, old_config, clean)
        for name in MANAGED:
            changes.put(paths[name], before[name], None)
        changes.put(root / 'managed.json', raw_state, state_bytes(inactive))
    print('Removed the owned MCP registration, Skill file and runtime scripts.')
    print('Private credentials, dependency environments and ownership manifest retained: ' + str(root))
    print('Use clear-key separately to remove the saved credential. Restart Codex.')


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    commands = result.add_subparsers(dest='action', required=True)
    for action in ('install', 'status', 'set-key', 'disable-paid', 'clear-key', 'uninstall'):
        command = commands.add_parser(action)
        command.add_argument('--codex-home', metavar='DIRECTORY',
                             help='Use this Codex home instead of CODEX_HOME or ~/.codex')
        if action == 'install':
            group = command.add_mutually_exclusive_group()
            group.add_argument('--codex', metavar='EXECUTABLE', help='Explicit native Codex CLI path')
            group.add_argument('--no-cli', action='store_true', help='Use validated TOML directly')
            command.add_argument('--wheelhouse', metavar='DIRECTORY', help='Install dependencies offline')
            command.add_argument('--rebuild', action='store_true', help='Create a fresh private venv')
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    if args.action in ('install', 'set-key', 'disable-paid'):
        credentials.require_standard_user()
    home = home_path(args.codex_home)
    root = home / INSTALL_DIR
    if root.resolve() == SOURCE:
        raise InstallError('Keep the Git checkout separate from the private installation directory.')
    if args.action == 'status':
        status(home, root)
        return
    state, raw = load_state(root)
    if args.action == 'install':
        # Check conflicts before creating a directory or installing dependencies.
        inspect_files(home, root, state)
        inspect_config(home, root, state)
        home.mkdir(parents=True, exist_ok=True)
        if raw is None:
            initialize_root(root)
    elif raw is None:
        if args.action in ('uninstall', 'clear-key', 'disable-paid'):
            print('No managed installation found. No changes made.')
            return
        raise InstallError('Install this MCP before setting a key.')
    with installation_lock(root):
        if args.action == 'install':
            install(home, root, args)
        elif args.action == 'uninstall':
            uninstall(home, root)
        elif args.action == 'set-key':
            current, _ = load_state(root)
            if not current['hashes']:
                raise InstallError('Install this MCP before setting a key.')
            credentials.set_interactive(root)
        elif args.action == 'disable-paid':
            credentials.disable(root)
        elif args.action == 'clear-key':
            credentials.clear(root)


if __name__ == '__main__':
    try:
        main()
    except (InstallError, credentials.CredentialError) as exc:
        print('Error: ' + str(exc), file=sys.stderr)
        sys.exit(1)
    except (KeyboardInterrupt, EOFError):
        print('Cancelled.', file=sys.stderr)
        sys.exit(130)
    except OSError as exc:
        print('Filesystem or process error (' + type(exc).__name__ + '). Check permissions and paths.', file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print('Unexpected error (' + type(exc).__name__ + '). No sensitive details displayed.', file=sys.stderr)
        sys.exit(1)
