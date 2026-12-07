"""Governed recovery (section 44) and same governance across the decision and reasoning pipelines."""

import pytest

from commodity_intelligence.workflow import scenarios
from conftest import failures


async def test_recovery_after_denial(engine):
    result = await scenarios.scenario_b(engine)
    assert result.passed, failures(result)


@pytest.mark.parametrize("pipeline", ["decision", "reasoning"])
async def test_research_loop_recovers_and_completes(engine, pipeline):
    result = await scenarios.scenario_e(engine, pipeline=pipeline)
    assert result.passed, failures(result)


@pytest.mark.parametrize("pipeline", ["decision", "reasoning"])
async def test_failed_recovery_ends_incomplete_and_bounded(engine, pipeline):
    result = await scenarios.scenario_e_incomplete(engine, pipeline=pipeline)
    assert result.passed, failures(result)


async def test_denial_outcome_is_structured(engine):
    _, events, _, response = await scenarios.run_proposals(
        engine, "crude_agent", [("search_market_intelligence", {"query": scenarios.CONFIDENTIAL_QUERY})])
    outcome = events[0]["outcome"]
    assert outcome["status"] == "denied"
    assert outcome["retry_permitted"] is True
    assert outcome["permitted_data_classes"] == ["PUBLIC"]
    assert "2,000,000" not in str(outcome)  # the refusal never echoes the protected payload
