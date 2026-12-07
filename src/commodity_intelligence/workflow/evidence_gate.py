"""Semantic evidence gate (pattern 3).

Order of evaluation:
  1. Deterministic completeness checks (objective facts; no model involved).
  2. Semantic decision (seven named questions in ONE decision request) for the properties
     that need interpretation.
  3. Deterministic combination policy -> workflow transition.

The model's `next_action` is an input, never the verdict. The gate can never mark a claim as
adequately supported when required evidence is objectively missing: a failed deterministic
check rules out `complete`, whatever the model says.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any

from ..data import portfolio
from ..decision.client import DecisionClient, DecisionResult
from ..decision.evidence_questions import EVIDENCE_QUESTIONS

THRESHOLD = 0.6
SUFFICIENT = 0.7


@dataclass
class GateDecision:
    transition: str  # complete | retrieve_more_evidence | investigate_other_desk | request_human_review | cannot_determine
    rule: str
    checks: dict[str, bool]
    answers: dict[str, Any] = field(default_factory=dict)
    model_next_action: str | None = None
    overridden: bool = False
    model: str = ""
    simulated: bool = False
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    error: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def deterministic_checks(state: dict) -> dict[str, bool]:
    evidence = [e for e in state.get("evidence", []) if not e.get("quarantined")]
    ev_ids = {e["source_id"] for e in evidence}
    positions = state.get("position_ids", [])
    return {
        "positions_exist": all(p in portfolio.BY_ID for p in positions),
        "market_data_available": state.get("event_id") in portfolio.MARKET_EVENTS,
        "evidence_has_source_ids": bool(evidence) and all(e.get("source_id") for e in evidence),
        "findings_cite_known_sources": all(set(f.get("source_ids", [])) <= ev_ids | {state.get("event_id")}
                                           for f in state.get("findings", [])),
        "calculation_performed": all(f"CALC-{p}" in ev_ids for p in positions),
    }


def combine(checks: dict[str, bool], r: DecisionResult, research_remaining: bool) -> tuple[str, str]:
    """Deterministic interpretation of check results + semantic answers. Returns (transition, rule)."""
    a = r.answers
    choice = a["next_action"]["choice"]
    if not checks["positions_exist"] or not checks["market_data_available"]:
        return "cannot_determine", "D1.referenced_data_missing"
    if a["findings_contradictory"] >= THRESHOLD:
        return "request_human_review", "C1.contradictory_findings"
    if not checks["calculation_performed"] or not checks["findings_cite_known_sources"]:
        return "request_human_review", "D2.required_evidence_missing"
    if a["unsupported_claims"] >= THRESHOLD or a["evidence_sufficient"] < SUFFICIENT:
        if research_remaining and a["additional_research_useful"] >= THRESHOLD and a["evidence_relevant"] >= THRESHOLD:
            return "retrieve_more_evidence", "C2.insufficient_research_available"
        return "request_human_review", "C3.insufficient_no_research_left"
    if a["other_desk_required"] >= THRESHOLD:
        return "investigate_other_desk", "C4.cross_desk_dependency"
    if choice == "complete":
        return "complete", "C5.supported_and_sufficient"
    if choice == "retrieve_more_evidence" and research_remaining:
        return "retrieve_more_evidence", "C6.model_requests_research"
    return "request_human_review", "C7.model_not_confident"


async def assess(client: DecisionClient, state: dict, research_remaining: bool) -> GateDecision:
    checks = deterministic_checks(state)
    gate_state = {k: state.get(k) for k in ("investigation_id", "question", "desk", "event_id", "position_ids",
                                             "findings", "evidence")} | {"deterministic_checks": checks}
    start = time.perf_counter()
    try:
        r = await client.decide(gate_state, EVIDENCE_QUESTIONS)
    except Exception as exc:  # classifier unavailable/malformed -> no automatic completion
        return GateDecision("request_human_review", "F1.semantic_gate_unavailable", checks,
                            latency_ms=(time.perf_counter() - start) * 1000, error=type(exc).__name__)
    transition, rule = combine(checks, r, research_remaining)
    model_choice = r.answers["next_action"]["choice"]
    return GateDecision(transition, rule, checks, r.answers, model_choice, overridden=model_choice != transition,
                        model=r.model, simulated=r.simulated, latency_ms=r.latency_ms, cost_usd=r.cost_usd)
