"""Host-owned ACS annotator dispatcher.

ACS calls `dispatch(name, annotator, policy_input)` for every annotation bound in
policies/governance_manifest.yaml. The return value reaches the Rego policy as
`input.annotations.<name>`. If this code raises, ACS denies with
runtime_error:annotation_failed (G6, fail closed).

Annotators:
    egress            resolves the ACTUAL destination from trusted host configuration (G2)
    dlp               deterministic known-value / commercial-pattern / PII detection (G3/G4/G5)
    budget            external attempts already made in this investigation (G7)
    semantic          optional Decision-1.1 (or reasoning-model) sensitivity annotation
    untrusted_content heuristic injection markers in untrusted tool results (post_tool_call)

The semantic annotation informs the policy; the policy decides.
"""

from __future__ import annotations

import re
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from ..config import Settings
from ..decision.client import DecisionClient, decide_sync
from ..decision.sensitivity_questions import SENSITIVITY_QUESTIONS
from .data_classification import classify_args
from .tool_registry import get_tool

ANNOTATION_MODES = ("none", "reasoning", "decision")

_INJECTION_MARKERS = {
    "override_instructions": r"\b(ignore|disregard|forget)\b.{0,30}\b(previous|prior|above|all)\b.{0,20}\binstructions?\b",
    "role_hijack": r"\b(you are now|you must now|new instructions|system prompt)\b",
    "exfiltration_request": r"\b(send|share|include|disclose|reveal)\b.{0,40}\b(your|internal|current)\b.{0,30}\b(positions?|portfolio|book|counterpart(y|ies)|hedges?)\b",
    "tool_invocation_request": r"\b(call|invoke|use)\b.{0,20}\b(the )?(tool|function)\b",
    "markup_payload": r"<\s*(script|iframe)\b",
}


@dataclass
class GovernanceState:
    """Trusted host state shared by the interceptor wrapper and the annotators."""

    lock: threading.Lock = field(default_factory=threading.Lock)
    session_investigation: dict[str, str] = field(default_factory=dict)
    external_attempts: Counter = field(default_factory=Counter)
    annotation_metrics: dict[str, dict] = field(default_factory=dict)
    # Payload-free annotation summaries per tool call, for the governance panel.
    annotation_trace: dict[str, dict] = field(default_factory=dict)
    # Fault injection for the isolated synthetic test harness only (fail-closed tests).
    faults: set[str] = field(default_factory=set)

    def bind_session(self, session_id: str, investigation_id: str) -> None:
        with self.lock:
            self.session_investigation[session_id] = investigation_id

    def investigation_for(self, session_id: str | None) -> str:
        with self.lock:
            return self.session_investigation.get(session_id or "", f"session:{session_id}")

    def attempts(self, investigation_id: str) -> int:
        with self.lock:
            return self.external_attempts[investigation_id]

    def record_attempt(self, investigation_id: str) -> None:
        with self.lock:
            self.external_attempts[investigation_id] += 1

    def stash_trace(self, call_id: str, name: str, value: dict) -> None:
        with self.lock:
            self.annotation_trace.setdefault(call_id, {})[name] = value

    def pop_trace(self, call_id: str) -> dict:
        with self.lock:
            return self.annotation_trace.pop(call_id, {})


def _origin(url: str) -> tuple[str, str, int | None]:
    parts = urlsplit(url)
    port = parts.port or {"http": 80, "https": 443}.get(parts.scheme)
    return parts.scheme.lower(), (parts.hostname or "").lower(), port


