"""Decision clients: Microsoft-Decision-1.1 (Foundry), a generative reasoning baseline, and SIMULATED stand-ins.

Decision-1.1 API (per Microsoft Learn, "Deploy and use Microsoft-Decision-1.1"):
    POST {resource}/providers/microsoft/v1/systemone
    {"model": <deployment>, "state": <text|json>, "questions": {<name>: {type, instructions, criteria}}}
    -> {"model": ..., "answers": {<name>: {"type": "noul", "noul": p} | {"type": "choice", "choice": c, ...}}, "usage": ...}

Every client returns the same normalised DecisionResult, so the deterministic interpretation
policies (evidence gate, governance policy) do not depend on which model answered.

SIMULATED clients are deterministic heuristics used when Foundry is not configured. They verify
the plumbing (routing, gating, governance). They say nothing about model quality, and every
result they produce is labelled `simulated=True`.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from ..config import FoundrySettings

TOKEN_SCOPE = "https://cognitiveservices.azure.com/.default"


@dataclass(frozen=True)
class Question:
    name: str
    type: str  # noul | choice | score
    instructions: str
    criteria: dict[str, str] | list[str] | None = None

    def to_api(self) -> dict:
        q: dict[str, Any] = {"type": self.type, "instructions": self.instructions}
        if self.criteria is not None:
            q["criteria"] = self.criteria
        return q


@dataclass
class DecisionResult:
    """Normalised answers: noul -> float, choice -> {"choice", "probabilities"}, score -> float."""

    answers: dict[str, Any]
    model: str
    simulated: bool
    latency_ms: float
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    kind: str = "decision"  # decision | reasoning
    raw_usage: dict = field(default_factory=dict)

    def noul(self, name: str) -> float:
        return float(self.answers[name])

    def choice(self, name: str) -> tuple[str, float]:
        a = self.answers[name]
        return a["choice"], float(a.get("probabilities", {}).get(a["choice"], 1.0))


class DecisionClient(Protocol):
    kind: str

    async def decide(self, state: Any, questions: list[Question]) -> DecisionResult: ...


def decide_sync(client: DecisionClient, state: Any, questions: list[Question]) -> DecisionResult:
    """Run a decision from synchronous code (e.g. an ACS annotator dispatcher worker thread)."""
    return asyncio.run(client.decide(state, questions))


def _validate(answers: dict, questions: list[Question]) -> dict:
    """Fail closed on malformed answers: missing names, out-of-range probabilities, unknown choices."""
    out: dict[str, Any] = {}
    for q in questions:
        a = answers.get(q.name)
        if a is None:
            raise ValueError(f"decision answer missing for {q.name!r}")
        if q.type == "noul":
            p = float(a["noul"] if isinstance(a, dict) else a)
            if not 0.0 <= p <= 1.0:
                raise ValueError(f"noul probability out of range for {q.name!r}")
            out[q.name] = p
        elif q.type == "choice":
            choice = a["choice"] if isinstance(a, dict) else a
            options = list(q.criteria or [])
            if choice not in options:
                raise ValueError(f"unsupported choice for {q.name!r}")
            probs = (a.get("probabilities") or a.get("options") or {}) if isinstance(a, dict) else {}
            out[q.name] = {"choice": choice, "probabilities": {k: float(v) for k, v in dict(probs).items()}}
        else:
            out[q.name] = float(a["score"] if isinstance(a, dict) else a)
    return out


class _AuthMixin:
    settings: FoundrySettings
    _credential: Any = None

    def _headers(self) -> dict[str, str]:
        if self.settings.api_key:
            return {"api-key": self.settings.api_key}
        if self._credential is None:
            from azure.identity import DefaultAzureCredential

            self._credential = DefaultAzureCredential()
        return {"Authorization": f"Bearer {self._credential.get_token(TOKEN_SCOPE).token}"}


class FoundryDecisionClient(_AuthMixin):
    """Microsoft-Decision-1.1 over the Foundry `systemone` endpoint. Several questions are sent in one request."""

    kind = "decision"

    def __init__(self, settings: FoundrySettings, deployment: str | None = None, timeout_s: float = 30.0):
        if not settings.decision_configured:
            raise RuntimeError("Foundry decision deployment not configured")
        self.settings = settings
        self.deployment = deployment or settings.decision_deployment
        self.timeout_s = timeout_s

    async def decide(self, state: Any, questions: list[Question]) -> DecisionResult:
        body = {"model": self.deployment, "state": state, "questions": {q.name: q.to_api() for q in questions}}
        url = f"{self.settings.endpoint.rstrip('/')}/providers/microsoft/v1/systemone"
        start = time.perf_counter()
        async with httpx.AsyncClient(timeout=self.timeout_s, follow_redirects=False) as http:
            resp = await http.post(url, json=body, headers={**self._headers(), "Content-Type": "application/json"})
        latency = (time.perf_counter() - start) * 1000
        resp.raise_for_status()
        payload = resp.json()
        usage = payload.get("usage") or {}
        tokens_in = int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
        return DecisionResult(
            answers=_validate(payload.get("answers") or {}, questions),
            model=str(payload.get("model", self.deployment)), simulated=False, latency_ms=latency,
            input_tokens=tokens_in, cost_usd=tokens_in / 1e6 * self.settings.decision_price_per_m_input,
            kind="decision", raw_usage=usage,
        )


class FoundryReasoningClient(_AuthMixin):
    """Generative baseline: the same named questions answered by a chat model as JSON probabilities.

    Uses the Azure OpenAI-compatible chat completions route of the Foundry resource. UNVERIFIED in
    this repository (no live deployment was available); see docs/governance_findings.md.
    """

    kind = "reasoning"
    api_version = "2024-10-21"

    def __init__(self, settings: FoundrySettings, timeout_s: float = 60.0):
        if not settings.chat_configured:
            raise RuntimeError("Foundry chat deployment not configured")
        self.settings = settings
        self.timeout_s = timeout_s

    async def decide(self, state: Any, questions: list[Question]) -> DecisionResult:
        spec = {q.name: q.to_api() for q in questions}
        prompt = (
            "Answer each named question about STATE. Return only JSON: {\"answers\": {name: "
            "{\"noul\": probability} | {\"choice\": option, \"probabilities\": {option: p}} | {\"score\": value}}}.\n"
            f"QUESTIONS: {json.dumps(spec)}\nSTATE: {json.dumps(state) if not isinstance(state, str) else state}"
        )
        url = (f"{self.settings.endpoint.rstrip('/')}/openai/deployments/{self.settings.chat_deployment}"
               f"/chat/completions?api-version={self.api_version}")
        body = {"messages": [{"role": "user", "content": prompt}], "response_format": {"type": "json_object"}}
        start = time.perf_counter()
        async with httpx.AsyncClient(timeout=self.timeout_s, follow_redirects=False) as http:
            resp = await http.post(url, json=body, headers=self._headers())
        latency = (time.perf_counter() - start) * 1000
        resp.raise_for_status()
        payload = resp.json()
        usage = payload.get("usage") or {}
        tin, tout = int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
        content = json.loads(payload["choices"][0]["message"]["content"])
        return DecisionResult(
            answers=_validate(content.get("answers") or {}, questions), model=self.settings.chat_deployment,
            simulated=False, latency_ms=latency, input_tokens=tin, output_tokens=tout,
            cost_usd=tin / 1e6 * self.settings.chat_price_per_m_input + tout / 1e6 * self.settings.chat_price_per_m_output,
            kind="reasoning", raw_usage=usage,
        )


Simulator = Callable[[Any, list[Question]], dict[str, Any]]


class SimulatedDecisionClient:
    """Deterministic stand-in. Labelled SIMULATED everywhere it appears."""

    def __init__(self, simulator: Simulator, kind: str = "decision", fail: bool = False):
        self.simulator = simulator
        self.kind = kind
        self.fail = fail
        self.calls = 0

    async def decide(self, state: Any, questions: list[Question]) -> DecisionResult:
        self.calls += 1
        if self.fail:
            raise ConnectionError("simulated classifier outage")
        start = time.perf_counter()
        answers = _validate(self.simulator(state, questions), questions)
        return DecisionResult(answers=answers, model=f"SIMULATED-{self.kind}", simulated=True,
                              latency_ms=(time.perf_counter() - start) * 1000, kind=self.kind)


def make_clients(settings: FoundrySettings, simulator: Simulator) -> dict[str, DecisionClient]:
    """Return the decision and reasoning clients: live when configured, SIMULATED otherwise."""
    decision: DecisionClient = (FoundryDecisionClient(settings) if settings.decision_configured
                                else SimulatedDecisionClient(simulator, "decision"))
    reasoning: DecisionClient = (FoundryReasoningClient(settings) if settings.chat_configured
                                 else SimulatedDecisionClient(simulator, "reasoning"))
    return {"decision": decision, "reasoning": reasoning}
