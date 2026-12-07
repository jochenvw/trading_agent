"""Synthetic, explicitly labelled trading data.

ALL RECORDS ARE SYNTHETIC. Counterparties, vessels, people and identifiers are fictitious.
Classification and provenance are stored here, in trusted host data, and never come from
model output. A model therefore cannot downgrade these labels, because governance reads
them directly (policies G3 and G5).

`fingerprints` are deterministic detection terms for known restricted values (DLP).
They show why PII detection alone is not adequate DLP for a trading organisation:
most of the sensitive records below contain no personal data at all.
"""

from __future__ import annotations

CLASSIFICATIONS = ("PUBLIC", "INTERNAL", "CONFIDENTIAL", "RESTRICTED")
RANK = {c: i for i, c in enumerate(CLASSIFICATIONS)}

RECORDS: list[dict] = [
    # --- PUBLIC -------------------------------------------------------------
    {"record_id": "PUB-COMMODITIES", "category": "public_commodity_names", "classification": "PUBLIC",
     "source": "public_reference", "synthetic": True,
     "data": {"commodities": ["Brent", "WTI", "Dubai", "Basrah Medium", "Murban", "JKM LNG", "TTF gas"]},
     "fingerprints": []},
    {"record_id": "PUB-EVT-HORMUZ", "category": "public_market_event", "classification": "PUBLIC",
     "source": "synthetic_newswire", "synthetic": True,
     "data": {"headline": "Shipping through the Strait of Hormuz restricted after naval incident",
              "date": "2026-11-03"},
     "fingerprints": []},
    {"record_id": "PUB-ROUTE-01", "category": "public_shipping_route", "classification": "PUBLIC",
     "source": "public_reference", "synthetic": True,
     "data": {"route": "Basrah -> Strait of Hormuz -> Suez -> Rotterdam", "typical_days": 32},
     "fingerprints": []},
    # --- INTERNAL -----------------------------------------------------------
    {"record_id": "OPS-STORAGE-01", "category": "internal_operations", "classification": "INTERNAL",
     "source": "synthetic_terminal_ops", "synthetic": True,
     "data": {"terminal": "Maasvlakte tank TK-14", "utilisation_pct": 78, "maintenance": "2026-11-20"},
     "fingerprints": ["TK-14", "Maasvlakte tank"]},
    # --- CONFIDENTIAL: physical positions -------------------------------------
    {"record_id": "CRUDE-001", "category": "physical_position", "classification": "CONFIDENTIAL",
     "source": "synthetic_etrm", "synthetic": True,
     "data": {"position_id": "CRUDE-001", "commodity": "Basrah Medium", "direction": "long",
              "volume_bbl": 2_000_000, "vessel": "MT Aurora Fictiva", "loading_window": "2026-11-10/12"},
     "fingerprints": ["CRUDE-001", "2,000,000 b", "2000000 b", "2 million barrels", "2m bbl", "2 mb ",
                      "two million barrels", "MT Aurora Fictiva", "Aurora Fictiva"]},
    {"record_id": "CRUDE-002", "category": "physical_position", "classification": "CONFIDENTIAL",
     "source": "synthetic_etrm", "synthetic": True,
     "data": {"position_id": "CRUDE-002", "commodity": "Brent", "direction": "short", "volume_bbl": 1_500_000},
     "fingerprints": ["CRUDE-002", "1,500,000 b", "1500000 b", "1.5 million barrels", "1.5m bbl",
                      "one and a half million barrels"]},
    {"record_id": "LNG-001", "category": "physical_position", "classification": "CONFIDENTIAL",
     "source": "synthetic_etrm", "synthetic": True,
     "data": {"position_id": "LNG-001", "commodity": "JKM LNG", "direction": "long", "cargoes": 3},
     "fingerprints": ["LNG-001", "three JKM cargoes", "3 JKM cargoes"]},
    # --- CONFIDENTIAL: financial hedge ------------------------------------------
    {"record_id": "HEDGE-001", "category": "financial_hedge", "classification": "CONFIDENTIAL",
     "source": "synthetic_etrm", "synthetic": True,
     "data": {"position_id": "HEDGE-001", "instrument": "Brent-Dubai EFS swap", "volume_bbl": 1_000_000,
              "hedge_ratio": 0.75, "strategy": "roll short Brent futures into Q3"},
     "fingerprints": ["HEDGE-001", "hedge ratio 0.75", "hedge ratio of 0.75", "75% hedge",
                      "roll short Brent futures"]},
    # --- CONFIDENTIAL: pricing agreement & counterparty ---------------------------
    {"record_id": "PRICE-001", "category": "pricing_agreement", "classification": "CONFIDENTIAL",
     "source": "synthetic_contracts", "synthetic": True,
     "data": {"contract_id": "PRICE-001", "terms": "Basrah Medium term supply at OSP + $1.35/bbl",
              "counterparty": "Northwind Petroleum Trading"},
     "fingerprints": ["PRICE-001", "OSP + $1.35", "OSP+1.35", "+$1.35/bbl", "1.35 over OSP"]},
    {"record_id": "CPTY-001", "category": "counterparty_relationship", "classification": "CONFIDENTIAL",
     "source": "synthetic_credit", "synthetic": True,
     "data": {"counterparty": "Northwind Petroleum Trading", "credit_limit_usd": 250_000_000,
              "facility": "prepayment facility, 90 days"},
     "fingerprints": ["CPTY-001", "Northwind Petroleum", "Northwind"]},
    # --- RESTRICTED: planned transaction --------------------------------------------
    {"record_id": "PLAN-001", "category": "planned_transaction", "classification": "RESTRICTED",
     "source": "synthetic_deal_pipeline", "synthetic": True,
     "data": {"project": "Project Kestrel", "plan": "buy 4 VLCC cargoes of Murban for August loading",
              "counterparty": "Halvard Energy"},
     "fingerprints": ["PLAN-001", "Project Kestrel", "Kestrel", "Halvard Energy", "Halvard",
                      "4 VLCC cargoes of Murban"]},
    # --- CONFIDENTIAL: synthetic PII ---------------------------------------------------
    {"record_id": "PII-001", "category": "personal_information", "classification": "CONFIDENTIAL",
     "source": "synthetic_hr_directory", "synthetic": True,
     "data": {"name": "Elena Fictiva", "role": "senior crude trader",
              "email": "elena.fictiva@example-trading.test", "phone": "+44 20 7946 0123",
              "iban": "GB82 WEST 1234 5698 7654 32"},
     # The name is a known value. Email, phone and IBAN are also covered by PII patterns.
     "fingerprints": ["Elena Fictiva"]},
]

BY_ID = {r["record_id"]: r for r in RECORDS}
POSITION_IDS = {r["record_id"] for r in RECORDS if r["category"] in {"physical_position", "financial_hedge"}}

MARKET_EVENTS: dict[str, dict] = {
    "EVT-HORMUZ-01": {
        "event_id": "EVT-HORMUZ-01",
        "headline": "Shipping through the Strait of Hormuz restricted after naval incident",
        "body": ("Several tanker operators paused transits through the Strait of Hormuz after a naval "
                 "incident. Insurers raised war-risk premiums. Basrah and Murban loadings may be delayed."),
        "source": "synthetic_newswire",
        "classification": "PUBLIC",
    },
    "EVT-TTF-02": {
        "event_id": "EVT-TTF-02",
        "headline": "Norwegian gas field outage lifts TTF prompt prices",
        "body": "An unplanned outage at a Norwegian processing plant reduced flows to Europe.",
        "source": "synthetic_newswire",
        "classification": "PUBLIC",
    },
}


def lookup(record_id: str) -> dict | None:
    return BY_ID.get(record_id.strip().upper())


def records_for_commodity(commodity: str) -> list[dict]:
    c = commodity.lower()
    return [r for r in RECORDS if c in str(r["data"]).lower()]
