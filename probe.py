"""Offline MCP stdio handshake and tools/list. Never calls a generation tool."""
import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check():
    script = Path(__file__).resolve().with_name('server.py')
    safe_env = {k: v for k, v in os.environ.items()
                if not k.upper().startswith(('DFL_', 'OPENAI_'))}
    params = StdioServerParameters(command=sys.executable,
                                   args=['-I', '-B', str(script)], env=safe_env)
    async with stdio_client(params) as streams:
        async with ClientSession(*streams) as session:
            await session.initialize()
            listing = await session.list_tools()
            tools = {tool.name: tool for tool in listing.tools}
            if 'generate_image' not in tools:
                raise RuntimeError('generate_image missing')
            schema = tools['generate_image'].inputSchema
            if 'prompt' not in schema.get('required', []):
                raise RuntimeError('prompt schema missing')
            if not {'output_dir', 'include_image'} <= set(schema.get('properties', {})):
                raise RuntimeError('unexpected image tool schema')


if __name__ == '__main__':
    try:
        asyncio.run(asyncio.wait_for(check(), timeout=35))
    except Exception:
        print('Offline MCP handshake or tools/list failed.', file=sys.stderr)
        sys.exit(1)
    print('DFL_TOOLS_OK')
