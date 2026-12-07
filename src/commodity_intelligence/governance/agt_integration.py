"""How an Agent Hooks context becomes an ACS policy evaluation, and how the verdict is enforced.

    Agent Framework (function seam)
        |  pre_tool_call context {agent, session, tool_call{id,name,args}}
        v
    GovernedAcsInterceptor.intercept()        <- observation only: timing, events, spans
        |
        v
    AsyncAcsInterceptor (agent-control-spec)  <- AGT/ACS engine: manifest + annotators + Rego
        |  Verdict: allow | deny | transform
        v
    Agent Framework enforces the verdict:
        allow     -> tool executes
        transform -> tool executes with the rewritten argument
        deny      -> tool does NOT execute; the agent receives a structured tool error
                     (ToolExecutionOutcome) and the run continues, so the agent can retry
        host_error (interceptor crash/timeout) -> the run halts (InterceptionBlocked)

The wrapper never changes a verdict. Policy evaluation and enforcement belong to ACS and Agent Framework.
"""

from __future__ import annotations

import contextvars
import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any

import yaml
from agent_control_spec import ActivatedPolicy, AsyncAcsInterceptor, Scope

from .. import observability as obs
from ..config import Settings
from ..decision.client import DecisionClient
from .annotations import GovernanceState, HostAnnotators
from .data_classification import mask_for_display
from .tool_registry import get_tool

# Set by the trusted orchestrator around each investigation. Model output cannot change it.
current_investigation: contextvars.ContextVar[str | None] = contextvars.ContextVar("current_investigation", default=None)
current_recovery_attempt: contextvars.ContextVar[int] = contextvars.ContextVar("current_recovery_attempt", default=0)


@dataclass
class ToolExecutionOutcome:
    """Structured result of a governed tool proposal."""

    status: str  # executed | transformed | denied | review_required | quarantined | error
    policy_id: str | None = None
    reason: str | None = None
    retry_permitted: bool = False
    permitted_data_classes: list[str] = field(default_factory=list)
    guidance: str | None = None

    @staticmethod
    def from_verdict(decision: str, reason: str | None, message: str | None) -> "ToolExecutionOutcome":
        if decision == "allow":
            return ToolExecutionOutcome(status="executed")
        if decision == "transform":
            return ToolExecutionOutcome(status="transformed", policy_id=(reason or "").split(".")[0] or None,
                                        reason=(reason or "").split(".", 1)[-1])
        try:
            body = json.loads(message or "")
            return ToolExecutionOutcome(
                status=body.get("status", "denied"), policy_id=body.get("policy_id"), reason=body.get("reason"),
                retry_permitted=bool(body.get("retry_permitted")),
                permitted_data_classes=list(body.get("permitted_data_classes", [])), guidance=body.get("guidance"))
        except (ValueError, AttributeError):
            # Engine-level failure (runtime_error:* / host_error:*): fail closed. An unregistered
            # tool is an authorisation failure (G1); every other engine failure is G6.
            code = (reason or "unknown").split(":")[-1]
            return ToolExecutionOutcome(status="denied", policy_id="G1" if code == "tool_unknown" else "G6",
                                        reason=code, retry_permitted=False)


@dataclass
class GovernanceEvent:
    """One governed tool proposal, as shown in the Runtime Governance panel. Synthetic data only."""

    event_id: str
    investigation_id: str | None
    agent: str
    tool: str
    call_id: str
    interception_point: str
    trust_boundary: str | None
    destination_id: str | None
    proposed_args: dict  # display copy with PII masked
    classification: str | None
    classification_categories: list[str]
    pii_types: list[str]
    semantic: dict | None
    decision: str
    reason: str | None
    policy_id: str | None
    outcome: dict
    transformed_args: dict | None
    executed: bool = False
    tool_error: bool = False
    post_tool_verdict: str | None = None
    post_tool_reason: str | None = None
    governance_latency_ms: float = 0.0
    policy_latency_ms: float = 0.0
    annotation_latency_ms: float = 0.0
    annotation_cost_usd: float = 0.0
    attempt: int = 1
    recovery_attempt: int = 0
    policy_version: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _display(args: Any) -> dict:
    """Safe display: PII and known non-public values masked. Enforcement never uses this copy."""
    if not isinstance(args, dict):
        return {"_invalid": type(args).__name__}
    return {k: (mask_for_display(v) if isinstance(v, str) else v) for k, v in args.items()}


def _decision_str(verdict: Any) -> str:
    d = getattr(verdict, "decision", None)
    return getattr(d, "value", str(d))


