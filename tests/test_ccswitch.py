"""Offline CC Switch tests. All profiles, credentials and network responses are synthetic."""
import base64
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import credentials

HAS_DEPS = all(importlib.util.find_spec(name) is not None
               for name in ('mcp', 'openai', 'httpx', 'PIL'))
if HAS_DEPS:
    import server
    from PIL import Image


class FakeProfile(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.path = self.home / 'config.toml'
        self.output = self.home / 'assets'
        env = mock.patch.dict(os.environ, {
            'CODEX_HOME': str(self.home),
            'DFL_IMAGE_SOURCE': 'ccswitch',
            'DFL_IMAGE_ALLOW_PAID': '0',
            'DFL_IMAGE_MODEL': 'vendor/paint-test',
            'DFL_IMAGE_API_KEY': 'unrelated-manual-secret',
            'OPENAI_API_KEY': 'unrelated-global-secret',
        }, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.write()

    def write(self, provider='custom', endpoint='https://relay.example/api/v1',
              token='selected-test-secret', extra='', top='', other='unrelated-test-secret'):
        content = 'model_provider = ' + json.dumps(provider) + '\n' + top + '\n'
        content += '[model_providers.custom]\nname = "Custom"\nwire_api = "responses"\n'
        content += 'base_url = ' + json.dumps(endpoint) + '\n'
        if token is not None:
            content += 'experimental_bearer_token = ' + json.dumps(token) + '\n'
        content += extra + '\n[model_providers.secondary]\n'
        content += 'base_url = "https://secondary.example/v1"\n'
        content += 'experimental_bearer_token = ' + json.dumps(other) + '\n'
        content += '[model_providers.openai]\nbase_url = "https://relay.example/v1"\n'
        content += 'experimental_bearer_token = "official-test-secret"\n'
        self.path.write_text(content, encoding='utf-8')

    def session(self):
        return credentials.CCSwitchSession()


class BindingTests(FakeProfile):
    def test_selected_provider_only_and_no_secret_representation(self):
        with mock.patch.object(credentials, 'read_saved_config', side_effect=AssertionError), \
                mock.patch.object(credentials, 'fetch_models', side_effect=AssertionError):
            session = self.session()
            config = credentials.resolve_config(self.home, session=session)
            self.assertEqual(config, credentials.Config('selected-test-secret', False,
                                                       'https://relay.example/api/v1',
                                                       'vendor/paint-test'))
            self.write(other='changed-unselected-secret')
            self.assertEqual(session.current(), config)
            for value in ('selected-test-secret', 'relay.example', 'vendor/paint-test'):
                self.assertNotIn(value, repr(config))
                self.assertNotIn(value, repr(session._initial))

    def test_provider_mapping_is_not_enumerated(self):
        class SelectedOnly(dict):
            def get(self, key, default=None):
                if key != 'custom':
                    raise AssertionError('Another provider was inspected')
                return super().get(key, default)

            def __iter__(self):
                raise AssertionError('Providers were enumerated')

            def items(self):
                raise AssertionError('Providers were enumerated')

            def values(self):
                raise AssertionError('Providers were enumerated')

        table = SelectedOnly(custom={'base_url': 'https://relay.example/v1',
                                     'experimental_bearer_token': 'selected-test-secret'})
        bound = credentials._switch_binding({'model_provider': 'custom', 'model_providers': table})
        self.assertEqual(bound.config.key, 'selected-test-secret')

    def test_only_config_toml_is_opened(self):
        opened = []
        real_open = Path.open

        def checked(path, *args, **kwargs):
            opened.append(path)
            self.assertEqual(path, self.path)
            return real_open(path, *args, **kwargs)

        with mock.patch.object(Path, 'open', checked):
            self.session().current()
        self.assertEqual(opened, [self.path, self.path])

    def test_missing_official_ambiguous_and_dynamic_auth_are_blocked(self):
        for changes in (
                {'provider': 'openai'}, {'provider': 'chatgpt'}, {'provider': 'unknown'},
                {'provider': 'missing'}, {'provider': 'official'}, {'token': None},
                {'token': ''}, {'token': 'bad token'}, {'token': 'PROXY_MANAGED'},
                {'token': 'eyJfake.payload.signature'},
                {'extra': 'env_key = "OPENAI_API_KEY"'},
                {'extra': 'requires_openai_auth = true'},
                {'extra': 'auth_command = "untrusted"'},
                {'extra': 'auth = { command = "untrusted" }'},
                {'extra': 'http_headers = { Authorization = "other" }'},
                {'extra': 'env_http_headers = { Authorization = "OTHER_KEY" }'},
                {'extra': 'query_params = { api_key = "other" }'},
                {'top': 'profile = "different"'},
                {'top': 'forced_login_method = "chatgpt"'},
                {'top': 'openai_base_url = "https://other.example/v1"'}):
            with self.subTest(changes=changes):
                self.write(**changes)
                with self.assertRaises(credentials.SwitchError):
                    self.session().current()
        for text in ('', '[bad', 'model_provider = "custom"\n',
                     'openai_base_url = "https://relay.example/v1"\n',
                     'model_provider = 42\n', 'model_providers = "bad"\n'):
            self.path.write_text(text, encoding='utf-8')
            with self.assertRaises(credentials.SwitchError):
                self.session().current()

    def test_official_local_or_unsafe_endpoints_are_blocked_offline(self):
        with mock.patch.object(socket, 'getaddrinfo', side_effect=AssertionError):
            for endpoint in (
                    'https://api.openai.com/v1', 'https://openai.com/v1',
                    'https://chatgpt.com/backend-api', 'https://api.chatgpt.com/v1',
                    'https://tenant.openai.azure.com/v1', 'https://localhost/v1',
                    'https://foo.local/v1', 'https://relay.internal/v1',
                    'https://127.0.0.1:15722/v1', 'http://127.0.0.1/v1',
                    'https://192.168.1.2/v1', 'https://[::1]/v1',
                    'https://[::ffff:127.0.0.1]/v1', 'https://127.1/v1',
                    'https://2130706433/v1', 'https://0x7f000001/v1',
                    'http://relay.example/v1', 'https://user@relay.example/v1',
                    'https://relay.example/v1?key=fake', 'https://relay.example/../v1'):
                with self.subTest(endpoint=endpoint):
                    self.write(endpoint=endpoint)
                    with self.assertRaises(credentials.SwitchError):
                        self.session().current()

    def test_default_model_only_for_original_endpoint(self):
        os.environ.pop(credentials.MODEL_ENV)
        with self.assertRaisesRegex(credentials.SwitchError, 'DFL_IMAGE_MODEL'):
            self.session().current()
        self.write(endpoint=credentials.DEFAULT_BASE_URL + '/')
        self.assertEqual(self.session().current().model, credentials.DEFAULT_MODEL)
        os.environ[credentials.MODEL_ENV] = ''
        self.assertEqual(self.session().current().model, credentials.DEFAULT_MODEL)
        os.environ[credentials.MODEL_ENV] = 'another-model'
        self.assertEqual(self.session().current().model, 'another-model')
        for value in (' padded', 'bad\nmodel', 'x' * 257, 'selected-test-secret'):
            os.environ[credentials.MODEL_ENV] = value
            with self.assertRaises(credentials.SwitchError):
                self.session().current()

    def test_explicit_paid_flag_and_no_manual_consent_inheritance(self):
        with mock.patch.object(credentials, 'read_saved_config', side_effect=AssertionError):
            for flag in (None, '', '0', 'true', 'ALLOW', '01', '1 ', '1'):
                if flag is None:
                    os.environ.pop(credentials.PAID_ENV, None)
                else:
                    os.environ[credentials.PAID_ENV] = flag
                self.assertEqual(self.session().current().paid, flag == '1')
            with self.assertRaises(credentials.SwitchError):
                credentials.resolve_config(self.home)
            self.write(token=None)
            with self.assertRaises(credentials.SwitchError):
                self.session().current()

    def test_changes_latch_until_a_new_process_binding(self):
        for change in ({'provider': 'secondary'}, {'provider': 'openai'},
                       {'token': 'replacement-test-secret'}, {'token': None},
                       {'endpoint': 'https://different.example/v1'}):
            with self.subTest(change=change):
                self.write()
                session = self.session()
                session.current()
                self.write(**change)
                with self.assertRaisesRegex(credentials.SwitchError, 'Restart Codex'):
                    session.current()
                self.write()
                with self.assertRaisesRegex(credentials.SwitchError, 'Restart Codex'):
                    session.current()
                self.assertEqual(self.session().current().key, 'selected-test-secret')

    def test_missing_at_startup_cannot_adopt_later_account(self):
        self.path.unlink()
        session = self.session()
        self.write()
        with self.assertRaises(credentials.SwitchError):
            session.current()

    def test_permission_model_source_and_home_changes_latch(self):
        for key, value in ((credentials.PAID_ENV, '1'), (credentials.MODEL_ENV, 'new-model'),
                           (credentials.SOURCE_ENV, 'manual'), ('CODEX_HOME', str(self.home / 'new'))):
            session = self.session()
            with mock.patch.dict(os.environ, {key: value}):
                with self.assertRaises(credentials.SwitchError):
                    session.current()
            with self.assertRaises(credentials.SwitchError):
                session.current()

    def test_manual_env_and_legacy_source_regression(self):
        saved = credentials.Config('saved-secret', True, 'https://manual.example/v1', 'saved-model')
        os.environ.pop(credentials.PAID_ENV)
        with mock.patch.object(credentials, 'read_saved_config', return_value=saved) as read:
            os.environ[credentials.SOURCE_ENV] = 'manual'
            self.assertEqual(credentials.resolve_config(self.home), saved)
            os.environ[credentials.SOURCE_ENV] = 'env'
            self.assertEqual(credentials.resolve_config(self.home),
                             credentials.Config('unrelated-manual-secret', False))
            os.environ.pop(credentials.KEY_ENV)
            self.assertEqual(credentials.resolve_config(self.home), credentials.Config(None, False))
            os.environ[credentials.PAID_ENV] = '1'
            self.assertEqual(credentials.resolve_config(self.home), credentials.Config(None, False))
            read.assert_called_once_with(self.home)
            os.environ.pop(credentials.SOURCE_ENV)
            self.assertEqual(credentials.resolve_config(self.home), saved)
            os.environ[credentials.KEY_ENV] = 'legacy-environment-secret'
            self.assertEqual(credentials.resolve_config(self.home),
                             credentials.Config('legacy-environment-secret', True))
            for invalid in ('', 'CCSWITCH', 'unknown'):
                os.environ[credentials.SOURCE_ENV] = invalid
                with self.assertRaises(credentials.CredentialError):
                    credentials.resolve_config(self.home)


@unittest.skipUnless(HAS_DEPS, 'Run with the private venv to test the real SDK offline')
class SwitchServerTests(FakeProfile):
    def bind(self):
        patch = mock.patch.object(server, '_CC', self.session())
        patch.start()
        self.addCleanup(patch.stop)

    def test_readiness_and_unauthorized_calls_do_not_use_network(self):
        self.bind()
        with mock.patch.object(server, 'OpenAI') as sdk, \
                mock.patch.object(server.httpx, 'Client') as client, \
                mock.patch.object(socket, 'getaddrinfo', side_effect=AssertionError) as dns, \
                mock.patch.object(credentials, 'read_saved_config', side_effect=AssertionError):
            mode = server.get_image_connection_mode()
            self.assertIn('paid_disabled', mode)
            with self.assertRaisesRegex(RuntimeError, 'disabled'):
                server.generate_image('test', str(self.output), api_session_confirmed=True)
            with self.assertRaises(RuntimeError):
                server.generate_image('test', str(self.output))
            self.write(token='replacement-test-secret')
            mode = server.get_image_connection_mode()
            self.assertIn('ccswitch_blocked', mode)
            for secret in ('selected-test-secret', 'replacement-test-secret', 'relay.example',
                           'vendor/paint-test', 'unrelated-test-secret'):
                self.assertNotIn(secret, mode)
            sdk.assert_not_called()
            client.assert_not_called()
            dns.assert_not_called()
            self.assertFalse(self.output.exists())

    def test_paid_still_requires_actual_session_confirmation_and_unchanged_route(self):
        os.environ[credentials.PAID_ENV] = '1'
        self.bind()
        with mock.patch.object(server, '_request') as request, \
                mock.patch.object(socket, 'getaddrinfo', side_effect=AssertionError):
            self.assertIn('ccswitch_ready', server.get_image_connection_mode())
            with self.assertRaises(RuntimeError):
                server.generate_image('test', str(self.output))
            self.write(provider='secondary')
            with self.assertRaisesRegex(RuntimeError, 'Restart Codex'):
                server.generate_image('test', str(self.output), api_session_confirmed=True)
            self.write()
            with self.assertRaises(RuntimeError):
                server.generate_image('test', str(self.output), api_session_confirmed=True)
            request.assert_not_called()

    def test_public_dns_required_and_mixed_answers_rejected(self):
        public = (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))
        for value in ('127.0.0.1', '10.0.0.1', '169.254.169.254', '192.168.1.1', '100.64.0.1'):
            local = (socket.AF_INET, socket.SOCK_STREAM, 6, '', (value, 443))
            with mock.patch.object(socket, 'getaddrinfo', return_value=[public, local]):
                with self.assertRaises(ValueError):
                    server._public_address('relay.example', 443)
        with mock.patch.object(socket, 'getaddrinfo', return_value=[public]):
            self.assertEqual(server._public_address('relay.example', 443), '93.184.216.34')

    def test_real_sdk_request_to_synthetic_transport_uses_selected_binding(self):
        os.environ[credentials.PAID_ENV] = '1'
        self.bind()
        output = io.BytesIO()
        Image.new('RGB', (8, 6), (20, 80, 140)).save(output, format='PNG')
        encoded = base64.b64encode(output.getvalue()).decode('ascii')
        sent = []

        def intercept(transport, request):
            sent.append((str(request.url), dict(request.headers),
                         dict(request.extensions), json.loads(request.content)))
            return server.httpx.Response(200, json={
                'created': 1, 'data': [{'b64_json': encoded}],
            }, request=request)

        answers = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))]
        with mock.patch.object(socket, 'getaddrinfo', return_value=answers) as dns, \
                mock.patch.object(server.httpx.HTTPTransport, 'handle_request', new=intercept), \
                mock.patch.object(credentials, 'read_saved_config', side_effect=AssertionError), \
                mock.patch.object(socket.socket, 'connect', side_effect=AssertionError):
            result = server.generate_image('offline bitmap', str(self.output), api_session_confirmed=True)
        self.assertEqual(len(sent), 1)
        url, headers, extensions, body = sent[0]
        self.assertEqual(url, 'https://93.184.216.34/api/v1/images/generations')
        self.assertEqual(headers['host'], 'relay.example')
        self.assertEqual(headers['authorization'], 'Bearer selected-test-secret')
        self.assertEqual(extensions['sni_hostname'], 'relay.example')
        self.assertNotIn('cookie', headers)
        self.assertNotIn('openai-organization', headers)
        self.assertEqual(body['model'], 'vendor/paint-test')
        self.assertEqual(body['prompt'], 'offline bitmap')
        self.assertEqual(body['size'], '1024x1024')
        self.assertEqual(body['n'], 1)
        self.assertEqual(body['response_format'], 'b64_json')
        dns.assert_called_once_with('relay.example', 443, type=socket.SOCK_STREAM,
                                    proto=socket.IPPROTO_TCP)
        self.assertEqual(len(list(self.output.glob('dfl-*.png'))), 1)
        for secret in ('selected-test-secret', 'relay.example', 'vendor/paint-test'):
            self.assertNotIn(secret, result[0].text)

    def test_route_change_during_dns_blocks_actual_dispatch(self):
        os.environ[credentials.PAID_ENV] = '1'
        self.bind()

        def change(*args, **kwargs):
            self.write(token='different-test-secret')
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))]

        with mock.patch.object(socket, 'getaddrinfo', side_effect=change), \
                mock.patch.object(server.httpx.HTTPTransport, 'handle_request') as dispatch:
            with self.assertRaises(RuntimeError):
                server.generate_image('offline bitmap', str(self.output), api_session_confirmed=True)
            dispatch.assert_not_called()
            self.assertIn('ccswitch_blocked', server.get_image_connection_mode())


