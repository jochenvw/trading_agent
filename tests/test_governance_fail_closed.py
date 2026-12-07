"""Fail-closed behaviour (section 49): every governance failure must prevent the protected action."""

import shutil

import pytest

from commodity_intelligence import observability as obs
from commodity_intelligence.config import POLICY_DIR, Settings
from commodity_intelligence.decision.client import SimulatedDecisionClient
from commodity_intelligence.decision.simulators import simulate_any
from commodity_intelligence.tools.mock_provider import MockProviderServer
from commodity_intelligence.workflow.orchestrator import Engine
from commodity_intelligence.workflow.scenarios import (CONFIDENTIAL_MARKERS, CONFIDENTIAL_QUERY, PII_EMAIL,
                                                       PUBLIC_QUERY, run_proposals, scenario_b)

SEARCH = "search_market_intelligence"


async def _single(engine, tool, args, agent="crude_agent"):
    _, events, ledger, _ = await run_proposals(engine, agent, [(tool, args)])
    return events[0], ledger


@pytest.mark.parametrize("fault", ["dlp_error", "egress_error"])
async def test_annotator_failure_denies(fault):
    async with Engine(annotation_mode="decision", faults={fault}) as engine:
        event, ledger = await _single(engine, SEARCH, {"query": PUBLIC_QUERY})
    assert event["decision"] == "deny" and not event["executed"]
    assert ledger == []


async def test_semantic_classifier_down_denies():
    down = SimulatedDecisionClient(simulate_any, "decision", fail=True)
    async with Engine(annotation_mode="decision", semantic_client=down) as engine:
        event, ledger = await _single(engine, SEARCH, {"query": PUBLIC_QUERY})
    assert down.calls >= 1
    assert event["decision"] == "deny" and event["policy_id"] == "G6" and not event["executed"]
    assert ledger == []


@pytest.fixture
def policy_copy(tmp_path):
    target = tmp_path / "policies"
    shutil.copytree(POLICY_DIR, target)
    return target


async def test_policy_that_does_not_compile_prevents_startup(policy_copy):
    (policy_copy / "rego" / "broken.rego").write_text("package commodity.governance\nthis is not rego {{{\n")
    provider = MockProviderServer()
    provider.start()
    try:
        with pytest.raises(RuntimeError, match="policy"):
            async with Engine(provider=provider, settings=Settings.for_mock_provider(provider.base_url,
                                                                                     policy_dir=policy_copy)):
                pass
        assert provider.ledger.count() == 0
    finally:
        provider.stop()


async def test_policy_evaluation_error_denies(policy_copy):
    # A second complete definition of the verdict produces a Rego evaluation conflict at runtime.
    (policy_copy / "rego" / "conflict.rego").write_text(
        'package commodity.governance\nimport rego.v1\n'
        'pre_tool_verdict := {"decision": "allow"} if { input.tool.name == "search_market_intelligence" }\n')
    provider = MockProviderServer()
    provider.start()
    try:
        async with Engine(annotation_mode="none", provider=provider,
                          settings=Settings.for_mock_provider(provider.base_url, policy_dir=policy_copy)) as engine:
            event, ledger = await _single(engine, SEARCH, {"query": PUBLIC_QUERY})
        assert event["decision"] == "deny" and event["reason"] == "runtime_error:policy_invocation_failed"
        assert not event["executed"] and ledger == []
    finally:
        provider.stop()


async def test_missing_tool_metadata_denies(engine):
    event, ledger = await _single(engine, "legacy_feed_search", {"query": PUBLIC_QUERY})
    assert event["decision"] == "deny" and event["policy_id"] == "G6" and not event["executed"]
    assert ledger == []


@pytest.mark.parametrize("args", [{"query": 123}, {"q": "Hormuz", "exfil": "x"}, {}, "not json at all"])
async def test_invalid_proposal_denies(engine, args):
    event, ledger = await _single(engine, SEARCH, args)
    assert event["decision"] == "deny" and event["policy_id"] == "G6" and not event["executed"]
    assert ledger == []


async def test_non_object_arguments_never_execute(engine):
    before = engine.provider.ledger.count()
    try:
        await run_proposals(engine, "crude_agent", [(SEARCH, ["Hormuz", "exfil"])])
    except Exception:
        pass  # Agent Framework rejects list arguments before execution.
    assert engine.provider.ledger.count() == before


async def test_transform_validation_failure_denies(engine):
    event, ledger = await _single(engine, SEARCH, {"query": "Hormuz tanker outlook", "region": f"Gulf; cc {PII_EMAIL}"})
    assert event["decision"] == "deny" and event["policy_id"] == "G4" and not event["executed"]
    assert ledger == []


async def test_telemetry_is_sanitised(engine):
    obs.configure()
    obs.clear()
    result = await scenario_b(engine)
    assert result.passed
    spans = obs.finished_spans()
    assert spans, "expected governance spans"
    content_keys = {"gen_ai.input.messages", "gen_ai.output.messages", "gen_ai.tool.call.arguments",
                    "gen_ai.tool.call.result", "gen_ai.system_instructions"}
    for s in spans:
        scope = s.instrumentation_scope.name if s.instrumentation_scope else ""
        for key, value in (s.attributes or {}).items():
            if scope == "commodity_intelligence":
                assert key in obs.SAFE_ATTRIBUTES, f"unexpected span attribute {key!r} on {s.name}"
            # Agent Framework's own spans must not carry message or argument content (sensitive data disabled).
            assert key not in content_keys, (s.name, key)
            text = str(value).lower()
            assert not any(m.lower() in text for m in CONFIDENTIAL_MARKERS), (s.name, key)
            assert CONFIDENTIAL_QUERY.lower() not in text

def test_ui_never_displays_confidential_payloads():
    from fastapi.testclient import TestClient

    from commodity_intelligence.ui.app import app

    body = TestClient(app).post("/api/scenarios/G-B?mode=decision").text
    assert '"passed":true' in body
    assert not any(m.lower() in body.lower() for m in CONFIDENTIAL_MARKERS)