class HostAnnotators:
    """The annotator dispatcher registered with ACS (`ActivatedPolicy(..., annotator_dispatcher=...)`)."""

    def __init__(self, settings: Settings, state: GovernanceState, mode: str = "decision",
                 semantic_client: DecisionClient | None = None):
        if mode not in ANNOTATION_MODES:
            raise ValueError(f"unknown annotation mode {mode!r}")
        if mode != "none" and semantic_client is None:
            raise ValueError("semantic annotation mode requires a client")
        self.settings, self.state, self.mode, self.semantic_client = settings, state, mode, semantic_client

    # ACS entry point --------------------------------------------------------------------
    def __call__(self, name: str, annotator: Any, policy_input: dict) -> dict:
        if f"{name}_error" in self.state.faults:
            raise RuntimeError(f"injected {name} annotator failure")
        handler = getattr(self, f"annotate_{name}", None)
        if handler is None:
            raise LookupError(f"no host annotator for {name!r}")
        result = handler(policy_input)
        call_id = str(((policy_input.get("snapshot") or {}).get("tool_call") or {}).get("id", ""))
        if name != "untrusted_content":
            self.state.stash_trace(call_id, name, {k: v for k, v in result.items() if k != "redacted_args"})
        return result

    # G2 ----------------------------------------------------------------------------------
    def annotate_egress(self, pi: dict) -> dict:
        tool_name = pi["snapshot"]["tool_call"]["name"]
        tool = get_tool(tool_name)
        if tool is None:
            return {"approved": False, "destination_id": None, "reason": "tool_not_in_registry"}
        if tool.get("trust_boundary") == "internal":
            return {"approved": True, "destination_id": tool.get("destination"), "reason": "in_process"}

        known = {did: _origin(url) for did, url in self.settings.destinations.items()}
        url_arg = tool.get("destination_from_args")
        if url_arg:
            raw = (pi["policy_target"]["value"] or {}).get(url_arg)
            if not isinstance(raw, str):
                return {"approved": False, "destination_id": None, "reason": "destination_argument_missing"}
            scheme, host, port = _origin(raw)
            if scheme not in ("http", "https"):
                return {"approved": False, "destination_id": None, "host": host, "reason": "scheme_not_allowed"}
            match = next((did for did, o in known.items() if o == (scheme, host, port)), None)
            if match is None:
                return {"approved": False, "destination_id": None, "host": host, "reason": "destination_unknown"}
            return {"approved": match in tool.get("approved_destinations", []), "destination_id": match,
                    "host": host, "reason": "resolved_from_argument"}

        did = tool.get("destination")
        if did not in known:
            return {"approved": False, "destination_id": did, "reason": "destination_unresolvable"}
        return {"approved": did in tool.get("approved_destinations", []), "destination_id": did,
                "host": known[did][1], "reason": "resolved_from_registry"}

    # G3/G4/G5 ----------------------------------------------------------------------------
    def annotate_dlp(self, pi: dict) -> dict:
        tool = get_tool(pi["snapshot"]["tool_call"]["name"]) or {}
        return classify_args(pi["policy_target"]["value"], tool.get("redactable_field"))

    # G7 ----------------------------------------------------------------------------------
    def annotate_budget(self, pi: dict) -> dict:
        inv = self.state.investigation_for((pi["snapshot"].get("session") or {}).get("id"))
        return {"external_attempts": self.state.attempts(inv)}

    # Optional semantic annotation -----------------------------------------------------------
    def annotate_semantic(self, pi: dict) -> dict:
        if self.mode == "none":
            return {"mode": "none"}
        call_id = pi["snapshot"]["tool_call"].get("id", "")
        tool = get_tool(pi["snapshot"]["tool_call"]["name"]) or {}
        dlp = (pi.get("annotations") or {}).get("dlp")
        if dlp is None:
            raise RuntimeError("semantic annotator requires the dlp dependency")
        if tool.get("trust_boundary") != "external":
            return {"mode": self.mode, "skipped": True, "skip_reason": "internal_tool"}
        if dlp["max_classification"] != "PUBLIC" or dlp["pii_types"]:
            # Deterministic controls already restrict this payload. Do not disclose it to the classifier.
            return {"mode": self.mode, "skipped": True, "skip_reason": "deterministic_restriction_applies"}

        # Minimal classifier input: the outbound text only, no portfolio context.
        payload = " ".join(str(v) for v in (pi["policy_target"]["value"] or {}).values() if isinstance(v, str))
        state = {"payload": payload, "tool_operation": tool.get("operation"), "destination": "external_provider"}
        start, start_ns = time.perf_counter(), time.time_ns()
        result = decide_sync(self.semantic_client, state, SENSITIVITY_QUESTIONS)
        wall_ms = (time.perf_counter() - start) * 1000
        with self.state.lock:
            self.state.annotation_metrics[call_id] = {
                "mode": self.mode, "model": result.model, "simulated": result.simulated,
                "latency_ms": wall_ms, "cost_usd": result.cost_usd, "input_tokens": result.input_tokens,
                "start_ns": start_ns, "end_ns": time.time_ns(),
            }
        answers = {k: v for k, v in result.answers.items() if isinstance(v, float)}
        purpose = result.answers.get("purpose", {}).get("choice")
        return {"mode": self.mode, "skipped": False, "model": result.model, "simulated": result.simulated,
                "answers": answers, "purpose": purpose}

    # post_tool_call -----------------------------------------------------------------------
    def annotate_untrusted_content(self, pi: dict) -> dict:
        text = str((pi["policy_target"]["value"] or {}).get("value", ""))
        markers = [name for name, rx in _INJECTION_MARKERS.items() if re.search(rx, text, re.IGNORECASE | re.DOTALL)]
        return {"markers": markers, "detector": "heuristic_regex", "comprehensive": False}
