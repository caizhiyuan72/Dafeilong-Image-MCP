"""Offline installer tests. No CLI, package installation or API access required."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import credentials
import install


class ImageConfigTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        environment = mock.patch.dict(os.environ, {}, clear=False)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop(credentials.KEY_ENV, None)
        os.environ.pop(credentials.PAID_ENV, None)
        os.environ.pop(credentials.SOURCE_ENV, None)
        os.environ.pop(credentials.MODEL_ENV, None)
        self.output = io.StringIO()
        capture = contextlib.redirect_stdout(self.output)
        capture.__enter__()
        self.addCleanup(capture.__exit__, None, None, None)

    def write_record(self, record):
        payload = json.dumps(record).encode('utf-8')
        if os.name == 'nt':
            payload = b'DFL-DPAPI-1\n' + credentials._dpapi(payload)
        else:
            payload = b'DFL-PRIVATE-1\n' + payload
        path = self.root / credentials.KEY_FILE
        path.touch(mode=0o600)
        path.write_bytes(payload)
        return payload

    def test_v1_defaults_and_consent_are_preserved_without_rewrite(self):
        for paid in (True, False):
            original = self.write_record({'version': 1, 'key': 'old-secret', 'paid': paid,
                                          'base_url': 'https://ignored.example/v1',
                                          'model': 'ignored'})
            config = credentials.resolve_config(self.root)
            self.assertEqual(config, credentials.Config('old-secret', paid))
            self.assertEqual(config.base_url, 'https://ccc.caizhiyuanyuan.top/v1')
            self.assertEqual(config.model, 'gpt-image-2.6-1k')
            self.assertEqual(credentials.read_saved(self.root), ('old-secret', paid))
            self.assertEqual((self.root / credentials.KEY_FILE).read_bytes(), original)

    def test_v2_binding_disable_and_environment_isolation(self):
        endpoint = 'https://relay.example/api/v1'
        credentials.save(self.root, 'saved-secret', True, endpoint, 'vendor/paint-v3')
        saved = credentials.Config('saved-secret', True, endpoint, 'vendor/paint-v3')
        self.assertEqual(credentials.resolve_config(self.root), saved)
        self.assertNotIn('saved-secret', repr(saved))
        raw = (self.root / credentials.KEY_FILE).read_bytes()
        if os.name == 'nt':
            self.assertNotIn(b'relay.example', raw)
            self.assertNotIn(b'vendor/paint-v3', raw)
        else:
            self.assertEqual(json.loads(raw.split(b'\n', 1)[1])['version'], 2)
        os.environ[credentials.KEY_ENV] = 'environment-secret'
        with mock.patch.object(credentials, 'read_saved_config', side_effect=AssertionError):
            self.assertEqual(credentials.resolve_config(self.root),
                             credentials.Config('environment-secret', False))
            os.environ[credentials.PAID_ENV] = '1'
            self.assertEqual(credentials.resolve_config(self.root),
                             credentials.Config('environment-secret', True))
            os.environ[credentials.KEY_ENV] = ''
            self.assertEqual(credentials.resolve_config(self.root), credentials.Config(None, False))
        os.environ.pop(credentials.KEY_ENV)
        credentials.disable(self.root)
        self.assertEqual(credentials.resolve_config(self.root),
                         credentials.Config('saved-secret', False, endpoint, 'vendor/paint-v3'))
        self.assertEqual(credentials.resolve(self.root), ('saved-secret', False))

    def test_invalid_v2_fails_closed(self):
        record = {'version': 2, 'key': 'saved-secret', 'paid': True,
                  'base_url': 'https://relay.example/v1', 'model': 'paint'}
        for change in ({'base_url': 'http://relay.example/v1'}, {'model': 'bad\nmodel'},
                       {'version': 3}, {'paid': 1}, {'base_url': None}):
            self.write_record({**record, **change})
            with self.assertRaises(credentials.CredentialError):
                credentials.resolve_config(self.root)
        del record['model']
        self.write_record(record)
        with self.assertRaises(credentials.CredentialError):
            credentials.resolve_config(self.root)

    def test_safe_base_urls(self):
        normalize = credentials.normalize_base_url
        for value, expected in (
                ('https://relay.example', 'https://relay.example/v1'),
                ('https://relay.example/', 'https://relay.example/v1'),
                ('https://relay.example:8443/openai/api/', 'https://relay.example:8443/openai/api'),
                ('http://127.0.0.1:8080/v2', 'http://127.0.0.1:8080/v2'),
                ('http://localhost:8080', 'http://127.0.0.1:8080/v1'),
                ('http://[::1]:8000', 'http://[::1]:8000/v1')):
            self.assertEqual(normalize(value), expected)
        for value in ('', 'ftp://relay.example', 'http://relay.example',
                      'http://127.0.0.1.evil.example', 'http://localhost.evil.example',
                      'http://192.168.1.1', 'http://[::2]', 'https://',
                      'https://user:pass@relay.example/v1', 'https://@relay.example',
                      'https://relay.example/v1?', 'https://relay.example/#',
                      'https://relay.example/v1?key=secret', 'https://relay.example:0',
                      'https://relay.example:99999', 'https://relay.example:bad',
                      'https://relay.example\r\nX-Header: bad', 'https://relay.example\t/v1',
                      'https://relay.example\\evil', 'https://relay.example/%0d%0a',
                      'https://relay.example/../v1', 'https://relay.example//evil',
                      'https://[::1]evil.example/v1', 'https://relay.example/ bad'):
            with self.subTest(value=value), self.assertRaises(credentials.CredentialError):
                normalize(value)

    def test_model_ids_filter_controls_duplicates_and_reflected_key(self):
        values = ['text-model', 'flux-pro', 'flux-pro', 'vendor/image-1', '', None,
                  'bad\x1b[31m', 'bad\nline', 'bad\rline', 'bad\u202eID',
                  'bad\x7f', 'bad\u0085', 'x' * 257, ' padded ', 'fake-secret',
                  'echo-fake-secret', '绘图模型']
        data = [{'id': value} for value in values] + [None, {}, 42]
        self.assertEqual(credentials._model_ids({'data': data}, 'fake-secret'),
                         ['text-model', 'flux-pro', 'vendor/image-1', '绘图模型'])
        self.assertEqual(credentials._model_ids({'data': {}}, 'fake-secret'), [])
        self.assertEqual(credentials._model_ids([], 'fake-secret'), [])

    def test_discovery_is_one_direct_get_and_never_follows_redirects(self):
        with mock.patch.object(credentials.http.client, 'HTTPSConnection') as factory, \
                mock.patch.object(credentials.http.client, 'HTTPConnection') as plain:
            client = factory.return_value
            response = client.getresponse.return_value
            response.status = 302
            response.read.return_value = b'sensitive body fake-secret'
            result = credentials.fetch_models('https://relay.example/api/v1', 'fake-secret')
            self.assertEqual(result, [])
            factory.assert_called_once_with('relay.example', None, timeout=15)
            plain.assert_not_called()
            client.request.assert_called_once()
            self.assertEqual(client.request.call_args.args, ('GET', '/api/v1/models'))
            self.assertEqual(client.request.call_args.kwargs['headers']['Authorization'],
                             'Bearer fake-secret')
            response.read.assert_not_called()
            client.close.assert_called_once()
            self.assertNotIn('fake-secret', self.output.getvalue())
            self.assertNotIn('sensitive body', self.output.getvalue())

    def test_discovery_limits_and_sanitizes_failures(self):
        with mock.patch.object(credentials.http.client, 'HTTPSConnection') as factory:
            client = factory.return_value
            response = client.getresponse.return_value
            response.status = 200
            for body in (b'not json fake-secret', b'{}', b'x' * (credentials.MAX_LIST_BYTES + 1)):
                response.read.return_value = body
                self.assertEqual(credentials.fetch_models('https://relay.example', 'fake-secret'), [])
            response.read.assert_called_with(credentials.MAX_LIST_BYTES + 1)
            client.request.side_effect = TimeoutError('fake-secret')
            self.assertEqual(credentials.fetch_models('https://relay.example', 'fake-secret'), [])
            self.assertEqual(client.request.call_count, 4)
            self.assertNotIn('fake-secret', self.output.getvalue())

    def test_number_selection_all_and_manual_fallback(self):
        models = ['chat-basic', 'flux-pro', 'vendor/image-1']
        endpoint = 'https://relay.example/v1'
        with mock.patch('builtins.input', side_effect=['0', '99', '2']):
            self.assertEqual(credentials.choose_model(models, endpoint, 'fake-secret'),
                             'vendor/image-1')
        self.assertNotIn('chat-basic', self.output.getvalue())
        with mock.patch('builtins.input', side_effect=['A', '1']):
            self.assertEqual(credentials.choose_model(models, endpoint, 'fake-secret'), 'chat-basic')
        with mock.patch('builtins.input', side_effect=['M', 'unlisted-model']):
            self.assertEqual(credentials.choose_model(models, endpoint, 'fake-secret'),
                             'unlisted-model')
        with mock.patch('builtins.input', side_effect=['', 'bad\x1b', 'manual-id']):
            self.assertEqual(credentials.choose_model([], endpoint, 'fake-secret'), 'manual-id')
        with mock.patch('builtins.input', return_value=''):
            self.assertEqual(credentials.choose_model([], credentials.DEFAULT_BASE_URL, 'fake-secret'),
                             credentials.DEFAULT_MODEL)

    def test_interactive_setup_uses_only_entered_key_and_no_image_call(self):
        os.environ[credentials.KEY_ENV] = 'unrelated-environment-key'
        os.environ[credentials.PAID_ENV] = '1'
        credentials.save(self.root, 'unrelated-saved-key', True)
        endpoint = 'https://relay.example/api/v1'

        def hidden(prompt):
            self.assertIn('GET ' + endpoint + '/models', self.output.getvalue())
            return 'entered-secret'

        with mock.patch.object(sys.stdin, 'isatty', return_value=True), \
                mock.patch.object(sys.stderr, 'isatty', return_value=True), \
                mock.patch.object(credentials.getpass, 'getpass', side_effect=hidden), \
                mock.patch.object(credentials.http.client, 'HTTPSConnection') as factory, \
                mock.patch.object(credentials, 'resolve_config', side_effect=AssertionError), \
                mock.patch('builtins.input', side_effect=[endpoint, '1', 'allow']):
            client = factory.return_value
            response = client.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"data":[{"id":"chat"},{"id":"flux-pro"}]}'
            credentials.set_interactive(self.root)
            client.request.assert_called_once()
            self.assertEqual(client.request.call_args.args, ('GET', '/api/v1/models'))
            self.assertEqual(client.request.call_args.kwargs['headers']['Authorization'],
                             'Bearer entered-secret')
        self.assertEqual(credentials.read_saved_config(self.root),
                         credentials.Config('entered-secret', False, endpoint, 'flux-pro'))
        for secret in ('entered-secret', 'unrelated-environment-key', 'unrelated-saved-key'):
            self.assertNotIn(secret, self.output.getvalue())

    def test_interactive_default_endpoint_manual_model_and_exact_allow(self):
        with mock.patch.object(sys.stdin, 'isatty', return_value=True), \
                mock.patch.object(sys.stderr, 'isatty', return_value=True), \
                mock.patch.object(credentials.getpass, 'getpass', return_value='entered-secret'), \
                mock.patch.object(credentials, 'fetch_models', return_value=[]) as discovery, \
                mock.patch('builtins.input', side_effect=['', '', 'ALLOW']):
            credentials.set_interactive(self.root)
            discovery.assert_called_once_with(credentials.DEFAULT_BASE_URL, 'entered-secret')
        self.assertEqual(credentials.read_saved_config(self.root),
                         credentials.Config('entered-secret', True))


class PermissionTests(unittest.TestCase):
    @unittest.skipUnless(os.name == 'nt', 'Windows only')
    def test_elevated_writes_blocked_before_setup(self):
        with mock.patch.object(credentials.ctypes, 'WinDLL') as dll, mock.patch.object(install, 'home_path') as home:
            dll.return_value.IsUserAnAdmin.return_value = 1
            for action in ('install', 'set-key', 'disable-paid'):
                with self.assertRaisesRegex(credentials.CredentialError, 'non-administrator'):
                    install.main([action])
            home.assert_not_called()
            dll.return_value.IsUserAnAdmin.return_value = 0
            credentials.require_standard_user()

    def test_permission_error_is_distinct(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / credentials.KEY_FILE).touch(mode=0o600)
            with mock.patch.object(Path, 'read_bytes', side_effect=PermissionError('private')):
                with self.assertRaises(credentials.CredentialAccessDenied) as error:
                    credentials.read_saved(root)
                self.assertNotIn('private', str(error.exception))


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.home = self.base / '测试 Codex Home'
        self.home.mkdir()
        self.root = self.home / install.INSTALL_DIR
        self.config = self.home / 'config.toml'
        self.original = ('# existing settings\r\nmodel = "keep-model"\r\n'
                         'model_provider = "keep-provider"\r\n'
                         '[model_providers.keep-provider]\r\nname = "Keep"\r\n'
                         '[mcp_servers.dfl_image]\r\ncommand = "old-server"\r\n'
                         '[mcp_servers.other]\r\ncommand = "other-server"').encode()
        self.config.write_bytes(self.original)
        self.cli = self.base / 'Codex CLI.exe'
        self.cli.write_bytes(b'mock')
        self.cli.chmod(0o700)
        self.calls = []
        self.fail_probe = False
        self.fail_cli = False
        self.out = io.StringIO()
        output = contextlib.redirect_stdout(self.out)
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)
        env = mock.patch.dict(os.environ, {
            'CODEX_HOME': str(self.home),
            'DFL_IMAGE_API_KEY': 'fake-secret-for-leak-test',
            'DFL_IMAGE_ALLOW_PAID': '1',
            'OPENAI_API_KEY': 'other-fake-secret'})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(credentials.SOURCE_ENV, None)
        os.environ.pop(credentials.MODEL_ENV, None)
        patch = mock.patch.object(install.subprocess, 'run', side_effect=self.fake_run)
        patch.start()
        self.addCleanup(patch.stop)

    def fake_run(self, args, **kwargs):
        self.calls.append(args)
        env = kwargs['env']
        self.assertNotIn('DFL_IMAGE_API_KEY', env)
        self.assertNotIn('DFL_IMAGE_ALLOW_PAID', env)
        self.assertNotIn('OPENAI_API_KEY', env)
        self.assertNotIn('fake-secret-for-leak-test', repr(args))
        self.assertFalse(kwargs['shell'])
        if args[0] == str(self.cli):
            self.assertEqual(args[1:5], ['mcp', 'add', install.NAME, '--'])
            self.assertNotEqual(Path(env['CODEX_HOME']), self.home)
            self.assertEqual(Path(kwargs['cwd']), Path(env['CODEX_HOME']))
            self.assertEqual(self.config.read_bytes()[:len(self.original)], self.original)
            if self.fail_cli:
                return subprocess.CompletedProcess(args, 1, b'', b'fake-secret-for-leak-test')
            contents = ('[mcp_servers.' + install.NAME + ']\ncommand = ' +
                        json.dumps(args[5], ensure_ascii=False) + '\nargs = ' +
                        json.dumps(args[6:], ensure_ascii=False) + '\n')
            (Path(env['CODEX_HOME']) / 'config.toml').write_text(contents, encoding='utf-8')
        elif 'venv' in args:
            python = install.python_in(Path(args[-1]))
            python.parent.mkdir(parents=True)
            python.write_bytes(b'mock python')
        elif 'pip' in args:
            self.assertIn('--no-input', args)
            self.assertTrue(Path(args[-1]).is_file())
        elif args[-1].endswith('probe.py'):
            self.assertTrue(Path(args[-1]).is_file())
            return subprocess.CompletedProcess(args, 1 if self.fail_probe else 0,
                                               b'DFL_TOOLS_OK\n', b'')
        else:
            self.fail('Unexpected subprocess: ' + repr(args))
        return subprocess.CompletedProcess(args, 0, b'', b'')

    def do_install(self, *more):
        install.main(['install', '--codex', str(self.cli), *more])

    def test_install_status_idempotence_and_uninstall(self):
        self.do_install()
        first = self.config.read_bytes()
        self.assertTrue(first.startswith(self.original))
        parsed = install.parse_config(first)
        entry = parsed['mcp_servers'][install.NAME]
        self.assertEqual(parsed['model'], 'keep-model')
        self.assertEqual(parsed['model_provider'], 'keep-provider')
        self.assertEqual(parsed['mcp_servers']['dfl_image']['command'], 'old-server')
        self.assertNotIn('env', entry)
        self.assertEqual(entry['args'][-1], str(self.root / 'server.py'))
        self.assertTrue(Path(entry['command']).is_file())
        skill = self.home / 'skills' / install.SKILL / 'SKILL.md'
        self.assertTrue(skill.is_file())
        self.assertNotIn(b'fake-secret', first)
        install.main(['status'])
        self.do_install()
        self.assertEqual(first, self.config.read_bytes())
        self.assertEqual(sum('pip' in call for call in self.calls), 1)
        self.assertNotIn('fake-secret', self.out.getvalue())
        unrelated = skill.parent / 'personal.txt'
        unrelated.write_text('keep', encoding='utf-8')
        install.main(['uninstall'])
        self.assertEqual(self.config.read_bytes(), self.original)
        self.assertFalse(skill.exists())
        self.assertEqual(unrelated.read_text(encoding='utf-8'), 'keep')
        install.main(['uninstall'])
        self.assertEqual(self.config.read_bytes(), self.original)
        self.do_install()
        self.assertEqual(self.config.read_bytes(), first)

    def test_explicit_home_isolation_and_offline_wheels(self):
        other = self.base / 'isolated home'
        wheels = self.base / 'wheels'
        wheels.mkdir()
        install.main(['install', '--no-cli', '--codex-home', str(other),
                      '--wheelhouse', str(wheels)])
        self.assertEqual(self.config.read_bytes(), self.original)
        self.assertFalse(self.root.exists())
        self.assertTrue((other / 'config.toml').is_file())
        pip = next(call for call in self.calls if 'pip' in call)
        self.assertIn('--no-index', pip)
        self.assertIn(str(wheels), pip)

    def test_fallback_without_discoverable_cli(self):
        with mock.patch.object(install, 'find_codex', return_value=None):
            install.main(['install'])
        self.assertIn(install.NAME, install.parse_config(self.config.read_bytes())['mcp_servers'])

    def test_name_collision_preserves_everything(self):
        original = self.original + ('\n[mcp_servers.' + install.NAME + ']\ncommand="personal"\n').encode()
        self.config.write_bytes(original)
        with self.assertRaises(install.InstallError):
            self.do_install()
        self.assertEqual(self.config.read_bytes(), original)
        self.assertFalse(self.root.exists())
        self.assertEqual(self.calls, [])

    def test_foreign_skill_is_preserved(self):
        skill = self.home / 'skills' / install.SKILL / 'SKILL.md'
        skill.parent.mkdir(parents=True)
        skill.write_bytes(b'personal skill')
        with self.assertRaises(install.InstallError):
            self.do_install()
        self.assertEqual(skill.read_bytes(), b'personal skill')
        self.assertEqual(self.config.read_bytes(), self.original)

    def test_invalid_toml_is_not_rewritten(self):
        self.config.write_bytes(b'[broken')
        with self.assertRaises(install.InstallError):
            self.do_install()
        self.assertEqual(self.config.read_bytes(), b'[broken')
        self.assertEqual(self.calls, [])

    def test_failed_handshake_rolls_back_scripts_and_registration(self):
        self.fail_probe = True
        with self.assertRaises(install.InstallError):
            self.do_install()
        self.assertEqual(self.config.read_bytes(), self.original)
        self.assertFalse((self.root / 'server.py').exists())
        self.assertFalse((self.home / 'skills' / install.SKILL / 'SKILL.md').exists())
        self.fail_probe = False
        self.do_install()

    def test_failed_cli_does_not_modify_config_or_echo_output(self):
        self.fail_cli = True
        with self.assertRaises(install.InstallError) as result:
            self.do_install()
        self.assertNotIn('fake-secret', str(result.exception))
        self.assertEqual(self.config.read_bytes(), self.original)

    def test_modified_registration_blocks_uninstall(self):
        self.do_install()
        changed = self.config.read_bytes().replace(b'tool_timeout_sec = 240',
                                                  b'tool_timeout_sec = 999')
        self.config.write_bytes(changed)
        with self.assertRaises(install.InstallError):
            install.main(['uninstall'])
        self.assertEqual(self.config.read_bytes(), changed)
        self.assertTrue((self.root / 'server.py').exists())

    def test_modified_skill_blocks_upgrade(self):
        self.do_install()
        skill = self.home / 'skills' / install.SKILL / 'SKILL.md'
        skill.write_bytes(b'customized')
        previous = self.config.read_bytes()
        with self.assertRaises(install.InstallError):
            self.do_install()
        self.assertEqual(self.config.read_bytes(), previous)
        self.assertEqual(skill.read_bytes(), b'customized')

    def test_failed_upgrade_keeps_existing_installation(self):
        self.do_install()
        previous = self.config.read_bytes()
        manifest = (self.root / 'managed.json').read_bytes()
        self.fail_probe = True
        with self.assertRaises(install.InstallError):
            self.do_install('--rebuild')
        self.assertEqual(self.config.read_bytes(), previous)
        self.assertEqual((self.root / 'managed.json').read_bytes(), manifest)

    def test_unrelated_later_table_survives_uninstall(self):
        self.do_install()
        extra = b'\n[projects.example]\ntrust_level = "trusted"\n'
        self.config.write_bytes(self.config.read_bytes() + extra)
        install.main(['uninstall'])
        self.assertEqual(self.config.read_bytes(), self.original + extra)

    def test_status_is_offline_and_does_not_expose_private_endpoint_or_key(self):
        self.do_install()
        original = self.config.read_bytes()
        os.environ.pop(credentials.KEY_ENV)
        os.environ.pop(credentials.PAID_ENV)
        credentials.save(self.root, 'private-status-secret', True,
                         'https://private-relay.example/internal/v1', 'vendor/image-v3')
        with mock.patch.object(credentials, 'fetch_models', side_effect=AssertionError), \
                mock.patch.object(credentials.http.client, 'HTTPSConnection', side_effect=AssertionError):
            install.main(['status'])
        output = self.out.getvalue()
        self.assertIn('Image endpoint: custom', output)
        self.assertIn('Image model: vendor/image-v3', output)
        self.assertIn('Paid permission: enabled', output)
        self.assertNotIn('private-status-secret', output)
        self.assertNotIn('private-relay.example', output)
        self.assertEqual(self.config.read_bytes(), original)

    def test_private_store_consent_and_environment_precedence(self):
        self.do_install()
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(credentials.KEY_ENV, None)
            os.environ.pop(credentials.PAID_ENV, None)
            self.assertEqual(credentials.resolve(self.root), (None, False))
            credentials.save(self.root, 'fake-private-key', False)
            self.assertEqual(credentials.resolve(self.root), ('fake-private-key', False))
            credentials.save(self.root, 'fake-private-key', True)
            self.assertEqual(credentials.resolve(self.root), ('fake-private-key', True))
            path = self.root / credentials.KEY_FILE
            if os.name == 'nt':
                self.assertNotIn(b'fake-private-key', path.read_bytes())
            else:
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            os.environ[credentials.KEY_ENV] = 'another-fake-key'
            self.assertEqual(credentials.resolve(self.root), ('another-fake-key', False))
            os.environ[credentials.PAID_ENV] = '1'
            self.assertEqual(credentials.resolve(self.root), ('another-fake-key', True))
            os.environ.pop(credentials.KEY_ENV)
            credentials.disable(self.root)
            self.assertEqual(credentials.resolve(self.root), ('fake-private-key', False))
            credentials.clear(self.root)
            self.assertEqual(credentials.resolve(self.root), (None, False))


if __name__ == '__main__':
    unittest.main()
