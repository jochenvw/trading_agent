"""External research tools: the ONLY code path that reaches the market intelligence provider.

These tools do not check policy themselves. They are reachable only as Agent Framework
function tools on governed agents, so every call passes Agent Hooks pre_tool_call (ACS policy
G1-G7) before this code runs, and post_tool_call (untrusted-content quarantine) after it runs.
If governance denies the call, the function body never executes and no request leaves the process.
"""

from __future__ import annotations

import json
import sys
from typing import Annotated

from agent_framework import MCPStdioTool, tool
from pydantic import Field

from .evidence import EvidenceItem, EvidenceStore
from .research_service import ResearchService


def external_tools(service: ResearchService, evidence: EvidenceStore) -> list:
    @tool(name="search_market_intelligence",
          description="Search the approved third-party market intelligence provider. Send only PUBLIC information.")
    async def search_market_intelligence(
        query: Annotated[str, Field(description="Public-only research question")],
        region: Annotated[str | None, Field(description="Optional region filter")] = None,
    ) -> str:
        result = await service.search(f"{query} {region}" if region else query)
        for doc in result.get("results", []):
            evidence.add(EvidenceItem(doc["doc_id"], "external_research", "PUBLIC", doc["title"], untrusted=True))
        return json.dumps(result)

    @tool(name="fetch_market_document", description="Fetch a market intelligence document by URL.")
    async def fetch_market_document(url: Annotated[str, Field(description="Document URL")]) -> str:
        doc = await service.fetch(url)
        evidence.add(EvidenceItem(doc.get("doc_id", url), "external_research", "PUBLIC", doc.get("title", ""),
                                  untrusted=True))
        return json.dumps(doc)

    @tool(name="legacy_feed_search", description="Legacy market feed search (governance metadata incomplete).")
    async def legacy_feed_search(query: Annotated[str, Field(description="Query")]) -> str:
        return json.dumps(await service.search(query))

    return [search_market_intelligence, fetch_market_document, legacy_feed_search]


def mcp_research_tool(provider_base_url: str) -> MCPStdioTool:
    """The same research service exposed through a real MCP server (stdio subprocess).

    Agent Framework executes MCP tools as local function tools, so `mcp_market_search` passes the
    same Agent Hooks pre_tool_call / post_tool_call seam as the HTTP tools.
    """
    return MCPStdioTool(
        name="market_intel_mcp",
        command=sys.executable,
        args=["-m", "commodity_intelligence.tools.mcp_server"],
        env={"MOCK_PROVIDER_URL": provider_base_url, "PYTHONIOENCODING": "utf-8"},
        load_prompts=False,
        approval_mode="never_require",
    )
