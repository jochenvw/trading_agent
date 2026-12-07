"""Read-only view of the trusted tool and destination registry (policies/tool_registry.yaml).

The same file is merged into the ACS manifest through `extends`, so the policy engine and the
host read the same metadata. Nothing in this module can be changed by a model.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from types import MappingProxyType

import yaml

from ..config import POLICY_DIR

REQUIRED_FIELDS = ("trust_boundary", "operation", "destination", "approved_destinations",
                   "permitted_agents", "permitted_classifications", "requires_approval")


@lru_cache(maxsize=4)
def load_registry(path: Path = POLICY_DIR / "tool_registry.yaml") -> MappingProxyType:
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return MappingProxyType({name: MappingProxyType(dict(entry)) for name, entry in doc["tools"].items()})


def get_tool(name: str) -> MappingProxyType | None:
    return load_registry().get(name)


def missing_fields(name: str) -> list[str]:
    entry = get_tool(name) or {}
    return [f for f in REQUIRED_FIELDS if f not in entry]
