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