class PackageTests(unittest.TestCase):
    def test_gui_config_is_pinned_and_paid_disabled(self):
        config = json.loads((ROOT / 'ccswitch-mcp.json').read_text(encoding='utf-8'))
        self.assertEqual(config['command'], 'npx')
        self.assertEqual(config['env'], {'DFL_IMAGE_SOURCE': 'ccswitch',
                                         'DFL_IMAGE_MODEL': '', 'DFL_IMAGE_ALLOW_PAID': '0'})
        self.assertIn('--ignore-scripts', config['args'])
        self.assertIn('--yes', config['args'])
        package_arg = config['args'][config['args'].index('--package') + 1]
        self.assertRegex(package_arg,
                         r'^git\+https://github\.com/caizhiyuan72/Dafeilong-Image-MCP\.git#(?:VERIFIED_COMMIT|[0-9a-f]{40})$')
        self.assertNotIn('main', package_arg)
        self.assertEqual(config['args'][-2:], ['--', 'dafeilong-image-mcp'])
        self.assertGreaterEqual(config['startup_timeout_sec'], 900)
        self.assertGreaterEqual(config['tool_timeout_sec'], 180)

    def test_package_has_public_runtime_only_and_no_lifecycle_scripts(self):
        package = json.loads((ROOT / 'package.json').read_text(encoding='utf-8'))
        self.assertEqual(package['bin'], {'dafeilong-image-mcp': 'bin/dafeilong-image-mcp.cjs'})
        self.assertNotIn('scripts', package)
        self.assertNotIn('dependencies', package)
        for name in ('server.py', 'credentials.py', 'requirements.txt',
                     'probe.py', 'bin/dafeilong-image-mcp.cjs'):
            self.assertIn(name, package['files'])
            self.assertTrue((ROOT / name).is_file())
        self.assertNotIn('credentials.dat', package['files'])
        self.assertNotIn('install.py', package['files'])
        for line in (ROOT / 'requirements.txt').read_text(encoding='utf-8').splitlines():
            if line:
                self.assertRegex(line, r'^[A-Za-z0-9_.-]+==[A-Za-z0-9_.+-]+$')

    @unittest.skipUnless(shutil.which('node'), 'Node is required for launcher smoke tests')
    def test_launcher_with_mocked_subprocesses_and_temporary_home(self):
        script = r'''
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const cp = require('node:child_process');
const { EventEmitter } = require('node:events');
const home = process.env.TEST_HOME;
os.homedir = () => home;
const win = process.platform === 'win32';
const fake = path.join(home, win ? 'python.exe' : 'python3');
fs.writeFileSync(fake, 'mock', { mode: 0o700 });
process.env.PATH = home;
process.env.DFL_IMAGE_SOURCE = 'ccswitch';
process.env.DFL_IMAGE_ALLOW_PAID = '0';
process.env.DFL_IMAGE_MODEL = 'test-model';
process.env.DFL_IMAGE_API_KEY = 'unrelated-secret';
process.env.OPENAI_API_KEY = 'unrelated-secret';
process.env.OTHER_PROVIDER_KEY = 'unrelated-secret';
process.env.PIP_INDEX_URL = 'https://untrusted.invalid/';
process.env.CODEX_HOME = path.join(home, 'synthetic-codex');
const launcher = require(process.argv[1]);
const setups = [];
let starts = 0;
let failPip = true;
cp.spawnSync = (exe, args, opts) => {
  assert.equal(opts.shell, false);
  assert.equal(opts.stdio[0], 'ignore');
  assert.equal(opts.env.OPENAI_API_KEY, undefined);
  assert.equal(opts.env.DFL_IMAGE_API_KEY, undefined);
  assert.equal(opts.env.OTHER_PROVIDER_KEY, undefined);
  assert.equal(opts.env.PIP_INDEX_URL, undefined);
  assert.equal(opts.env.CODEX_HOME, undefined);
  assert.equal(opts.env.DFL_IMAGE_ALLOW_PAID, undefined);
  if (args.includes('-S')) {
    return { status: 0, stdout: JSON.stringify([fake, '3.12', 'cpython-312', process.platform]) };
  }
  setups.push(args);
  if (args.includes('venv')) {
    const dir = args.at(-1);
    const bin = path.join(dir, win ? 'Scripts' : 'bin');
    fs.mkdirSync(bin);
    fs.writeFileSync(path.join(bin, win ? 'python.exe' : 'python'), 'mock');
    fs.writeFileSync(path.join(dir, 'pyvenv.cfg'), 'mock');
  } else if (args.includes('pip')) {
    assert.ok(args.includes('--isolated'));
    assert.ok(args.includes('--only-binary=:all:'));
    assert.ok(args.includes('https://pypi.org/simple'));
    assert.ok(args.at(-1).endsWith('requirements.txt'));
    if (failPip) return { status: 1 };
  } else {
    assert.ok(args.includes('-c'));
  }
  return { status: 0 };
};
cp.spawn = (exe, args, opts) => {
  starts++;
  assert.equal(opts.shell, false);
  assert.equal(opts.stdio, 'inherit');
  assert.equal(opts.env.DFL_IMAGE_SOURCE, 'ccswitch');
  assert.equal(opts.env.DFL_IMAGE_ALLOW_PAID, '0');
  assert.equal(opts.env.DFL_IMAGE_MODEL, 'test-model');
  assert.equal(opts.env.OPENAI_API_KEY, undefined);
  assert.equal(opts.env.DFL_IMAGE_API_KEY, undefined);
  assert.equal(opts.env.OTHER_PROVIDER_KEY, undefined);
  assert.equal(opts.env.CODEX_HOME, process.env.CODEX_HOME);
  assert.ok(args.at(-1).endsWith('server.py'));
  assert.ok(exe.startsWith(home));
  const child = new EventEmitter();
  child.exitCode = 0;
  child.signalCode = null;
  process.nextTick(() => child.emit('close', 0, null));
  return child;
};
assert.throws(() => launcher.main(), /failed/);
assert.equal(starts, 0);
failPip = false;
launcher.main();
launcher.main();
assert.equal(starts, 2);
assert.equal(setups.filter(args => args.includes('venv')).length, 2);
assert.equal(setups.filter(args => args.includes('pip')).length, 2);
assert.equal(fs.existsSync(process.env.CODEX_HOME), false);
process.env.DFL_IMAGE_SOURCE = 'manual';
assert.throws(() => launcher.main(), /CC Switch/);
'''
        with tempfile.TemporaryDirectory() as home:
            env = {key: value for key, value in os.environ.items() if key.upper() in {
                'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'SYSTEMDRIVE', 'COMSPEC', 'PATHEXT'}}
            env.update({'TEST_HOME': home, 'HOME': home, 'USERPROFILE': home})
            result = subprocess.run([shutil.which('node'), '-e', script,
                                     str(ROOT / 'bin/dafeilong-image-mcp.cjs')],
                                    cwd=home, env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    shell=False, check=False, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', errors='replace'))
            self.assertEqual(result.stdout, b'')
            self.assertNotIn(b'unrelated-secret', result.stderr)


if __name__ == '__main__':
    unittest.main()
