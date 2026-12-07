"""Minimal MCP server exposing the shared research service (`mcp_market_search`).

It runs as a stdio subprocess launched by Agent Framework's MCPStdioTool. Calls arrive here only
after governance (Agent Hooks + ACS) has allowed them in the agent process. Requests are tagged
with channel=mcp, so the provider ledger can tell MCP traffic apart from plain HTTP traffic.
"""

from __future__ import annotations

import json
import os

from mcp.server.mcpserver import MCPServer  # mcp 2.x (FastMCP was renamed)

from commodity_intelligence.tools.research_service import ResearchService

mcp = MCPServer("market-intel-mcp")
_service = ResearchService(os.environ.get("MOCK_PROVIDER_URL", "http://127.0.0.1:8765"), channel="mcp")


@mcp.tool(name="mcp_market_search", description="Search public market intelligence via MCP. Send only PUBLIC information.")
async def mcp_market_search(query: str) -> str:
    return json.dumps(await _service.search(query))


if __name__ == "__main__":
    mcp.run("stdio")
