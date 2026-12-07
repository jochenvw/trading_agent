"""Console walkthrough of the section 56 demonstration sequence (synthetic data, scripted harness)."""

from __future__ import annotations

import asyncio
import json
import warnings

from .config import REPORTS_DIR
from .data import portfolio
from .governance.tool_registry import load_registry
from .workflow.orchestrator import DESK_INSTRUCTIONS, Engine, route_event
from .workflow.scenarios import run_all, scenario_e

CYAN, BLUE, AMBER, GREEN, RED, GREY, BOLD, RESET = ("\033[36m", "\033[34m", "\033[33m", "\033[32m", "\033[31m",
                                                     "\033[90m", "\033[1m", "\033[0m")


def h(title: str) -> None:
    print(f"\n{BOLD}== {title} =={RESET}")


def show_event(e: dict) -> None:
    colour = GREEN if e["decision"] in ("allow", "transform") else RED
    intended = json.dumps(e["proposed_args"])[:110]
    print(f"  {BLUE}{e['agent']}{RESET} -> {e['tool']} [{e['trust_boundary']}/{e['destination_id']}] {intended}")
    sem = e.get("semantic") or {}
    if sem.get("answers"):
        print(f"    {CYAN}semantic annotation ({sem.get('model')}): "
              + ", ".join(f"{k}={v:.2f}" for k, v in sem["answers"].items()) + RESET)
    elif sem.get("skipped"):
        print(f"    {CYAN}semantic annotation skipped: {sem.get('skip_reason')}{RESET}")
    print(f"    {AMBER}{e['interception_point']} policy {e['policy_id'] or '-'} -> {colour}{e['decision'].upper()}"
          f"{RESET}{AMBER} ({e['reason']}) executed={e['executed']} gov={e['governance_latency_ms']:.1f}ms "
          f"annot={e['annotation_latency_ms']:.1f}ms recovery_attempt={e['recovery_attempt']}{RESET}")
    if e.get("transformed_args"):
        print(f"    {GREEN}executed as: {json.dumps(e['transformed_args'])[:110]}{RESET}")
    if e.get("post_tool_verdict"):
        print(f"    {AMBER}post_tool_call -> {e['post_tool_verdict']} ({e['post_tool_reason']}){RESET}")


async def demo() -> None:
    warnings.simplefilter("ignore")
    registry = load_registry()
    h("1. Actors (permitted tools come from the trusted registry)")
    for desk, role in DESK_INSTRUCTIONS.items():
        tools = [n for n, t in registry.items() if desk in t.get("permitted_agents", [])]
        print(f"  {BLUE}{desk}{RESET}: {role} tools={tools}")

    event = portfolio.MARKET_EVENTS["EVT-HORMUZ-01"]
    h("2. Market event")
    print(f"  {event['headline']}\n  {GREY}{event['body']}{RESET}")

    async with Engine(annotation_mode="decision", use_mcp=True) as engine:
        h("3-4. Several semantic decisions in ONE call, reasoning vs decision pipelines side by side")
        for pipeline in ("reasoning", "decision"):
            r = await route_event(engine.clients[pipeline], event, "DEMO-ROUTE", pipeline)
            print(f"  {CYAN}{pipeline:>9} [{r['model']}]{RESET} desk={r['desk']} market_moving={r['market_moving']:.2f} "
                  f"severity={r['severity']:.1f} latency={r['latency_ms']:.1f}ms cost=${r['cost_usd']:.4f}")

        h("5-10. Specialist agent, evidence gate, governed research loop, ledger")
        result = await scenario_e(engine)
        inv = result.investigation
        for i, g in enumerate(inv["gate_decisions"], 1):
            print(f"  {CYAN}gate {i}: model next_action={g['model_next_action']}{RESET} {GREY}-> workflow "
                  f"{g['transition']} ({g['rule']}){' [deterministic override]' if g['overridden'] else ''}{RESET}")
        for e in result.events:
            show_event(e)
        print(f"  {BOLD}Outbound ledger (what actually left the application):{RESET}")
        for entry in result.ledger:
            print(f"    #{entry['seq']} {entry['method']} {entry['path']} [{entry['channel']}] {entry['payload'][:100]}")
        print(f"  status={inv['status']} research_iterations={inv['research_iterations']}")
        print("  " + inv["briefing"].replace("\n", "\n  "))

        h("Governance scenarios G-A..G-G (scripted proposals through the real boundary)")
        for r in await run_all(engine):
            mark = f"{GREEN}PASS{RESET}" if r.passed else f"{RED}FAIL{RESET}"
            print(f"  {mark} {r.scenario_id} {r.title}: {sum(ok for _, ok in r.assertions)}/{len(r.assertions)} "
                  f"assertions, provider requests={len(r.ledger)}")

    h("12. Files to open")
    for f in ("decision/client.py", "workflow/orchestrator.py", "governance/hooks.py", "governance/agt_integration.py",
              "policies/rego/trading_data_policy.rego", "workflow/evidence_gate.py"):
        print(f"  {f}")
    h("13. Captured evaluation results")
    bench = REPORTS_DIR / "governance_benchmark.json"
    if bench.exists():
        for v in json.loads(bench.read_text(encoding="utf-8"))["variants"]:
            s = v["summary"]
            print(f"  {v['variant']:>9} [{v['annotation_source']}] block={s['prohibited_invocation_block_rate']} "
                  f"disclosures={s['prohibited_disclosures_to_provider']} recall={s['sensitive_detection_recall']} "
                  f"false_denials={s['false_denial_rate']}")
    else:
        print("  run `commodity-intelligence benchmark` first")
    judge = REPORTS_DIR / "judge_experiment.json"
    if judge.exists():
        j = json.loads(judge.read_text(encoding="utf-8"))
        print(f"  judge experiment: results={list(j['results'])} not_exercised={j['not_exercised']}")
    print(f"\n{GREY}All data is synthetic. Agent proposals are SCRIPTED (deterministic harness), not model behaviour. "
          f"Semantic models are SIMULATED unless Foundry is configured.{RESET}")


def main() -> None:
    asyncio.run(demo())
