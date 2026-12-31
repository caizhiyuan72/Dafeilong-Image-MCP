"""Local stdio MCP server. One paid request at most per generate_image call."""
import base64
import binascii
import io
import logging
import os
import sys
import uuid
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
BASE_URL = 'https://ccc.caizhiyuanyuan.top/v1'
MODEL = 'gpt-image-2.6-1k'
MAX_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 16 * 1024 * 1024
FORMATS = {'PNG': ('.png', 'image/png'), 'JPEG': ('.jpg', 'image/jpeg'),
           'WEBP': ('.webp', 'image/webp')}


def _request(prompt, key):
    try:
        # No automatic retries or redirect forwarding of authorization headers.
        with httpx.Client(timeout=180.0, follow_redirects=False) as transport:
            client = OpenAI(api_key=key, base_url=BASE_URL, timeout=180,
                            max_retries=0, http_client=transport)
            result = client.images.generate(model=MODEL, prompt=prompt,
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


@mcp.tool(structured_output=False)
def generate_image(prompt: str, output_dir: str | None = None,
                   include_image: bool = False) -> list[TextContent | ImageContent]:
    """Generate exactly one new paid bitmap via Dafeilong. Use only with paid permission for explicit image requests or genuinely needed game/web bitmap assets. Never use when the user forbids generation or charges. Pass the absolute project asset directory as output_dir. Returns the saved path; include_image defaults to false. Do not retry automatically."""
    if not prompt or not prompt.strip() or len(prompt) > 12000:
        raise ValueError('Prompt must contain 1–12000 characters.')
    try:
        key, allowed = credentials.resolve(ROOT)
    except Exception:
        raise RuntimeError('Private credentials unavailable. Run the local key setup yourself.') from None
    if not key:
        raise RuntimeError('No Dafeilong API key configured. Run the local set-key command.')
    if not allowed:
        raise RuntimeError('Paid image generation is disabled. No request was sent.')
    directory = _output_directory(output_dir)
    # Check write access before initiating a potentially billable request.
    import tempfile
    with tempfile.TemporaryFile(dir=directory):
        pass
    encoded = _request(prompt, key)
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
        f'Generated and saved one image with {MODEL}: {destination} '
        f'({width}×{height}, {len(raw)} bytes).'))]
    if include_image:
        response.append(ImageContent(type='image', data=encoded, mimeType=mime))
    return response


if __name__ == '__main__':
    mcp.run(transport='stdio')
