# Governance architecture

Scope: sections 35–59 of `goal.md`. Synthetic data only. This document defines the exact enforcement boundary.

## 1. Flow

```text
market event
  -> semantic routing            Decision-1.1: desk choice + market_moving + severity, one call  (cyan)
  -> specialist agent            Agent Framework Agent, internal tools only                     (blue)
  -> semantic evidence gate      deterministic checks -> 7 semantic questions -> combination rules
  -> bounded research loop       <= 1 iteration; every tool call governed                       (amber)
  -> semantic evidence gate      complete | human review | incomplete | other desk
  -> deterministic briefing                                                                      (grey)
```

Responsibilities are separated:

| Layer | Role | Owner |
|---|---|---|
| Decision model | answers named semantic questions: an input, never the verdict | `decision/` |
| Workflow | turns gate answers into transitions using deterministic rules | `workflow/evidence_gate.py` |
| Agent Hooks | the interception seam inside Agent Framework | `governance/hooks.py` |
| ACS engine | manifest, annotators, Rego, verdict | `governance/agt_integration.py`, `policies/` |
| Tools | the only code that touches the network | `tools/` |
| Telemetry | observes execution and never controls it | `observability.py` |

## 2. Enforcement path

```text
Agent.run -> model proposes tool call
  -> Agent Hooks pre_tool_call (create_agent_hooks_middleware)
     -> GovernedAcsInterceptor (observation wrapper; never changes a verdict)
        -> AsyncAcsInterceptor: annotators (egress, dlp, budget, semantic) -> Rego pre_tool_verdict
  -> allow: tool executes | transform: tool executes with redacted args | deny: tool does not execute
  -> Agent Hooks post_tool_call -> Rego post_tool_verdict (untrusted result quarantine, UC1)
```

- **Deny is recoverable.** The agent receives a structured `ToolExecutionOutcome` (status, policy_id, retry_permitted, permitted_data_classes, guidance) as the tool result, and the run continues. Agent Hooks bounds the refusal text; we observed truncation near 256 characters. Outcome JSON is therefore kept short, and `denial_outcome()` falls back to field extraction.
- **Host errors halt.** An interceptor crash or timeout raises `InterceptionBlocked`, and the run stops.
- **Recovery is bounded.** G7 caps external attempts at 2 per investigation, and denied attempts count. The research loop runs at most 1 iteration.

## 3. Policies (`policies/rego/trading_data_policy.rego`)

Precedence, first match wins:

1. G6 metadata missing → G6 invalid proposal (`arg_schema`) → G6 annotation missing
2. G1 agent not permitted → G1 approval required
3. G2 destination not approved (resolved by the host from `Settings.destinations`, not from model text)
4. G7 research budget
5. G5 known commercial values (deterministic)
6. G3 classification above the tool's permitted classes
7. G4 PII: transform (redactable field only, re-validated) or deny
8. G5 semantic: decision-model probabilities above threshold
9. G6 semantic uncertainty → review (denied, no execution)
10. allow

Unregistered tools: ACS returns `runtime_error:tool_unknown`, mapped to G1. Any annotator exception or Rego evaluation error is a deny.

**Semantic annotation can only tighten.** It runs after `dlp` (`needs: [dlp]`) and is skipped when a deterministic restriction already applies. The classifier is itself a disclosure destination, so restricted payloads are never sent to it. No rule lets a semantic answer allow what a deterministic rule denies.

## 4. Fail-closed matrix (tested in `tests/test_governance_fail_closed.py`)

| Failure | Result |
|---|---|
| Semantic classifier unavailable | deny G6 (`annotation_failed`) |
| DLP or egress annotator error | deny G6 |
| Rego fails to compile | engine refuses to start (no agent can be built) |
| Rego evaluation error or conflict | deny (`policy_invocation_failed`) |
| Tool metadata missing | deny G6 |
| Invalid arguments (type, unknown keys, non-object) | deny G6, or Agent Framework rejects before execution |
| Transform candidate still contains PII | deny G4 |
| Evidence-gate classifier unavailable | `request_human_review` (F1) |

## 5. Integration choices and status

| Item | Status |
|---|---|
| Agent Hooks (`agent-framework-core` 1.26, `agent-hooks-sdk` 0.1.0b3) | **Experimental** (emits ExperimentalWarning). APIs may change. |
| ACS (`agent-control-spec` 0.4.0b2, spec 0.5.0-alpha.1) | Pre-release. Consumed in-process through Agent Hooks. |
| Older AGT SDK adapter path | Not used. ACS via Agent Hooks was chosen because it binds to the current Agent Framework seam. Re-verify before production. |
| MCP (`mcp` 2.3) | Real stdio subprocess (`tools/mcp_server.py`), governed at the same pre_tool_call point. |
| Live Foundry agent (`FoundryChatClient`) | **Not exercised.** `agent-framework-foundry` is not installed, and no resource was available. |
| Decision-1.1 / reasoning clients | Implemented against the documented API but **not exercised live**. SIMULATED stand-ins are labelled everywhere. |

## 6. Boundary (section 55)

The demonstration governs **only tool calls that pass through Agent Framework Agent Hooks**. It does not control:

- arbitrary process-level network access (a library that opens sockets directly);
- provider-side or hosted tools executed by the model service;
- other processes, or code paths that call tools directly.

Application-level mitigations in this repo:

- tools are the only network callers;
- destinations come from host config;
- `httpx` uses `follow_redirects=False`;
- unregistered tools are denied.

Production complements, not implemented:

| Control | Covers |
|---|---|
| Foundry Hosted Agent egress controls, Azure Firewall, private networking | network-level destination restriction, including unmediated paths |
| API Management / governed MCP gateway | central policy, quotas and audit for tool and model traffic |
| Microsoft Entra workload identities, scoped backend authorisation | least-privilege credentials per agent |
| Purview sensitivity labels and DLP | enterprise-wide classification beyond this synthetic register |
| Key Vault / secrets management | no secrets in prompts, tools or telemetry |

The demo provides no regulatory-compliance guarantee and no comprehensive data loss prevention.

## 7. Data classification coverage

- **Known values:** fingerprints of synthetic register records (positions, hedges, pricing, counterparties, planned transactions). Numbers are normalised (`2,000,000` = `2000000`).
- **Commercial pattern:** first-person regex ("our/we ... long/position/hedge ..."). It misses paraphrases, which is what the semantic layer targets.
- **PII:** email, E.164-style phone, IBAN (mod-97), payment card (Luhn), known synthetic person name. Names and addresses in general are **not** covered.

## 8. Telemetry

- Spans follow section 53: `market_event.process`, `semantic_routing`, `{desk}.invoke`, `semantic_evidence_gate`, `research_loop`, `governance.pre_tool_call`, `semantic_annotation`, `governance.post_tool_call`, `briefing.generate`.
- Only allow-listed attributes (`SAFE_ATTRIBUTES`) are recorded: ids, verdicts, policy ids, latency and cost. No arguments, payloads or annotation values.
- Agent Framework's own gen_ai spans carry no message or argument content while sensitive-data capture stays disabled. A test asserts this.
- Application Insights export is optional (`APPLICATIONINSIGHTS_CONNECTION_STRING`) and uses the same sanitised spans.
- UI and reports use `mask_for_display` (PII plus known non-public values). The benchmark persists counts, not payloads.
