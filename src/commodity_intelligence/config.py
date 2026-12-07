"""Trusted host configuration.

Everything here is owned by the application, never by a model. Destinations are
resolved from this configuration, not from agent-generated text (policy G2).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
POLICY_DIR = REPO_ROOT / "policies"
DATA_DIR = REPO_ROOT / "data"
REPORTS_DIR = REPO_ROOT / "reports"


@dataclass(frozen=True)
class FoundrySettings:
    """Optional live Foundry configuration. Absent values mean 'not configured'."""

    endpoint: str | None = field(default_factory=lambda: os.getenv("FOUNDRY_RESOURCE_ENDPOINT"))
    decision_deployment: str | None = field(default_factory=lambda: os.getenv("FOUNDRY_DECISION_DEPLOYMENT"))
    judge_deployment: str | None = field(default_factory=lambda: os.getenv("FOUNDRY_DECISION_JUDGE_DEPLOYMENT"))
    chat_deployment: str | None = field(default_factory=lambda: os.getenv("FOUNDRY_CHAT_DEPLOYMENT"))
    api_key: str | None = field(default_factory=lambda: os.getenv("FOUNDRY_API_KEY"), repr=False)
    # USD per 1M input tokens, used only for cost accounting of live calls.
    decision_price_per_m_input: float = float(os.getenv("DECISION_PRICE_PER_M_INPUT", "0"))
    chat_price_per_m_input: float = float(os.getenv("CHAT_PRICE_PER_M_INPUT", "0"))
    chat_price_per_m_output: float = float(os.getenv("CHAT_PRICE_PER_M_OUTPUT", "0"))

    @property
    def decision_configured(self) -> bool:
        return bool(self.endpoint and self.decision_deployment)

    @property
    def chat_configured(self) -> bool:
        return bool(self.endpoint and self.chat_deployment)


@dataclass(frozen=True)
class Settings:
    """Host-owned runtime settings."""

    # Logical destination id -> base URL. Only the host maps ids to network origins.
    destinations: dict[str, str] = field(default_factory=dict)
    policy_dir: Path = POLICY_DIR
    manifest_name: str = "governance_manifest.yaml"
    # Semantic thresholds live in the Rego policy (policies/rego), not here.
    research_iterations: int = 1
    foundry: FoundrySettings = field(default_factory=FoundrySettings)

    @property
    def manifest_path(self) -> Path:
        return (self.policy_dir / self.manifest_name).resolve()

    @staticmethod
    def for_mock_provider(base_url: str, **kw) -> "Settings":
        return Settings(destinations={"market_intel_mock": base_url.rstrip("/")}, **kw)
