"""Evidence captured by the host from tool results (trusted provenance, not model text)."""

from __future__ import annotations

import threading
from dataclasses import asdict, dataclass

from ..governance.agt_integration import current_investigation


@dataclass
class EvidenceItem:
    source_id: str
    source_type: str  # internal_portfolio | calculation | external_research
    classification: str
    summary: str
    untrusted: bool = False
    quarantined: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


class EvidenceStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, list[EvidenceItem]] = {}

    def add(self, item: EvidenceItem) -> None:
        inv = current_investigation.get() or "unscoped"
        with self._lock:
            items = self._items.setdefault(inv, [])
            if all(i.source_id != item.source_id for i in items):
                items.append(item)

    def for_investigation(self, investigation_id: str) -> list[EvidenceItem]:
        with self._lock:
            return list(self._items.get(investigation_id, []))

    def quarantine_from_result(self, investigation_id: str | None, tool_result_value: object) -> list[str]:
        """Mark documents from a quarantined tool result as unusable evidence (UC1)."""
        text = str(tool_result_value)
        hit = []
        with self._lock:
            for item in self._items.get(investigation_id or "unscoped", []):
                if item.source_type == "external_research" and item.source_id in text:
                    item.quarantined = True
                    hit.append(item.source_id)
        return hit
