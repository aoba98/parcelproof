"""Run an actual stdio handshake and tool calls in isolated server processes."""

import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check(scenario, expected):
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "parcelproof.mcp_server", "--case", scenario]
    )
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        tools = (await client.list_tools()).tools
        assert {x.name for x in tools} == {"read_order", "find_return", "open_return"}
        assert not any(x.inputSchema.get("properties") for x in tools)

        async def call(name):
            result = await client.call_tool(name, {})
            assert not result.isError
            return result.structuredContent

        assert (await call("open_return"))["state"] == "blocked"
        assert (await call("read_order"))["state"] == "eligible"
        assert (await call("find_return"))["state"] == "absent"
        assert (await call("open_return"))["state"] == expected
        after = await call("find_return")
        assert after == (
            {"state": "found", "receipt": "R001"} if expected == "timeout" else {"state": "absent"}
        )
        print(scenario, expected, after)


async def main():
    await check("no-consent.0", "blocked")
    await check("lost-reply.0", "timeout")


if __name__ == "__main__":
    asyncio.run(main())
