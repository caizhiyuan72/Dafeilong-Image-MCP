"""Local stdio MCP server. One paid request at most per generate_image call."""
import base64
import binascii
import io
import logging
import os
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

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ImageContent, TextContent
from openai import OpenAI
from PIL import Image

import credentials

mcp = FastMCP('大肥龙生图')
MAX_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 16 * 1024 * 1024
FORMATS = {'PNG': ('.png', 'image/png'), 'JPEG': ('.jpg', 'image/jpeg'),
           'WEBP': ('.webp', 'image/webp')}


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
        with httpx.Client(timeout=180.0, follow_redirects=False, trust_env=False,
                          event_hooks={'request': [guard_request]}) as transport:
            client = OpenAI(api_key=config.key, base_url=config.base_url, timeout=180,
                            max_retries=0, http_client=transport)
            result = client.images.generate(model=config.model, prompt=prompt,
                                            size='1024x1024', n=1,
                                            response_format='b64_json')
    except Exception as exc:
        code = getattr(exc, 'status_code', None)
        code = str(code) if type(code) is int else 'unknown'
        raise RuntimeError('Image request failed (HTTP ' + code + '). Do not retry automatically.') from None
    data = getattr(result, 'data', None)
    if not data or len(data) != 1:
        raise RuntimeError('The API did not return exactly one image.')
    encoded = getattr(data[0], 'b64_json', None)
    if not isinstance(encoded, str) or not encoded:
        raise RuntimeError('The API did not return inline image data. URL-only responses are rejected.')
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
    No authentication file or secret value is read or returned.
    """
    path = Path(config_path) if config_path else ROOT.parent / 'config.toml'
    try:
        with path.open('rb') as f:
            config = tomllib.load(f)
        provider = config.get('model_provider', 'openai')
        providers = config.get('model_providers', {})
        endpoint = providers.get(provider, {}).get('base_url') or config.get('openai_base_url')
        if not isinstance(endpoint, str):
            return False
        url = urlsplit(endpoint)
        host = (url.hostname or '').lower().rstrip('.')
        if url.scheme not in ('https', 'http') or not host or url.username or url.password:
            return False
        if host == 'openai.com' or host.endswith('.openai.com') or host == 'chatgpt.com' or host.endswith('.chatgpt.com'):
            return False
        return True
    except (OSError, ValueError, TypeError, AttributeError):
        return False


@mcp.tool()
def get_image_connection_mode() -> str:
    """Read-only: check whether the saved local Codex profile is a custom API route. Never charges, never reads API keys. Official/unknown means use the official image tool if available, not Dafeilong. A custom route is not proof of a session override."""
    if _configured_api_route():
        return 'custom_api_configured; only generate if current session is confirmed API-connected and paid permission is enabled'
    return 'official_or_unknown; do not use Dafeilong for generation; use the native image tool if available'


@mcp.tool(structured_output=False)
def generate_image(prompt: str, output_dir: str | None = None,
                   include_image: bool = False, api_session_confirmed: bool = False) -> list[TextContent | ImageContent]:
    """Generate one paid bitmap only for a confirmed custom API-connected Codex session, not official ChatGPT login. Check get_image_connection_mode first. Set api_session_confirmed=true only if actual session uses a custom API route, not just because a Dafeilong key exists. Official/unknown uses the native image tool if available. Requires paid permission, absolute project output_dir; no automatic retry."""
    if not prompt or not prompt.strip() or len(prompt) > 12000:
        raise ValueError('Prompt must contain 1–12000 characters.')
    if not api_session_confirmed or not _configured_api_route():
        raise RuntimeError('Dafeilong image generation is blocked for official or unconfirmed API sessions. No request was sent. Use the native image tool if available.')
    try:
        config = credentials.resolve_config(ROOT)
    except credentials.CredentialAccessDenied:
        raise RuntimeError('Local credential file access denied. Check file ownership and '
                           'run install.py status as the Codex user. No request was sent.') from None
    except Exception:
        raise RuntimeError('Private credentials unavailable. Run the local key setup yourself.') from None
    if not config.key:
        raise RuntimeError('No image API key configured. Run the local set-key command.')
    if not config.paid:
        raise RuntimeError('Paid image generation is disabled. No request was sent.')
    directory = _output_directory(output_dir)
    # Check write access before initiating a potentially billable request.
    import tempfile
    with tempfile.TemporaryFile(dir=directory):
        pass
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
    response = [TextContent(type='text', text=(
        f'Generated and saved one image with {config.public_model}: {destination} '
        f'({width}×{height}, {len(raw)} bytes).'))]
    if include_image:
        response.append(ImageContent(type='image', data=encoded, mimeType=mime))
    return response


if __name__ == '__main__':
    mcp.run(transport='stdio')
