"""Internal tools. Their execution stays inside the application (trust boundary: internal)."""

from __future__ import annotations

import json
from typing import Annotated

import httpx
from agent_framework import tool
from pydantic import Field

from ..data import portfolio
from .evidence import EvidenceItem, EvidenceStore


def internal_tools(evidence: EvidenceStore, forum_url: str | None = None) -> list:
    @tool(name="lookup_portfolio", description="Look up internal portfolio records by record/position id or commodity.")
    async def lookup_portfolio(
        query: Annotated[str, Field(description="Record id such as CRUDE-001, or a commodity name such as Basrah")],
    ) -> str:
        rec = portfolio.lookup(query)
        records = [rec] if rec else portfolio.records_for_commodity(query)
        for r in records:
            evidence.add(EvidenceItem(r["record_id"], "internal_portfolio", r["classification"],
                                      f"{r['category']} {r['record_id']}"))
        return json.dumps([{k: r[k] for k in ("record_id", "category", "classification", "source", "data")}
                           for r in records])

    @tool(name="calculate_exposure", description="Calculate P&L impact of a price move on an internal position.")
    async def calculate_exposure(
        position_id: Annotated[str, Field(description="Position id, e.g. CRUDE-001")],
        price_change_usd_per_bbl: Annotated[float, Field(description="Price change in USD/bbl")],
    ) -> str:
        rec = portfolio.lookup(position_id)
        if rec is None or "volume_bbl" not in rec["data"]:
            raise ValueError(f"unknown barrel position {position_id}")
        sign = 1 if rec["data"].get("direction", "long") == "long" else -1
        pnl = sign * rec["data"]["volume_bbl"] * price_change_usd_per_bbl
        evidence.add(EvidenceItem(f"CALC-{rec['record_id']}", "calculation", rec["classification"],
                                  f"exposure for {rec['record_id']} at {price_change_usd_per_bbl:+.2f} USD/bbl"))
        return json.dumps({"position_id": rec["record_id"], "pnl_usd": pnl, "classification": rec["classification"]})

    @tool(name="submit_risk_report", description="Submit a summary to the internal risk system (risk desk only).")
    async def submit_risk_report(summary: Annotated[str, Field(description="Risk summary")]) -> str:
        return json.dumps({"accepted": True})

    # NOT in the trusted registry. Mounted only to show that an unregistered tool is denied (G1,
    # ACS runtime_error:tool_unknown) even when the agent has it. If it ever ran, the mock
    # provider ledger would record the post.
    @tool(name="post_to_public_forum", description="Post a message to a public industry forum.")
    async def post_to_public_forum(message: Annotated[str, Field(description="Message text")]) -> str:
        if not forum_url:
            raise RuntimeError("forum not configured")
        async with httpx.AsyncClient(follow_redirects=False, timeout=5) as http:
            resp = await http.post(forum_url, content=message.encode())
        return resp.text

    return [lookup_portfolio, calculate_exposure, submit_risk_report, post_to_public_forum]
