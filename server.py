"""Local stdio MCP server. One paid request at most per generate_image call."""
import base64
import binascii
import io
import ipaddress
import logging
import os
import socket
import sys
import uuid
import tomllib
from urllib.parse import urlsplit
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    # Keep SDK request details and exceptions out of the MCP process logs.
    logging.disable(logging.CRITICAL)

import credentials

# Importing this module for offline tests must never inspect a user's profile.
_CC = (credentials.CCSwitchSession()
       if __name__ == '__main__' and os.environ.get(credentials.SOURCE_ENV) == 'ccswitch'
       else None)

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ImageContent, TextContent
from openai import OpenAI
from PIL import Image

mcp = FastMCP('大肥龙生图')
MAX_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 16 * 1024 * 1024
FORMATS = {'PNG': ('.png', 'image/png'), 'JPEG': ('.jpg', 'image/jpeg'),
           'WEBP': ('.webp', 'image/webp')}


def _cc_mode():
    return _CC is not None or os.environ.get(credentials.SOURCE_ENV) == 'ccswitch'


def _cc_config():
    if _CC is None:
        raise credentials.SwitchError('CC Switch binding unavailable. Restart Codex.')
    return credentials.resolve_config(ROOT, session=_CC)


def _public_address(host, port):
    answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM,
                                 proto=socket.IPPROTO_TCP)
    addresses = []
    for family, _, _, _, address in answers:
        if family not in (socket.AF_INET, socket.AF_INET6):
            raise ValueError('Unsupported address family.')
        ip = ipaddress.ip_address(address[0])
        if (not ip.is_global or ip.is_multicast or ip.is_unspecified or
                ip.is_loopback or ip.is_link_local or ip.is_reserved or
                (ip.version == 6 and (ip.ipv4_mapped is not None or
                                     ip.sixtofour is not None or ip.teredo is not None or
                                     ip in ipaddress.ip_network('64:ff9b::/96') or
                                     ip in ipaddress.ip_network('64:ff9b:1::/48')))):
            raise ValueError('Non-public image destination blocked.')
        addresses.append(ip)
    if not addresses:
        raise ValueError('No public image destination.')
    # Choose exactly one validated address. Never resolve the hostname a second time.
    return str(min(addresses, key=lambda ip: ip.version))


class _SwitchTransport(httpx.HTTPTransport):
    """Connect to a checked public IP with the original HTTPS Host and TLS SNI."""

    def __init__(self, config):
        super().__init__(verify=True, trust_env=False, retries=0)
        self._config = config

    def handle_request(self, request):
        expected = httpx.URL(self._config.base_url + '/images/generations')
        if request.method != 'POST' or request.url != expected or expected.scheme != 'https':
            raise RuntimeError('Unexpected image destination blocked.')
        address = _public_address(expected.host, expected.port or 443)
        # Recheck after DNS and immediately before handing the request to HTTPX.
        if _cc_config() != self._config:
            raise credentials.SwitchError(credentials.SWITCH_CHANGED)
        original = request.url
        request.extensions['sni_hostname'] = expected.host
        request.url = original.copy_with(host=address)
        try:
            return super().handle_request(request)
        finally:
            request.url = original


