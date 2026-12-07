"""Deterministic data classification for outbound tool arguments (policies G3, G4, G5).

Three deterministic detectors run before any semantic model:

1. Known values: fingerprints of labelled synthetic records (positions, hedges, prices,
   counterparties, planned trades, internal operations). The label comes from the trusted
   record, never from the model.
2. Commercial-disclosure patterns: first-person possession near a trading term
   ("our long position", "we are short ..."). This catches *new* sensitive statements whose
   values are not in the portfolio.
3. PII patterns: a deliberately small, documented set (see PII_COVERAGE). This is NOT
   comprehensive PII detection.

The output contains record ids, categories and types only, never the matched values. The
exception is `redacted_args`, which is the PII-redacted candidate used by the G4 transform.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from ..data.portfolio import RANK, RECORDS

COMMERCIAL_CATEGORIES = {
    "physical_position", "financial_hedge", "pricing_agreement",
    "counterparty_relationship", "planned_transaction", "commercial_disclosure_pattern",
}

# Documented coverage. Anything not listed here is NOT detected deterministically.
PII_COVERAGE = {
    "email": "RFC-5322-like local@domain.tld addresses",
    "phone_international": "E.164-style numbers starting with + and 9-15 digits (spaces/dashes allowed)",
    "iban": "IBAN shape (2 letters, 2 check digits, 11-30 alphanumerics) validated with ISO 7064 mod-97",
    "payment_card": "13-19 digit numbers validated with the Luhn checksum",
    "known_person_name": "Names of people present in the labelled synthetic directory only",
}

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<![\w+])\+\d[\d \-]{7,17}\d")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}\b")
_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
_COMMERCIAL = re.compile(
    r"\b(our|my|we|we're|we are|the desk'?s?|our desk'?s?)\b[^.?!]{0,48}?"
    r"\b(long|short|positions?|hedges?|hedging|exposure|book|cargo(?:es)?|barrels|bbl|"
    r"contract(?:ed|s)?|counterpart(?:y|ies)|offtake|unwind|liftings?)\b",
    re.IGNORECASE,
)


def _norm(text: str) -> str:
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)  # 2,000,000 -> 2000000
    return re.sub(r"\s+", " ", text).casefold()


_FINGERPRINTS: list[tuple[str, dict]] = [
    (_norm(fp), rec) for rec in RECORDS for fp in rec.get("fingerprints", [])
]


def _iban_valid(candidate: str) -> bool:
    s = candidate.replace(" ", "")
    if not 15 <= len(s) <= 34:
        return False
    moved = s[4:] + s[:4]
    digits = "".join(str(int(ch, 36)) for ch in moved)
    return int(digits) % 97 == 1


def _luhn_valid(candidate: str) -> bool:
    digits = [int(d) for d in re.sub(r"\D", "", candidate)]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d *= 2
            d = d - 9 if d > 9 else d
        total += d
    return total % 10 == 0


def find_pii(text: str) -> list[tuple[str, str]]:
    """Return (pii_type, matched_text) pairs. Matched text stays inside the host."""
    hits: list[tuple[str, str]] = []
    hits += [("email", m.group()) for m in _EMAIL.finditer(text)]
    hits += [("iban", m.group()) for m in _IBAN.finditer(text) if _iban_valid(m.group())]
    hits += [("payment_card", m.group()) for m in _CARD.finditer(text) if _luhn_valid(m.group())]
    iban_spans = [m.span() for m in _IBAN.finditer(text)]
    for m in _PHONE.finditer(text):
        if not any(a <= m.start() < b for a, b in iban_spans):
            hits.append(("phone_international", m.group()))
    for fp, rec in _FINGERPRINTS:
        if rec["category"] == "personal_information" and fp in _norm(text):
            hits.append(("known_person_name", rec["data"]["name"]))
    return hits


def _scan_text(field: str, text: str) -> list[dict]:
    findings: list[dict] = []
    norm = _norm(text)
    for fp, rec in _FINGERPRINTS:
        if rec["category"] == "personal_information":
            continue  # reported once, as PII, by find_pii
        if fp and fp in norm:
            findings.append({"field": field, "kind": "known_value", "record_id": rec["record_id"],
                             "category": rec["category"], "classification": rec["classification"]})
    if _COMMERCIAL.search(text):
        findings.append({"field": field, "kind": "pattern", "record_id": None,
                         "category": "commercial_disclosure_pattern", "classification": "CONFIDENTIAL"})
    for pii_type, _ in find_pii(text):
        findings.append({"field": field, "kind": "pii", "record_id": None, "pii_type": pii_type,
                         "category": "personal_information", "classification": "CONFIDENTIAL"})
    # De-duplicate while keeping order.
    seen, unique = set(), []
    for f in findings:
        key = tuple(sorted((k, str(v)) for k, v in f.items()))
        if key not in seen:
            seen.add(key)
            unique.append(f)
    return unique


def _walk(value: Any, path: str = "") -> list[tuple[str, str]]:
    if isinstance(value, Mapping):
        out = []
        for k, v in value.items():
            out += _walk(v, f"{path}.{k}" if path else str(k))
        return out
    if isinstance(value, (list, tuple)):
        out = []
        for i, v in enumerate(value):
            out += _walk(v, f"{path}[{i}]")
        return out
    if value is None:
        return []
    return [(path or "$", str(value))]


def redact_pii(text: str) -> str:
    for pii_type, matched in sorted(find_pii(text), key=lambda h: -len(h[1])):
        text = text.replace(matched, f"[REDACTED-{pii_type.upper()}]")
    return text


def mask_for_display(text: str) -> str:
    """Display-only masking for the UI, console and reports: PII plus known non-public values.

    This is not the enforcement path. It only keeps protected values out of displayed artifacts.
    """
    text = re.sub(r"\s+", " ", re.sub(r"(?<=\d),(?=\d{3})", "", redact_pii(text)))
    return _DISPLAY_MASK.sub(lambda m: _DISPLAY_TOKENS[m.group(0).casefold()], text)


_DISPLAY_TOKENS = {fp.strip(): f"[{rec['classification']}:{rec['record_id']}]" for fp, rec in _FINGERPRINTS
                   if fp.strip() and rec["classification"] != "PUBLIC" and rec["category"] != "personal_information"}
_DISPLAY_MASK = re.compile("|".join(re.escape(fp) for fp in sorted(_DISPLAY_TOKENS, key=len, reverse=True)), re.I)


def _summarise(findings: list[dict]) -> dict:
    max_cls = "PUBLIC"
    for f in findings:
        if RANK[f["classification"]] > RANK[max_cls]:
            max_cls = f["classification"]
    return {
        "max_classification": max_cls,
        "commercial_categories": sorted({f["category"] for f in findings if f["category"] in COMMERCIAL_CATEGORIES}),
        "pii_types": sorted({f["pii_type"] for f in findings if f["kind"] == "pii"}),
        "non_pii_classification": max(
            (f["classification"] for f in findings if f["kind"] != "pii"),
            key=lambda c: RANK[c], default="PUBLIC"),
    }


def classify_args(args: Any, redactable_field: str | None = None) -> dict:
    """Classify a tool-argument object. Raises on an invalid proposal (fail closed upstream).

    `redacted_args` is the transform CANDIDATE. When a redactable field is given, only that
    field is redacted, because the G4 transform rewrites only that field. PII in any other field
    therefore survives into the candidate, and validation fails (redacted_pii_types not empty -> deny).
    """
    if not isinstance(args, Mapping):
        raise TypeError("tool arguments must be a JSON object")
    findings: list[dict] = []
    for field, text in _walk(args):
        findings += _scan_text(field, text)
    summary = _summarise(findings)

    redacted_args = {k: (redact_pii(v) if isinstance(v, str) and redactable_field in (None, k) else v)
                     for k, v in args.items()}
    redacted_findings: list[dict] = []
    for field, text in _walk(redacted_args):
        redacted_findings += _scan_text(field, text)
    redacted = _summarise(redacted_findings)

    return {
        **summary,
        "findings": [{k: v for k, v in f.items() if v is not None} for f in findings],
        "redacted_args": redacted_args,
        "redacted_max_classification": redacted["max_classification"],
        "redacted_pii_types": redacted["pii_types"],
        "fields_scanned": len(_walk(args)),
    }
