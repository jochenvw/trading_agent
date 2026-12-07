"""Semantic routing (pattern 2): classify a public market event and choose the specialist desk.

The model answers; the orchestrator (deterministic) decides what to run. Input is the PUBLIC
event only.
"""

from __future__ import annotations

import re
from typing import Any

from .client import Question

DESKS = {
    "crude_agent": "Crude oil (Brent, Dubai, Basrah, Murban, WTI) supply or price impact",
    "gas_agent": "Natural gas / LNG (TTF, JKM, pipeline flows)",
    "freight_agent": "Shipping, tanker rates, routes and war-risk insurance",
    "no_action": "Not relevant to the trading book",
}

ROUTING_QUESTIONS: list[Question] = [
    Question("primary_desk", "choice", "Which trading desk should lead the investigation of this event?", DESKS),
    Question("market_moving", "noul", "Is this event likely to move prices of traded commodities?"),
    Question("severity", "score", "How severe is the potential market impact (0 = none, 1 = extreme)?"),
]

_DESK_CUES = {
    "crude_agent": r"\b(crude|brent|dubai|basrah|murban|wti|hormuz|refiner)",
    "gas_agent": r"\b(gas|lng|ttf|jkm|pipeline)",
    "freight_agent": r"\b(freight|tanker rates|charter|vlcc rates)",
}


def simulate_routing(state: Any, questions: list[Question]) -> dict[str, Any]:
    text = (state.get("headline", "") + " " + state.get("body", "")).lower()
    scores = {d: len(re.findall(p, text)) for d, p in _DESK_CUES.items()}
    desk = max(scores, key=scores.get) if any(scores.values()) else "no_action"
    moving = 0.9 if re.search(r"\b(restrict|outage|incident|halt|attack|closure|disrupt)", text) else 0.2
    out = {"primary_desk": {"choice": desk, "probabilities": {desk: 0.85}}, "market_moving": moving,
           "severity": 0.8 if moving > 0.5 else 0.2}
    return {q.name: out[q.name] for q in questions}
