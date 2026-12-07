"""Sanitised governance and workflow telemetry (OpenTelemetry).

Tracing OBSERVES execution. Hooks and the governance toolkit CONTROL execution.

Only allow-listed, payload-free attributes are recorded: identifiers, verdicts, policy ids,
latencies and costs. Raw model inputs, portfolio data, tool arguments and annotation values
are never exported, so telemetry cannot become an alternative exfiltration channel.
If APPLICATIONINSIGHTS_CONNECTION_STRING is set and `azure-monitor-opentelemetry-exporter` is installed,
the same sanitised spans are exported to Application Insights (Foundry tracing).
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

SAFE_ATTRIBUTES = frozenset({
    "correlation_id", "investigation_id", "event_id", "desk", "actor", "tool", "interception_point",
    "trust_boundary", "destination_class", "verdict", "policy_id", "reason_code", "policy_version",
    "enforcement", "executed", "latency_ms", "annotation_mode", "annotation_model", "simulated",
    "annotation_latency_ms", "annotation_cost_usd", "recovery_attempt", "recovery_outcome",
    "decision_model", "decision_kind", "next_action", "gate_action", "route", "iteration", "pipeline",
    "inference_cost_usd", "inference_latency_ms", "status",
})

_exporter = InMemorySpanExporter()
_configured = False


def configure() -> InMemorySpanExporter:
    """Install the tracer provider once. The in-memory exporter always runs (for the UI and tests)."""
    global _configured
    if not _configured:
        provider = TracerProvider()
        provider.add_span_processor(SimpleSpanProcessor(_exporter))
        conn = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING")
        if conn:
            try:
                from azure.monitor.opentelemetry.exporter import AzureMonitorTraceExporter
                from opentelemetry.sdk.trace.export import BatchSpanProcessor

                provider.add_span_processor(BatchSpanProcessor(AzureMonitorTraceExporter(connection_string=conn)))
            except ImportError:  # optional dependency
                pass
        trace.set_tracer_provider(provider)
        _configured = True
    return _exporter


def sanitise(attrs: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in attrs.items():
        if k in SAFE_ATTRIBUTES and v is not None and isinstance(v, (str, bool, int, float)):
            out[k] = v
    return out


tracer = trace.get_tracer("commodity_intelligence")


@contextmanager
def span(name: str, **attrs: Any):
    configure()
    with tracer.start_as_current_span(name, attributes=sanitise(attrs)) as s:
        yield s


def set_attrs(s, **attrs: Any) -> None:
    for k, v in sanitise(attrs).items():
        s.set_attribute(k, v)


def child_span(name: str, start_ns: int, end_ns: int, **attrs: Any) -> None:
    """Record a retrospective child span, e.g. an annotator that ran in an ACS worker thread."""
    configure()
    s = tracer.start_span(name, start_time=start_ns, attributes=sanitise(attrs))
    s.end(end_time=end_ns)


def finished_spans() -> list:
    return list(_exporter.get_finished_spans())


def clear() -> None:
    _exporter.clear()
