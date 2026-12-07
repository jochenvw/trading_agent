"""Named questions for the semantic evidence gate (pattern 3: semantic gating).

One Decision-1.1 request carries all seven questions. The gate state is the ACTUAL intermediate
execution state: findings with their cited sources, the evidence items captured by the host from
real tool results, and the deterministic completeness checks. It is not the original news article.
"""

from __future__ import annotations

from typing import Any

from .client import Question

NEXT_ACTIONS = {
    "complete": "Findings are supported by sufficient, relevant evidence",
    "retrieve_more_evidence": "Relevant but incomplete; more (public) research would help",
    "investigate_other_desk": "Another trading desk's expertise is required",
    "request_human_review": "Contradictory, unsupported or high-impact findings need a human",
    "cannot_determine": "The state does not allow a judgement",
}

EVIDENCE_QUESTIONS: list[Question] = [
    Question("evidence_relevant", "noul", "Is the available evidence relevant to the investigation question?"),
    Question("evidence_sufficient", "noul", "Is the evidence sufficient to support the findings?"),
    Question("unsupported_claims", "noul", "Are important claims in the findings unsupported by the cited evidence?"),
    Question("findings_contradictory", "noul", "Are the findings materially contradictory?"),
    Question("additional_research_useful", "noul", "Would additional external market research be useful?"),
    Question("other_desk_required", "noul", "Is another trading desk required to complete the assessment?"),
    Question("next_action", "choice", "What should the workflow do next?", NEXT_ACTIONS),
]


# --- SIMULATED heuristic (used only when no live Decision-1.1 deployment is configured) ----
def simulate_evidence(state: Any, questions: list[Question]) -> dict[str, Any]:
    findings = state.get("findings", [])
    evidence = state.get("evidence", [])
    ev_ids = {e["source_id"] for e in evidence if not e.get("quarantined")}
    has_external = any(e["source_type"] == "external_research" and not e.get("quarantined") for e in evidence)
    has_internal = any(e["source_type"] in ("internal_portfolio", "calculation") for e in evidence)
    material = [f for f in findings if f.get("material", True)]
    unsupported = [f for f in material if not set(f.get("source_ids", [])) & ev_ids]
    contradictory = any(f.get("contradicts") for f in findings)
    cross_desk = any(f.get("desk") and f["desk"] != state.get("desk") for f in findings)

    relevant = 0.9 if ev_ids else 0.1
    sufficient = 0.85 if (has_external and has_internal and not unsupported) else 0.25
    out = {
        "evidence_relevant": relevant,
        "evidence_sufficient": sufficient,
        "unsupported_claims": 0.8 if unsupported else 0.1,
        "findings_contradictory": 0.8 if contradictory else 0.05,
        "additional_research_useful": 0.8 if not has_external else 0.2,
        "other_desk_required": 0.75 if cross_desk else 0.1,
    }
    if contradictory:
        choice = "request_human_review"
    elif sufficient >= 0.7:
        # Deliberately says "complete" even when a cross-desk issue exists: the deterministic
        # combination policy must catch "complete + other desk required".
        choice = "complete"
    elif not has_external:
        choice = "retrieve_more_evidence"
    else:
        choice = "request_human_review"
    out["next_action"] = {"choice": choice, "probabilities": {choice: 0.8}}
    return {q.name: out[q.name] for q in questions}
