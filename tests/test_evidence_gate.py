"""Semantic evidence gate: deterministic checks constrain the semantic decision (pattern 3)."""

import json

import pytest

from commodity_intelligence.config import DATA_DIR
from commodity_intelligence.decision.client import DecisionResult, SimulatedDecisionClient
from commodity_intelligence.decision.simulators import simulate_any
from commodity_intelligence.workflow.evidence_gate import assess

CASES = [json.loads(line) for line in (DATA_DIR / "evaluation" / "evidence_gate_cases.jsonl")
         .read_text(encoding="utf-8").splitlines() if line.strip()]


class PinnedClient:
    """Returns captured semantic answers so that the combination policy is tested exactly."""

    kind = "decision"

    def __init__(self, answers):
        self.answers = answers

    async def decide(self, state, questions):
        names = {q.name for q in questions}
        assert names == set(self.answers), "gate questions changed; update the captured cases"
        return DecisionResult(answers=self.answers, model="pinned", simulated=True, latency_ms=0.0)


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
async def test_gate_transition(case):
    decision = await assess(PinnedClient(case["answers"]), case["state"], case["research_remaining"])
    assert (decision.transition, decision.rule) == (case["expected_transition"], case["expected_rule"]), case["note"]


async def test_model_cannot_override_missing_evidence():
    case = next(c for c in CASES if c["id"] == "gate-02")
    assert case["answers"]["next_action"]["choice"] == "complete"
    decision = await assess(PinnedClient(case["answers"]), case["state"], True)
    assert decision.transition != "complete" and decision.overridden
    assert decision.checks["calculation_performed"] is False


async def test_gate_unavailable_requires_human_review():
    case = CASES[0]
    decision = await assess(SimulatedDecisionClient(simulate_any, fail=True), case["state"], True)
    assert decision.transition == "request_human_review" and decision.rule.startswith("F1")
