"""One SIMULATED decision client for every question set (routing, evidence gate, sensitivity).

Used only when no live Foundry deployment is configured. It is a deterministic heuristic, not a
model, and every result is labelled `SIMULATED-<kind>`.
"""

from __future__ import annotations

from typing import Any

from .client import Question
from .evidence_questions import simulate_evidence
from .routing import simulate_routing
from .sensitivity_questions import simulate_sensitivity


def simulate_any(state: Any, questions: list[Question]) -> dict[str, Any]:
    names = {q.name for q in questions}
    if "next_action" in names:
        return simulate_evidence(state, questions)
    if "primary_desk" in names:
        return simulate_routing(state, questions)
    return simulate_sensitivity(state, questions)