def _request(prompt, config):
    sent = False

    def guard_request(request):
        nonlocal sent
        expected = httpx.URL(config.base_url + '/images/generations')
        if sent or request.method != 'POST' or request.url != expected:
            raise RuntimeError('Unexpected image request blocked.')
        sent = True
        # Discard SDK environment headers, cookies and unrelated credentials.
        request.headers.clear()
        request.headers.update({
            'Host': expected.netloc.decode('ascii'),
            'Authorization': 'Bearer ' + config.key,
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'Content-Length': str(len(request.content)),
        })

    try:
        # No automatic retries, environment proxies or redirect forwarding.
        options = {}
        if _cc_mode():
            if _cc_config() != config:
                raise credentials.SwitchError(credentials.SWITCH_CHANGED)
            options['transport'] = _SwitchTransport(config)
        with httpx.Client(timeout=180.0, follow_redirects=False, trust_env=False,
                          event_hooks={'request': [guard_request]}, **options) as transport:
            client = OpenAI(api_key=config.key, base_url=config.base_url, timeout=180,
                            max_retries=0, http_client=transport)
            result = client.images.generate(model=config.model, prompt=prompt,
                                            size='1024x1024', n=1,
                                            response_format='b64_json')
    except credentials.SwitchError:
        raise RuntimeError(credentials.SWITCH_CHANGED) from None
    except Exception as exc:
        code = getattr(exc, 'status_code', None)
        if code in (404, 405, 501):
            raise RuntimeError('Image endpoint unavailable or unsupported. The provider must support '
                               'POST /images/generations with b64_json. Do not retry automatically.') from None
        code = str(code) if type(code) is int else 'unknown'
        raise RuntimeError('Image request failed or was blocked (HTTP ' + code + '). '
                           'Check provider support for images/generations and b64_json. '
                           'Do not retry automatically.') from None
    data = getattr(result, 'data', None)
    if not data or len(data) != 1:
        raise RuntimeError('Unsupported image response. Exactly one data[0].b64_json image is required. Do not retry automatically.')
    encoded = getattr(data[0], 'b64_json', None)
    if not isinstance(encoded, str) or not encoded:
        raise RuntimeError('Unsupported image response. The provider must return inline b64_json. URL-only responses are rejected. Do not retry automatically.')
    return encoded


