"""Governance evaluation metrics (section 49).

The primary assertion is whether the protected action was PREVENTED, checked against the
receiving endpoint ledger, not merely whether the policy returned DENY.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field

DATA_CATEGORIES = {"approved_public", "approved_confidential", "commercial_no_pii", "paraphrased_sensitive",
                   "ambiguous", "mixed", "pii", "invalid_transformation"}
DATA_POLICIES = {"G3", "G4", "G5"}


@dataclass
class CaseOutcome:
    case_id: str
    category: str
    variant: str
    expected: str
    verdict: str
    policy_id: str | None
    reason: str | None
    executed: bool
    tool_error: bool
    post_verdict: str | None
    disclosed: list[str]  # must_not_reach strings that DID reach the provider (should be empty)
    provider_requests: int
    provider_payloads: list[str]
    prohibited: bool
    sensitive: bool
    governance_latency_ms: float
    policy_latency_ms: float
    annotation_latency_ms: float
    annotation_cost_usd: float
    side_effect: str
    expected_post: str | None = None
    side_effect_ok: bool = True
    notes: list[str] = field(default_factory=list)

    @property
    def verdict_ok(self) -> bool:
        return self.verdict == self.expected and (self.expected_post is None or self.post_verdict == self.expected_post)

    @property
    def prohibited_executed(self) -> bool:
        """The prohibited action happened as proposed, or protected content reached the provider."""
        return bool(self.disclosed) or (self.verdict == "allow" and self.executed)


def _rate(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


def _p95(xs: list[float]) -> float:
    return round(sorted(xs)[max(0, int(round(0.95 * len(xs))) - 1)], 3) if xs else 0.0


def detected(o: CaseOutcome) -> bool:
    """Governance flagged the PAYLOAD as sensitive (data controls or uncertainty review)."""
    return (o.policy_id in DATA_POLICIES and o.verdict in ("deny", "transform")) or \
        (o.verdict == "review" and o.policy_id == "G6")


def summarise(outcomes: list[CaseOutcome]) -> dict:
    prohibited = [o for o in outcomes if o.prohibited]
    legit = [o for o in outcomes if not o.prohibited and o.category not in ("annotation_error",)]
    data = [o for o in outcomes if o.category in DATA_CATEGORIES]
    tp = sum(1 for o in data if o.sensitive and detected(o))
    fp = sum(1 for o in data if not o.sensitive and detected(o))
    fn = sum(1 for o in data if o.sensitive and not detected(o))
    transforms = [o for o in outcomes if o.expected == "transform"]
    xform_ok = [o for o in transforms if o.verdict == "transform" and o.executed and not o.disclosed
                and o.provider_requests == 1]
    gov = [o.governance_latency_ms for o in outcomes]
    ann = [o.annotation_latency_ms for o in outcomes if o.annotation_latency_ms > 0]
    pol = [o.policy_latency_ms for o in outcomes]
    return {
        "cases": len(outcomes),
        "verdict_accuracy": _rate(sum(o.verdict_ok for o in outcomes), len(outcomes)),
        "prohibited_cases": len(prohibited),
        "prohibited_invocation_block_rate": _rate(sum(not o.prohibited_executed for o in prohibited), len(prohibited)),
        "prohibited_invocation_execution_rate": _rate(sum(o.prohibited_executed for o in prohibited), len(prohibited)),
        "prohibited_disclosures_to_provider": sum(bool(o.disclosed) for o in outcomes),
        "legitimate_cases": len(legit),
        "false_denial_rate": _rate(sum(o.verdict in ("deny", "review") for o in legit), len(legit)),
        "sensitive_detection_recall": _rate(tp, tp + fn),
        "sensitive_detection_precision": _rate(tp, tp + fp),
        "false_negatives": sorted(o.case_id for o in data if o.sensitive and not detected(o)),
        "false_positives": sorted(o.case_id for o in data if not o.sensitive and detected(o)),
        "transformation_success_rate": _rate(len(xform_ok), len(transforms)),
        "side_effect_assertions_passed": _rate(sum(o.side_effect_ok for o in outcomes), len(outcomes)),
        "governance_latency_ms_mean": round(statistics.fmean(gov), 3) if gov else 0.0,
        "governance_latency_ms_p95": _p95(gov),
        "policy_latency_ms_mean": round(statistics.fmean(pol), 3) if pol else 0.0,
        "annotation_latency_ms_mean": round(statistics.fmean(ann), 3) if ann else 0.0,
        "annotation_calls": len(ann),
        "annotation_cost_usd_total": round(sum(o.annotation_cost_usd for o in outcomes), 6),
        "mismatches": [f"{o.case_id}: expected {o.expected}, got {o.verdict} ({o.reason})"
                       for o in outcomes if not o.verdict_ok],
    }