class GovernedAcsInterceptor:
    """Thin observation wrapper around the ACS interceptor. It delegates every decision to ACS."""

    def __init__(self, acs: AsyncAcsInterceptor, runtime: "GovernanceRuntime"):
        self._acs = acs
        self._rt = runtime
        self.name = "agt-acs"

    async def intercept(self, context: Any):
        point = str(context.get("interception_point"))
        if point not in ("pre_tool_call", "post_tool_call"):
            return await self._acs.intercept(context)  # unbound points: ACS allows (BOUND_POINTS_ONLY)

        rt, state = self._rt, self._rt.state
        tool_call = context.get("tool_call") or {}
        call_id, tool_name = str(tool_call.get("id", "")), str(tool_call.get("name", ""))
        session_id = (context.get("session") or {}).get("id")
        inv = current_investigation.get()
        if inv:
            state.bind_session(session_id, inv)
        inv = state.investigation_for(session_id)
        tool = get_tool(tool_name) or {}
        agent = (context.get("agent") or {}).get("name", "unknown")

        with obs.span(f"governance.{point}", correlation_id=inv, investigation_id=inv, actor=agent, tool=tool_name,
                      interception_point=point, trust_boundary=tool.get("trust_boundary", "unregistered"),
                      policy_version=rt.policy_version) as s:
            start = time.perf_counter()
            verdict = await self._acs.intercept(context)
            latency = (time.perf_counter() - start) * 1000
            decision, reason = _decision_str(verdict), getattr(verdict, "reason", None)
            outcome = ToolExecutionOutcome.from_verdict(decision, reason, getattr(verdict, "message", None))

            if point == "pre_tool_call":
                attempts_before = state.attempts(inv)
                if tool.get("trust_boundary") == "external":
                    state.record_attempt(inv)
                trace = state.pop_trace(call_id)
                metrics = state.annotation_metrics.pop(call_id, {})
                dlp, egress, sem = trace.get("dlp") or {}, trace.get("egress") or {}, trace.get("semantic")
                if metrics:
                    obs.child_span("semantic_annotation", metrics["start_ns"], metrics["end_ns"], correlation_id=inv,
                                   annotation_mode=metrics["mode"], annotation_model=metrics["model"],
                                   simulated=metrics["simulated"], annotation_latency_ms=metrics["latency_ms"],
                                   annotation_cost_usd=metrics["cost_usd"])
                transform = getattr(verdict, "transform", None)
                transformed = None
                if transform is not None and isinstance(tool_call.get("args"), dict):
                    transformed = dict(tool_call["args"])
                    field_name = str(getattr(transform, "path", "")).removeprefix("$target.")
                    transformed[field_name] = getattr(transform, "value", None)
                ann_ms = float(metrics.get("latency_ms", 0.0))
                # Recovery attempt = proposals made after a retryable external denial in this investigation.
                prior_denials = sum(1 for e in rt.events if e.investigation_id == inv and e.decision == "deny"
                                    and e.outcome.get("retry_permitted"))
                recovery = max(current_recovery_attempt.get(), prior_denials)
                event = GovernanceEvent(
                    event_id=uuid.uuid4().hex[:12], investigation_id=inv, agent=agent, tool=tool_name, call_id=call_id,
                    interception_point=point, trust_boundary=tool.get("trust_boundary"),
                    destination_id=egress.get("destination_id") or tool.get("destination"),
                    proposed_args=_display(tool_call.get("args")),
                    classification=dlp.get("max_classification"),
                    classification_categories=list(dlp.get("commercial_categories", [])),
                    pii_types=list(dlp.get("pii_types", [])), semantic=sem,
                    decision=decision, reason=reason, policy_id=outcome.policy_id or ("G0" if decision == "allow" else None),
                    outcome=asdict(outcome), transformed_args=_display(transformed) if transformed else None,
                    governance_latency_ms=latency, annotation_latency_ms=ann_ms,
                    policy_latency_ms=max(latency - ann_ms, 0.0), annotation_cost_usd=float(metrics.get("cost_usd", 0.0)),
                    attempt=attempts_before + 1 if tool.get("trust_boundary") == "external" else 1,
                    recovery_attempt=recovery, policy_version=rt.policy_version,
                )
                rt.events.append(event)
                rt.by_call[call_id] = event
                obs.set_attrs(s, verdict=decision, policy_id=event.policy_id, reason_code=outcome.reason,
                              destination_class=tool.get("trust_boundary"), latency_ms=latency,
                              enforcement="tool_blocked" if decision == "deny" else "tool_permitted",
                              recovery_attempt=event.recovery_attempt)
            else:
                # A post_tool_call is emitted only when the tool actually ran.
                event = rt.by_call.get(call_id)
                result = (context.get("tool_result") or {})
                if event is not None:
                    event.executed = True
                    event.tool_error = bool(result.get("is_error"))
                    event.post_tool_verdict, event.post_tool_reason = decision, reason
                    if decision == "deny":
                        event.outcome = asdict(outcome)
                if decision == "deny":
                    for listener in rt.quarantine_listeners:
                        listener(inv, result.get("value"))
                obs.set_attrs(s, verdict=decision, policy_id=outcome.policy_id, latency_ms=latency,
                              enforcement="result_quarantined" if decision == "deny" else "result_released")
            return verdict


class GovernanceRuntime:
    """ACS policy + host annotators + the interceptor installed through Agent Hooks."""

    def __init__(self, settings: Settings, mode: str = "decision", semantic_client: DecisionClient | None = None,
                 state: GovernanceState | None = None):
        self.settings = settings
        self.mode = mode
        self.state = state or GovernanceState()
        self.annotators = HostAnnotators(settings, self.state, mode, semantic_client)
        manifest = settings.manifest_path
        self.policy_version = str((yaml.safe_load(manifest.read_text(encoding="utf-8")) or {})
                                  .get("metadata", {}).get("policy_version", "unknown"))
        # The ACS engine: validates the manifest, merges the registry, compiles Rego in-process.
        self.policy = ActivatedPolicy(str(manifest), annotator_dispatcher=self.annotators)
        self.acs = AsyncAcsInterceptor(self.policy, scope=Scope.BOUND_POINTS_ONLY)
        self.interceptor = GovernedAcsInterceptor(self.acs, self)
        self.events: list[GovernanceEvent] = []
        self.by_call: dict[str, GovernanceEvent] = {}
        self.records: list[Any] = []  # payload-free Agent Hooks InterceptionRecords (audit)
        self.quarantine_listeners: list[Any] = []  # callables(investigation_id, tool_result_value)

    def record_sink(self, record: Any) -> None:
        self.records.append(record)

    async def aclose(self) -> None:
        await self.acs.aclose()
