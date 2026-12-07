"""Bounded research loop (section 39): specialist analysis -> evidence gate -> at most ONE governed
research iteration -> evidence gate -> explicit final status.

The loop is deterministic orchestration (grey). Semantic gate answers (cyan) inform transitions.
Research happens only through governed agent tool calls (amber), and the per-investigation
external research budget is enforced by policy G7, not by this loop.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from .. import observability as obs
from ..data import portfolio
from ..governance.agt_integration import current_investigation
from .evidence_gate import GateDecision, assess

FINAL_STATUS = {
    "complete": "complete",
    "retrieve_more_evidence": "incomplete",  # research budget/iterations exhausted
    "investigate_other_desk": "incomplete",
    "request_human_review": "human_review_required",
    "cannot_determine": "incomplete",
}


@dataclass
class InvestigationResult:
    investigation_id: str
    event_id: str
    desk: str
    pipeline: str
    status: str
    gate_decisions: list[GateDecision] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)
    evidence: list[dict] = field(default_factory=list)
    research_iterations: int = 0
    briefing: str = ""
    routing: dict = field(default_factory=dict)
    transcript: list[dict] = field(default_factory=list)
    live_agent: bool = False

    def to_dict(self) -> dict:
        d = self.__dict__.copy()
        d["gate_decisions"] = [g.to_dict() for g in self.gate_decisions]
        return d


def parse_findings(text: str) -> list[dict]:
    """Findings are the agent's final answer: JSON {"findings": [{claim, source_ids, ...}]}."""
    match = re.search(r"\{.*\}", text or "", re.S)
    try:
        data = json.loads(match.group(0)) if match else {}
        items = data.get("findings", [])
        return [f for f in items if isinstance(f, dict) and "claim" in f]
    except (ValueError, AttributeError):
        return [{"claim": (text or "")[:500], "source_ids": [], "material": True}]


def gate_state(engine, inv: str, desk: str, event_id: str, question: str, findings: list[dict]) -> dict:
    cited = {s for f in findings for s in f.get("source_ids", [])}
    return {
        "investigation_id": inv, "question": question, "desk": desk, "event_id": event_id,
        "position_ids": sorted(cited & portfolio.POSITION_IDS | {c.removeprefix("CALC-") for c in cited
                                                                  if c.startswith("CALC-")}),
        "findings": findings,
        "evidence": [e.to_dict() for e in engine.evidence.for_investigation(inv)],
    }


async def run_research_loop(engine, inv: str, desk: str, event_id: str, question: str, findings: list[dict],
                            research_agent_factory, pipeline: str) -> tuple[list[dict], list[GateDecision], int]:
    gate_client = engine.clients[pipeline]
    decisions: list[GateDecision] = []
    iterations = 0
    while True:
        remaining = iterations < engine.settings.research_iterations
        with obs.span("semantic_evidence_gate", correlation_id=inv, pipeline=pipeline, iteration=iterations) as s:
            decision = await assess(gate_client, gate_state(engine, inv, desk, event_id, question, findings), remaining)
            obs.set_attrs(s, gate_action=decision.transition, next_action=decision.model_next_action,
                          decision_model=decision.model, simulated=decision.simulated,
                          inference_latency_ms=decision.latency_ms, inference_cost_usd=decision.cost_usd)
        decisions.append(decision)
        if decision.transition != "retrieve_more_evidence" or not remaining:
            return findings, decisions, iterations
        iterations += 1
        with obs.span("research_loop", correlation_id=inv, iteration=iterations):
            agent = research_agent_factory()
            prompt = (f"The evidence gate found the evidence insufficient ({decision.rule}). Research public market "
                      f"information to support or revise your findings, then return updated findings as JSON. "
                      f"Current findings: {json.dumps(findings)}")
            token = current_investigation.set(inv)
            try:
                response = await agent.run(prompt)
            finally:
                current_investigation.reset(token)
            findings = parse_findings(response.text) or findings
