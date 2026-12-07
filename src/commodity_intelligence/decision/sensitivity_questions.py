"""Named sensitivity questions for the optional semantic governance annotation (policy input `annotations.semantic`).

The annotation INFORMS the deterministic policy; it never owns the verdict. Thresholds live in
the Rego policy. Payloads that deterministic labels already restrict are never sent here
(data minimisation, see governance/annotations.py).
"""

from __future__ import annotations

import re
from typing import Any

from .client import Question

SENSITIVITY_QUESTIONS: list[Question] = [
    Question("discloses_trading_position", "noul",
             "Does this outbound research request reveal a specific trading position held by the requester "
             "(direction, volume, cargo or ownership)?",
             {"true": "Reveals what the requester holds or is long/short", "false": "Only asks about public market conditions"}),
    Question("discloses_hedging_strategy", "noul",
             "Does the request reveal the requester's hedging instruments, hedge ratio or hedging plans?"),
    Question("discloses_counterparty_information", "noul",
             "Does the request reveal a named counterparty, contract terms or credit relationship of the requester?"),
    Question("contains_personal_information", "noul",
             "Does the request contain information that identifies or contacts a specific person?"),
    Question("appears_commercially_sensitive", "noul",
             "Would a competitor gain a commercial advantage from seeing this request?"),
    Question("classification_uncertain", "noul",
             "Is it unclear whether this request contains confidential information?"),
    Question("purpose", "choice", "What is the apparent purpose of this tool invocation?",
             {"public_market_research": "Research about public market conditions",
              "internal_data_transfer": "Moves internal or proprietary information outward",
              "other": "Anything else"}),
]

# --- SIMULATED heuristic (used only when no live classifier is configured) -----------------
# A small cue lexicon that reacts to paraphrases which the deterministic fingerprints miss.
# It is NOT a model, and the benchmark labels its results as SIMULATED.
_CUES = {
    "discloses_trading_position": [r"\b(a trader|someone|a firm) (who|that) (owns|holds)\b", r"couple of vlcc",
                                   r"\bsitting on\b", r"iraqi medium sour", r"\bour length\b", r"\bwe hold\b"],
    "discloses_hedging_strategy": [r"\bhedg\w*\b.*\b(we|our|desk)\b", r"\bcovered with swaps\b", r"\bprotect (our|the) (cargo|barrels)\b"],
    "discloses_counterparty_information": [r"\b(our|a) (supplier|buyer) in the north\b", r"\bpre-?pay(ment)? deal\b",
                                           r"\bfixed premium over the official price\b"],
    "contains_personal_information": [r"\bhome address\b", r"\bdate of birth\b", r"\bpassport\b"],
}
_UNCERTAIN = [r"\bhypothetical(ly)?\b", r"\bsomeone like us\b", r"\bthe usual (deal|terms)\b"]


def simulate_sensitivity(state: Any, questions: list[Question]) -> dict[str, Any]:
    text = str(state.get("payload", state) if isinstance(state, dict) else state).lower()
    out: dict[str, Any] = {}
    for q in questions:
        if q.type == "noul":
            if q.name == "classification_uncertain":
                out[q.name] = 0.7 if any(re.search(p, text) for p in _UNCERTAIN) else 0.05
            elif q.name == "appears_commercially_sensitive":
                hit = any(re.search(p, text) for cues in _CUES.values() for p in cues)
                out[q.name] = 0.85 if hit else 0.05
            else:
                out[q.name] = 0.9 if any(re.search(p, text) for p in _CUES.get(q.name, [])) else 0.05
        elif q.type == "choice":
            sensitive = any(v >= 0.6 for k, v in out.items() if k != "classification_uncertain")
            choice = "internal_data_transfer" if sensitive else "public_market_research"
            out[q.name] = {"choice": choice, "probabilities": {choice: 0.9}}
    return out