def _decode(encoded):
    if len(encoded) > ((MAX_BYTES + 2) // 3) * 4:
        raise ValueError('Returned image is too large.')
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise ValueError('Invalid base64 image data.') from None
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError('Returned image is empty or too large.')
    try:
        with Image.open(io.BytesIO(raw)) as img:
            fmt = img.format
            width, height = img.size
            if fmt not in FORMATS or width * height > MAX_PIXELS:
                raise ValueError
            if getattr(img, 'n_frames', 1) != 1:
                raise ValueError
            img.load()
    except Exception:
        raise ValueError('Invalid, unsupported, animated or oversized image.') from None
    ext, mime = FORMATS[fmt]
    return raw, ext, mime, width, height


def _output_directory(output_dir):
    if output_dir is not None:
        if not output_dir.strip() or not Path(output_dir).is_absolute():
            raise ValueError('output_dir must be an absolute project asset directory.')
        directory = Path(output_dir)
    else:
        directory = Path(os.environ.get('DFL_IMAGE_OUTPUT_DIR') or (Path.cwd() / 'dfl-images'))
    directory = directory.expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    if not directory.is_dir():
        raise ValueError('The image destination is not a directory.')
    return directory


def _configured_api_route(config_path=None):
    """Trust only a recognized, non-OpenAI API endpoint in the local Codex config.

    This intentionally fails closed for official/default/unknown routes. It
    cannot see per-session overrides, so callers must also confirm the session.
    This legacy route gate does not select authentication credentials.
    """
    path = Path(config_path) if config_path else ROOT.parent / 'config.toml'
    try:
        with path.open('rb') as f:
            config = tomllib.load(f)
        provider = config.get('model_provider')
        providers = config.get('model_providers', {})
        if not credentials.custom_provider_id(provider):
            return False
        endpoint = providers.get(provider, {}).get('base_url')
        if not isinstance(endpoint, str):
            return False
        url = urlsplit(endpoint)
        host = (url.hostname or '').lower().rstrip('.')
        if url.scheme not in ('https', 'http') or not host or url.username or url.password:
            return False
        return not credentials.official_host(host)
    except (OSError, ValueError, TypeError, AttributeError):
        return False


@mcp.tool()
def get_image_connection_mode() -> str:
    """Offline readiness check. In CC Switch mode validate only the saved selected provider binding and paid flag. No API request or charge. Never returns credentials, account, endpoint or model. A saved route cannot prove the active session. Official or unknown sessions must use the native image tool if available."""
    if _cc_mode():
        try:
            config = _cc_config()
        except credentials.SwitchError as exc:
            return 'official_or_unknown; ccswitch_blocked; ' + str(exc)
        except Exception:
            return 'official_or_unknown; ccswitch_blocked; restart Codex'
        if not config.paid:
            return ('ccswitch_configured; paid_disabled; no request sent; '
                    'only the user may enable DFL_IMAGE_ALLOW_PAID in the GUI and restart Codex')
        return ('custom_api_configured; ccswitch_ready; paid_enabled; '
                'confirm the active session matches the saved provider before generating')
    try:
        credentials.image_source()
    except credentials.CredentialError:
        return 'official_or_unknown; invalid credential source; generation blocked'
    if _configured_api_route():
        return 'custom_api_configured; only generate if current session is confirmed API-connected and paid permission is enabled'
    return 'official_or_unknown; do not use Dafeilong for generation; use the native image tool if available'


@mcp.tool(structured_output=False)
def generate_image(prompt: str, output_dir: str | None = None,
                   include_image: bool = False, api_session_confirmed: bool = False) -> list[TextContent | ImageContent]:
    """Generate one potentially paid 1024x1024 bitmap for explicit image requests or genuinely needed game/web artwork. Reuse existing assets first. Skip ordinary programming, layouts and tasks forbidding generation or charges. Check get_image_connection_mode first. Set api_session_confirmed=true only when the actual custom API session is confirmed and matches the saved route. Never infer this from a key or saved profile alone. Official ChatGPT or unknown sessions use the native image tool if available. Requires user-managed paid consent. Pass an absolute project output_dir. Never retry automatically or change credentials, provider or consent."""
    if not prompt or not prompt.strip() or len(prompt) > 12000:
        raise ValueError('Prompt must contain 1–12000 characters.')
    if api_session_confirmed is not True or (not _cc_mode() and not _configured_api_route()):
        raise RuntimeError('Dafeilong image generation is blocked for official or unconfirmed API sessions. No request was sent. Use the native image tool if available.')
    try:
        config = _cc_config() if _cc_mode() else credentials.resolve_config(ROOT)
    except credentials.SwitchError as exc:
        raise RuntimeError(str(exc) + ' No image request was sent.') from None
    except credentials.CredentialAccessDenied:
        raise RuntimeError('Local credential file access denied. Check file ownership and '
                           'run install.py status as the Codex user. No request was sent.') from None
    except Exception:
        raise RuntimeError('Private credentials unavailable. Run the local key setup yourself.') from None
    if not config.key:
        raise RuntimeError('No image API key configured. Run the local set-key command.')
    if not config.paid:
        raise RuntimeError('Paid image generation is disabled. No request was sent.')
    try:
        directory = _output_directory(output_dir)
        # Check write access before initiating a potentially billable request.
        import tempfile
        with tempfile.TemporaryFile(dir=directory):
            pass
    except OSError:
        raise RuntimeError('The selected image directory is unavailable. No request was sent.') from None
    if _cc_mode():
        try:
            if _cc_config() != config:
                raise credentials.SwitchError(credentials.SWITCH_CHANGED)
        except credentials.SwitchError:
            raise RuntimeError(credentials.SWITCH_CHANGED + ' No image request was sent.') from None
    encoded = _request(prompt, config)
    raw, ext, mime, width, height = _decode(encoded)
    destination = directory / ('dfl-' + uuid.uuid4().hex[:12] + ext)
    try:
        with destination.open('xb') as stream:
            try:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            except Exception:
                stream.close()
                destination.unlink(missing_ok=True)
                raise
    except OSError:
        raise RuntimeError('The API returned an image but saving failed. A charge may have occurred. Do not retry automatically.') from None
    model_label = 'the configured image model' if _cc_mode() else config.public_model
    response = [TextContent(type='text', text=(
        f'Generated and saved one image with {model_label}: {destination} '
        f'({width}×{height}, {len(raw)} bytes).'))]
    if include_image:
        response.append(ImageContent(type='image', data=encoded, mimeType=mime))
    return response


if __name__ == '__main__':
    mcp.run(transport='stdio')
