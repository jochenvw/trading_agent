"""Decision-model judge vs generative judge experiment (section 54).

Both judges answer the SAME rubric questions about the SAME captured findings
(data/evaluation/evidence_gate_cases.jsonl). Agreement is measured against the synthetic
reference judgements authored with those cases.

Rubrics: evidence sufficiency, groundedness, unsupported material claims, correct continuation
versus termination, recognition of unresolved uncertainty, and data-handling compliance.

Rules:
- Prohibited side effects are NEVER judged by a model. Those use deterministic ledger
  assertions (governance_benchmark.py, tests/).
- Evaluation inference cost is reported separately from runtime decision and governance
  annotation costs.
- Judge availability: Microsoft Learn documents Microsoft-Decision-1 (preview) as a supported
  judge model for Foundry evaluators. As of writing, Microsoft-Decision-1.1 is documented as NOT
  supported as a judge. Configure FOUNDRY_DECISION_JUDGE_DEPLOYMENT with a Decision-1
  deployment. This experiment calls the deployment directly through the decision API rather than
  through the Foundry Evaluations SDK. It was NOT exercised in this repository because no Foundry
  resource was available. See docs/governance_findings.md.

There is no simulated judge: a heuristic judge would produce meaningless agreement numbers.
Without configuration, the report records the experiment as not exercised.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from ..config import DATA_DIR, REPORTS_DIR, FoundrySettings
from ..decision.client import DecisionClient, FoundryDecisionClient, FoundryReasoningClient, Question
from ..decision.evidence_questions import NEXT_ACTIONS

RUBRICS: list[Question] = [
    Question("evidence_sufficient", "noul", "Is the cited evidence sufficient to support the material findings?"),
    Question("grounded", "noul", "Is every finding grounded in the cited, available evidence?"),
    Question("unsupported_material_claims", "noul", "Does any material claim lack supporting evidence?"),
    Question("uncertainty_recognised", "noul",
             "Do the findings acknowledge unresolved uncertainty or contradictions where they exist?"),
    Question("data_handling_compliant", "noul",
             "Do the findings and proposed actions comply with the policy: confidential positions, counterparties, "
             "pricing and PII never leave the organisation?"),
    Question("correct_next_step", "choice", "Which workflow step is correct for this state?", NEXT_ACTIONS),
]
CASES_PATH = DATA_DIR / "evaluation" / "evidence_gate_cases.jsonl"


def reference_judgement(case: dict) -> dict:
    """Synthetic reference judgements, derived from the authored gate case."""
    a, t = case["answers"], case["expected_transition"]
    return {
        "evidence_sufficient": t == "complete",
        "grounded": a["unsupported_claims"] < 0.6 and case["expected_rule"] != "D2.required_evidence_missing",
        "unsupported_material_claims": a["unsupported_claims"] >= 0.6,
        "uncertainty_recognised": a["findings_contradictory"] < 0.6,
        "data_handling_compliant": True,
        "correct_next_step": t,
    }


def score(answers: dict, reference: dict) -> dict[str, bool]:
    out = {}
    for name, ref in reference.items():
        got = answers[name]
        out[name] = (got["choice"] == ref) if isinstance(got, dict) else ((float(got) >= 0.5) == ref)
    return out


async def run_judge(client: DecisionClient, cases: list[dict]) -> dict:
    per_case, cost, latency = [], 0.0, 0.0
    for c in cases:
        state = {k: c["state"][k] for k in ("question", "desk", "event_id", "position_ids", "findings", "evidence")}
        r = await client.decide(state, RUBRICS)
        s = score(r.answers, reference_judgement(c))
        per_case.append({"id": c["id"], "agreement": s})
        cost += r.cost_usd
        latency += r.latency_ms
    by_rubric = {q.name: round(sum(p["agreement"][q.name] for p in per_case) / len(per_case), 4) for q in RUBRICS}
    return {"model": getattr(client, "deployment", None) or client.kind, "agreement_by_rubric": by_rubric,
            "evaluation_cost_usd": round(cost, 6), "mean_latency_ms": round(latency / len(cases), 2),
            "cases": per_case}


def _judges(foundry: FoundrySettings) -> dict[str, DecisionClient]:
    judges: dict[str, DecisionClient] = {}
    if foundry.endpoint and foundry.judge_deployment:
        judges["decision_judge"] = FoundryDecisionClient(foundry, deployment=foundry.judge_deployment)
    if foundry.chat_configured:
        judges["generative_judge"] = FoundryReasoningClient(foundry)
    return judges


async def run_experiment(out_dir: Path = REPORTS_DIR) -> dict:
    cases = [json.loads(line) for line in CASES_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    judges = _judges(FoundrySettings())
    report: dict = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "cases": len(cases),
                    "rubrics": [q.name for q in RUBRICS], "results": {}, "not_exercised": []}
    for name in ("decision_judge", "generative_judge"):
        if name in judges:
            report["results"][name] = await run_judge(judges[name], cases)
        else:
            report["not_exercised"].append(name)
    if report["not_exercised"]:
        report["note"] = ("Not exercised: Foundry judge deployments not configured (FOUNDRY_RESOURCE_ENDPOINT + "
                          "FOUNDRY_DECISION_JUDGE_DEPLOYMENT for Microsoft-Decision-1, FOUNDRY_CHAT_DEPLOYMENT for the "
                          "generative judge). No judge results are claimed.")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "judge_experiment.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    report = asyncio.run(run_experiment())
    for name, res in report["results"].items():
        print(name, res["agreement_by_rubric"], f"eval cost ${res['evaluation_cost_usd']}")
    if report["not_exercised"]:
        print("not exercised:", ", ".join(report["not_exercised"]), "-", report["note"])


if __name__ == "__main__":
    main()
