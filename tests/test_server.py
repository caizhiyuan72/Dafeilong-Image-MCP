"""Optional offline server tests using installed dependencies and a mocked API."""
import base64
import importlib.util
import io
import os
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
    _actual_route = server._configured_api_route
    from PIL import Image


@unittest.skipUnless(HAS_DEPS, 'Run with the installed private venv for server tests')
class ServerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dest = Path(temp.name) / 'assets'
        environment = mock.patch.dict(os.environ, {'DFL_IMAGE_SOURCE': 'manual',
                                                   'CODEX_HOME': temp.name})
        environment.start()
        self.addCleanup(environment.stop)
        out = io.BytesIO()
        Image.new('RGB', (8, 6), (20, 80, 140)).save(out, format='PNG')
        self.raw = out.getvalue()
        self.encoded = base64.b64encode(self.raw).decode('ascii')
        auth = mock.patch.object(server.credentials, 'resolve_config',
                                 return_value=server.credentials.Config('fake-key', True))
        self.auth = auth.start()
        self.addCleanup(auth.stop)
        sdk = mock.patch.object(server, 'OpenAI')
        self.sdk = sdk.start()
        self.addCleanup(sdk.stop)
        transport = mock.patch.object(server.httpx, 'Client')
        self.transport = transport.start()
        self.addCleanup(transport.stop)
        route = mock.patch.object(server, '_configured_api_route', return_value=True)
        self.route = route.start()
        self.addCleanup(route.stop)
        self.generate_image = lambda *args, **kwargs: server.generate_image(*args, api_session_confirmed=True, **kwargs)
        self.generate = self.sdk.return_value.images.generate
        self.generate.return_value = SimpleNamespace(data=[SimpleNamespace(b64_json=self.encoded)])

    def test_official_unknown_and_unconfirmed_prevent_charges(self):
        with self.assertRaises(RuntimeError):
            server.generate_image('test', str(self.dest))
        self.route.return_value = False
        with self.assertRaises(RuntimeError):
            self.generate_image('test', str(self.dest))
        self.auth.assert_not_called()
        self.sdk.assert_not_called()
        self.assertFalse(self.dest.exists())

    def test_configured_route_detection(self):
        path = self.dest.parent / 'config.toml'
        # Call the actual function, temporarily replace the setUp mock.
        with mock.patch.object(server, '_configured_api_route', new=_actual_route):
            for content, expected in [
                ('', False),
                ('model_provider = "openai"\n', False),
                ('model_provider = "custom"\n[model_providers.custom]\nbase_url = "https://relay.example/v1"\n', True),
                ('model_provider = "custom"\n[model_providers.custom]\nbase_url = "https://api.openai.com/v1"\n', False),
                ('model_provider = "relay"\n[model_providers.relay]\nbase_url = "http://127.0.0.1:15722/v1"\n', True),
                ('[bad', False),
            ]:
                path.write_text(content, encoding='utf-8')
                self.assertEqual(server._configured_api_route(path), expected)

    def test_output_is_path_only_by_default(self):
        result = self.generate_image('test bitmap', str(self.dest))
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

    def test_selected_endpoint_and_model_reach_sdk(self):
        endpoint = 'https://relay.example:8443/openai/v1'
        server.credentials.save(self.dest.parent, 'selected-secret', True,
                                endpoint, 'vendor/paint-v3')
        self.auth.return_value = server.credentials.read_saved_config(self.dest.parent)
        result = self.generate_image('custom bitmap', str(self.dest))
        self.sdk.assert_called_once()
        options = self.sdk.call_args.kwargs
        self.assertEqual(options['api_key'], 'selected-secret')
        self.assertEqual(options['base_url'], endpoint)
        self.assertEqual(options['max_retries'], 0)
        self.generate.assert_called_once_with(model='vendor/paint-v3', prompt='custom bitmap',
                                              size='1024x1024', n=1, response_format='b64_json')
        self.assertIn('vendor/paint-v3', result[0].text)
        self.assertNotIn('selected-secret', result[0].text)
        self.assertNotIn('relay.example', result[0].text)
        self.assertFalse(self.transport.call_args.kwargs['follow_redirects'])
        self.assertFalse(self.transport.call_args.kwargs['trust_env'])

    def test_request_guard_rejects_redirects_and_unrelated_headers(self):
        endpoint = 'https://relay.example/api/v1'
        self.auth.return_value = server.credentials.Config('selected-secret', True,
                                                           endpoint, 'paint-v3')
        self.generate_image('custom bitmap', str(self.dest))
        hook = self.transport.call_args.kwargs['event_hooks']['request'][0]
        for url in ('https://other.example/api/v1/images/generations',
                    endpoint + '/models', endpoint + '/images/generations?other=1'):
            with self.assertRaises(RuntimeError):
                hook(server.httpx.Request('POST', url, json={}))
        target = endpoint + '/images/generations'
        request = server.httpx.Request('POST', target, json={'model': 'paint-v3'}, headers={
            'Authorization': 'Bearer unrelated-secret', 'Cookie': 'unrelated-cookie',
            'OpenAI-Organization': 'unrelated-org', 'X-Api-Key': 'other-key'})
        hook(request)
        self.assertEqual(request.headers['Authorization'], 'Bearer selected-secret')
        self.assertEqual(request.headers['Host'], 'relay.example')
        self.assertNotIn('Cookie', request.headers)
        self.assertNotIn('OpenAI-Organization', request.headers)
        self.assertNotIn('X-Api-Key', request.headers)
        with self.assertRaises(RuntimeError):
            hook(request)

    def test_custom_endpoint_blocked_before_authorization(self):
        self.auth.return_value = server.credentials.Config('selected-secret', False,
                                                           'https://relay.example/v1', 'paint')
        with self.assertRaisesRegex(RuntimeError, 'disabled'):
            self.generate_image('test', str(self.dest))
        self.transport.assert_not_called()
        self.sdk.assert_not_called()
        self.generate.assert_not_called()
        self.assertFalse(self.dest.exists())

    def test_access_denied_is_distinct_and_never_requests(self):
        self.auth.side_effect = server.credentials.CredentialAccessDenied('sensitive detail')
        with self.assertRaisesRegex(RuntimeError, 'access denied') as error:
            self.generate_image('test', str(self.dest))
        self.assertNotIn('sensitive detail', str(error.exception))
        self.transport.assert_not_called()
        self.sdk.assert_not_called()

    def test_tool_cannot_override_private_settings(self):
        for name in ('base_url', 'model', 'api_key', 'key', 'paid', 'allowed'):
            with self.assertRaises(TypeError):
                self.generate_image('test', str(self.dest), **{name: 'override'})
        self.transport.assert_not_called()
        self.sdk.assert_not_called()

    def test_inline_is_opt_in(self):
        result = self.generate_image('test', str(self.dest), include_image=True)
        self.assertEqual(result[1].type, 'image')
        self.assertEqual(result[1].data, self.encoded)

    def test_permission_and_key_required_before_any_request(self):
        for auth in [(None, False), ('fake-key', False)]:
            self.auth.return_value = server.credentials.Config(*auth)
            with self.assertRaises(RuntimeError):
                self.generate_image('test', str(self.dest))
        self.sdk.assert_not_called()
        self.assertFalse(self.dest.exists())

    def test_invalid_prompt_and_relative_destination_rejected(self):
        for prompt in ['', '  ', 'a' * 12001]:
            with self.assertRaises(ValueError):
                self.generate_image(prompt, str(self.dest))
        with self.assertRaises(ValueError):
            self.generate_image('test', 'relative/assets')
        self.sdk.assert_not_called()

    def test_url_only_invalid_base64_and_multiple_images_rejected(self):
        item = SimpleNamespace(b64_json=self.encoded)
        for data in [[], [item, item], [SimpleNamespace(url='https://example.invalid/image')],
                     [SimpleNamespace(b64_json='!!!')], [SimpleNamespace(b64_json='YWJj')]]:
            self.generate.return_value = SimpleNamespace(data=data)
            with self.assertRaises((ValueError, RuntimeError)):
                self.generate_image('test', str(self.dest))
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_service_error_is_sanitized_without_retry(self):
        self.generate.side_effect = RuntimeError('sensitive fake-key')
        with self.assertRaises(RuntimeError) as result:
            self.generate_image('test', str(self.dest))
        self.assertNotIn('fake-key', str(result.exception))
        self.generate.assert_called_once()


if __name__ == '__main__':
    unittest.main()
