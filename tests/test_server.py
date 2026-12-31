"""Optional offline server tests using installed dependencies and a mocked API."""
import base64
import importlib.util
import io
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
HAS_DEPS = all(importlib.util.find_spec(name) is not None
               for name in ('mcp', 'openai', 'httpx', 'PIL'))
if HAS_DEPS:
    import server
    from PIL import Image


@unittest.skipUnless(HAS_DEPS, 'Run with the installed private venv for server tests')
class ServerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dest = Path(temp.name) / 'assets'
        out = io.BytesIO()
        Image.new('RGB', (8, 6), (20, 80, 140)).save(out, format='PNG')
        self.raw = out.getvalue()
        self.encoded = base64.b64encode(self.raw).decode('ascii')
        auth = mock.patch.object(server.credentials, 'resolve', return_value=('fake-key', True))
        self.auth = auth.start()
        self.addCleanup(auth.stop)
        sdk = mock.patch.object(server, 'OpenAI')
        self.sdk = sdk.start()
        self.addCleanup(sdk.stop)
        transport = mock.patch.object(server.httpx, 'Client')
        transport.start()
        self.addCleanup(transport.stop)
        self.generate = self.sdk.return_value.images.generate
        self.generate.return_value = SimpleNamespace(data=[SimpleNamespace(b64_json=self.encoded)])

    def test_output_is_path_only_by_default(self):
        result = server.generate_image('test bitmap', str(self.dest))
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].type, 'text')
        files = list(self.dest.glob('dfl-*.png'))
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].read_bytes(), self.raw)
        self.assertIn(str(files[0]), result[0].text)
        self.assertNotIn(self.encoded, result[0].text)
        self.generate.assert_called_once_with(model='gpt-image-2.6-1k', prompt='test bitmap',
                                               size='1024x1024', n=1, response_format='b64_json')
        self.assertEqual(self.sdk.call_args.kwargs['max_retries'], 0)
        self.assertEqual(self.sdk.call_args.kwargs['base_url'], 'https://ccc.caizhiyuanyuan.top/v1')

    def test_inline_is_opt_in(self):
        result = server.generate_image('test', str(self.dest), include_image=True)
        self.assertEqual(result[1].type, 'image')
        self.assertEqual(result[1].data, self.encoded)

    def test_permission_and_key_required_before_any_request(self):
        for auth in [(None, False), ('fake-key', False)]:
            self.auth.return_value = auth
            with self.assertRaises(RuntimeError):
                server.generate_image('test', str(self.dest))
        self.sdk.assert_not_called()
        self.assertFalse(self.dest.exists())

    def test_invalid_prompt_and_relative_destination_rejected(self):
        for prompt in ['', '  ', 'a' * 12001]:
            with self.assertRaises(ValueError):
                server.generate_image(prompt, str(self.dest))
        with self.assertRaises(ValueError):
            server.generate_image('test', 'relative/assets')
        self.sdk.assert_not_called()

    def test_url_only_invalid_base64_and_multiple_images_rejected(self):
        item = SimpleNamespace(b64_json=self.encoded)
        for data in [[], [item, item], [SimpleNamespace(url='https://example.invalid/image')],
                     [SimpleNamespace(b64_json='!!!')], [SimpleNamespace(b64_json='YWJj')]]:
            self.generate.return_value = SimpleNamespace(data=data)
            with self.assertRaises((ValueError, RuntimeError)):
                server.generate_image('test', str(self.dest))
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_service_error_is_sanitized_without_retry(self):
        self.generate.side_effect = RuntimeError('sensitive fake-key')
        with self.assertRaises(RuntimeError) as result:
            server.generate_image('test', str(self.dest))
        self.assertNotIn('fake-key', str(result.exception))
        self.generate.assert_called_once()


if __name__ == '__main__':
    unittest.main()
