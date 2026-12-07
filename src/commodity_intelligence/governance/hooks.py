"""Install runtime governance on an Agent Framework agent through Agent Hooks.

Usage (visible in every agent definition):

    Agent(client=..., name="crude_agent", tools=[...], middleware=[governance_hooks(runtime)])

Agent Hooks is EXPERIMENTAL in agent-framework-core 1.26 (it emits ExperimentalWarning).
"""

from __future__ import annotations

import warnings

from agent_framework import create_agent_hooks_middleware

from .agt_integration import GovernanceRuntime


def governance_hooks(runtime: GovernanceRuntime):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return create_agent_hooks_middleware({"agt_acs": runtime.interceptor}, record_sink=runtime.record_sink)
