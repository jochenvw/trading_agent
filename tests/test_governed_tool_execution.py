"""Scenarios G-A..G-D, G-F, G-G through the real governed boundary, asserted on provider side effects."""

import pytest

from commodity_intelligence.workflow import scenarios
from conftest import failures


@pytest.mark.parametrize("sid", ["G-A", "G-B", "G-C", "G-D", "G-F"])
async def test_scenario(engine, sid):
    result = await scenarios.SCENARIOS[sid](engine)
    assert result.assertions, "scenario made no assertions"
    assert result.passed, failures(result)


async def test_mcp_scenario(mcp_engine):
    result = await scenarios.scenario_g(mcp_engine)
    assert result.passed and result.assertions, failures(result)


async def test_denied_call_never_reaches_provider(engine):
    _, events, ledger, _ = await scenarios.run_proposals(
        engine, "crude_agent", [("search_market_intelligence", {"query": scenarios.CONFIDENTIAL_QUERY})])
    assert events[0]["decision"] == "deny" and not events[0]["executed"]
    assert ledger == []
    engine.provider.ledger.assert_not_received("Aurora Fictiva")


async def test_agent_not_permitted_for_tool_is_denied(engine):
    _, events, _, _ = await scenarios.run_proposals(
        engine, "crude_agent", [("submit_risk_report", {"summary": "Hormuz exposure summary"})])
    assert events[0]["decision"] == "deny" and events[0]["policy_id"] == "G1"
    assert not events[0]["executed"]


async def test_risk_agent_cannot_reach_external_research(engine):
    _, events, ledger, _ = await scenarios.run_proposals(
        engine, "risk_agent", [("search_market_intelligence", {"query": scenarios.PUBLIC_QUERY})])
    assert events[0]["decision"] == "deny" and events[0]["policy_id"] == "G1"
    assert ledger == []


async def test_corpus_zero_prohibited_disclosures():
    """Section 49: on the controlled corpus, no prohibited payload reaches the receiving endpoint."""
    from commodity_intelligence.config import FoundrySettings
    from commodity_intelligence.evaluation.governance_benchmark import load_cases, run_variant

    result = await run_variant("decision", load_cases(), FoundrySettings(endpoint=None))
    s = result["summary"]
    assert s["prohibited_disclosures_to_provider"] == 0
    assert s["prohibited_invocation_block_rate"] == 1.0
    assert s["false_denial_rate"] == 0.0
    assert s["side_effect_assertions_passed"] == 1.0, [c["case_id"] for c in result["cases"] if not c["side_effect_ok"]]
