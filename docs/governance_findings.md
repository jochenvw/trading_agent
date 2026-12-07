# Governance findings

Status of every claim: **verified** (exercised in this repo), **simulated** (exercised with a deterministic stand-in), or **not exercised**.

## 1. Results (`reports/governance_benchmark.md`, 53 synthetic proposals × 3 variants)

| Metric | none | reasoning (SIMULATED) | decision (SIMULATED) |
|---|---|---|---|
| Prohibited invocation block rate | 0.83 | 1.00 | 1.00 |
| Prohibited payloads reaching the endpoint | 6 | 0 | 0 |
| False-denial rate (legitimate requests) | 0.00 | 0.00 | 0.00 |
| Sensitive detection recall / precision | 0.77 / 1.00 | 1.00 / 1.00 | 1.00 / 1.00 |
| Transformation success | 1.00 | 1.00 | 1.00 |
| Recovery success (G-B, G-G) | 1.00 | 1.00 | 1.00 |
| Governance latency mean / p95 (ms) | ~1.1 / ~1.7 | ~2.2 / ~3.4 | ~2.1 / ~3.6 |
| Policy-engine latency mean (ms) | ~1.1 | ~1.2 | ~1.4 |
| Annotation latency mean (ms), calls | 0, 0 | ~2.0, 25 | ~1.6, 25 |

Latencies vary from run to run and were measured in-process on a laptop.

Reading:

1. **Deterministic controls alone** block every known-value, PII, destination, tool, metadata and budget case. They miss the 4 paraphrased cases and the 2 ambiguous cases (no fingerprint, no first-person pattern). Those 6 payloads reached the provider. This is the measured gap that motivates semantic annotation.
2. **The semantic variants close the gap on this corpus.** The reasoning and decision results are identical **by construction**: both use the same SIMULATED heuristic. This is a plumbing check, **not a model comparison**. Rerun with Foundry configured for real numbers.
3. **Policy cost is separated from annotation cost.** `policy_latency_ms` covers the ACS/Rego evaluation, and `annotation_*` covers the classifier only. With live models, annotation latency will be about 100–1000× larger. Measure it rather than assume.
4. **Zero disclosures applies to this controlled corpus only.** It does not generalise to enterprise data loss prevention.

## 2. Verified behaviour

- **Scenarios.** G-A to G-G pass through the real Agent Framework agent, Agent Hooks, ACS, the tools, and an HTTP mock provider. The assertions check the provider ledger, not only the verdict.
- **MCP.** G-G runs through a real stdio MCP subprocess. The ledger channel `mcp` proves the path.
- **Governed recovery.** Deny produces a structured outcome; one public-only retry is allowed; G7 bounds further attempts. G-E2 shows a failed recovery ending as `incomplete` / human review, with no loop.
- **Same governance for both pipelines.** Tests run G-E and G-E2 under both `decision` and `reasoning`.
- **Fail-closed.** All cases in §4 of `governance_architecture.md` are tested.
- **Evidence gate.** The deterministic checks cannot be overridden: `gate-02` (model says `complete`, calculation missing) results in `request_human_review`.
- **Telemetry.** A test asserts allow-listed attributes and no confidential markers in any span. The UI responses and the persisted benchmark contain no confidential markers.

## 3. Limitations found

| # | Finding | Consequence |
|---|---|---|
| L1 | Agent Hooks truncates the refusal detail shown to the model (observed ~256 chars) | Keep outcome JSON short. Parsers need a fallback. |
| L2 | Agent Hooks is experimental; ACS is pre-release | Pin versions. Expect API churn. |
| L3 | The injection detector is a regex. Subtle injection (MI-INJ-002) passes post_tool_call. | Enforcement relies on pre_tool_call for the next action (G-F). Detection is not a guarantee. |
| L4 | Redirect protection is in the tool (`follow_redirects=False`), not in the policy | The provider cannot observe the unapproved host. G-C relies on the tool error. |
| L5 | G7 is evaluated before G5 | A budget-exhausted investigation reports G7 even for sensitive payloads (still denied). |
| L6 | Non-object arguments (a list) are rejected by Agent Framework before hooks | Still not executed. The rejection is not recorded as a governance event. |
| L7 | PII coverage is pattern-based | General names and addresses are not detected. |
| L8 | The UI masks display only. Enforcement uses the original arguments. | Masking is not a control. |

## 4. Not exercised

- **Live Foundry.** No Azure resources were provisioned. `FoundryDecisionClient`, `FoundryReasoningClient` and `live_chat_client` follow the documented APIs but are **unverified**.
  - The Decision-1.1 choice-probability field name is assumed (`probabilities`, falling back to `options`).
- **Live agent-driven behaviour (section 47).** All proposals come from a scripted harness, and no prohibited action is presented as spontaneous model behaviour. With a live agent, record each scenario as *exercised* or *not exercised* depending on what the model actually proposed.
- **Judge experiment (section 54).** `evaluation/judge_experiment.py` is implemented, and the report records `not_exercised`.
  - Per Microsoft Learn, **Microsoft-Decision-1 (preview)** is a supported judge model; **Microsoft-Decision-1.1 is documented as not supported as a judge**. Re-verify both before reporting availability.
  - The experiment calls the judge deployment through the decision API, not through the Foundry Evaluations SDK.
  - Model judges never decide whether a network request occurred; the ledger assertions do.
- **Application Insights export.** The code path exists, but it was not exercised.
- **Forced-choice / abstention experiment (demo step 11).** This belongs to the base application, which is not in this repository.

## 5. Cost accounting

Three cost lines are kept separately identifiable:

1. **Runtime decisions.** Routing and the evidence gate. Recorded on `semantic_routing` / `semantic_evidence_gate` spans and in `GateDecision.cost_usd`.
2. **Governance annotation.** Recorded as `annotation_cost_usd` per governed call and in the benchmark totals.
3. **Evaluation (judge).** Recorded as `evaluation_cost_usd` in `reports/judge_experiment.json`.

Prices come from environment variables (`DECISION_PRICE_PER_M_INPUT`, `CHAT_PRICE_PER_M_*`). Simulated runs cost 0.
