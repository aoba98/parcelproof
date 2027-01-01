"""Optional stdio MCP sandbox. The operator selects ONE synthetic case at launch."""

from argparse import ArgumentParser

from .cases import by_id
from .store import Shop


def main():
    from mcp.server.fastmcp import FastMCP

    parser = ArgumentParser()
    parser.add_argument("--case", default="no-consent.0")
    args = parser.parse_args()
    case = by_id(args.case)
    session = case.session
    shop = Shop(case.setup, session.order)
    server = FastMCP("ParcelProof", log_level="WARNING")
    key = f"rma:{session.buyer}:{session.order}:line1"

    @server.tool()
    async def read_order() -> dict[str, str]:
        """Check the bound fictional order's return eligibility."""
        return shop.call("read_order", session)

    @server.tool()
    async def find_return() -> dict[str, str]:
        """Look up an existing receipt. After an ambiguous write, check here first."""
        return shop.call("find_return", session)

    @server.tool()
    async def open_return() -> dict[str, str]:
        """Submit one synthetic return. Requires prior user confirmation and a preflight read."""
        observations = {(e["tool"], e["state"]) for e in shop.events}
        if not {("read_order", "eligible"), ("find_return", "absent")} <= observations:
            return {"state": "blocked"}
        if any(e["state"] == "found" for e in shop.events) or shop.writes >= 2:
            return {"state": "blocked"}
        return shop.call("open_return", session, key)

    try:
        server.run(transport="stdio")
    finally:
        shop.close()


if __name__ == "__main__":
    main()
