# Commodity Trading Intelligence Engine: semantic gates and runtime governance

Implements `goal.md` (sections 35–59): Decision-model semantic gates plus runtime agent governance. The stack is Microsoft Agent Framework with **Agent Hooks** and the **Agent Control Specification (ACS)** engine with Rego. Data is synthetic, and the controlled mock provider proves what actually left the application.

## Run

```powershell
uv sync
uv run pytest                                   # 44 tests: scenarios, fail-closed, recovery, evidence gate, corpus
uv run commodity-intelligence benchmark         # reports/governance_benchmark.{json,md}
uv run commodity-intelligence judge             # reports/judge_experiment.json (needs Foundry judges)
uv run commodity-intelligence demo              # console walkthrough (section 56)
uv run commodity-intelligence ui                # http://127.0.0.1:8765 Runtime Governance panel
```

Optional live Foundry configuration (not exercised in this repository):

| Variable | Purpose |
|---|---|
| `FOUNDRY_RESOURCE_ENDPOINT`, `FOUNDRY_API_KEY` (or Entra via `DefaultAzureCredential`) | resource access |
| `FOUNDRY_DECISION_DEPLOYMENT` | Microsoft-Decision-1.1, runtime decisions and annotation |
| `FOUNDRY_CHAT_DEPLOYMENT` | reasoning baseline and generative judge |
| `FOUNDRY_DECISION_JUDGE_DEPLOYMENT` | Microsoft-Decision-1 judge |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | sanitised trace export (needs `azure-monitor-opentelemetry-exporter`) |

Without these variables, semantic models are **SIMULATED** deterministic stand-ins, labelled as such in every output.

## Walkthrough files (section 52)

| File | Shows |
|---|---|
| `decision/evidence_questions.py` | seven semantic questions over intermediate findings, in one call |
| `workflow/evidence_gate.py` | deterministic checks → semantic answers → transition |
| `governance/hooks.py` | Agent Hooks registration (`middleware=[governance_hooks(runtime)]`) |
| `governance/agt_integration.py` | hook context → ACS evaluation → enforced verdict |
| `policies/rego/trading_data_policy.rego` | G1–G7, required annotations, fail-closed |
| `governance/annotations.py` | Decision-1.1 as a governance annotation (can only tighten) |
| `tools/external_research.py` | the only external path; it is governed |
| `evaluation/governance_benchmark.py` | ledger-based proof that prohibited calls did not arrive |

## Demo sequence (about 15 minutes)

1. `demo`: actors, Hormuz event, routing (reasoning and decision side by side).
2. Evidence gate selects `retrieve_more_evidence`.
3. A research proposal leaking the position is denied (G5).
4. The public-only reformulation is allowed.
5. The ledger shows only the public query.
6. `ui`: run G-B and G-D (intended vs executed), then G-G (MCP).
7. Open the walkthrough files.
8. Show `reports/governance_benchmark.md`.

## Docs

- `docs/governance_architecture.md`: flow, enforcement path, policy precedence, fail-closed matrix, boundary, telemetry.
- `docs/governance_findings.md`: results, limitations, and everything not exercised.

The demo is not a guarantee of regulatory compliance or comprehensive data loss prevention.
