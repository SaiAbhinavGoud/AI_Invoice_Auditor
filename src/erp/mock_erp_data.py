"""Mock Enterprise Resource Planning (ERP) purchase order & vendor dataset."""
from __future__ import annotations

from typing import Any, Optional

MOCK_ERP_RECORDS: dict[str, dict[str, Any]] = {
    "PO-8801": {
        "po_number": "PO-8801",
        "vendor_name": "Global Freight Solutions LLC",
        "currency": "USD",
        "expected_total": 4500.00,
        "line_items": [
            {"sku": "FRT-OCN-40", "description": "40ft Ocean Container Freight", "quantity": 2, "unit_price": 1800.00, "line_total": 3600.00},
            {"sku": "CUS-CLR-01", "description": "Customs Clearance Fee", "quantity": 2, "unit_price": 450.00, "line_total": 900.00},
        ],
    },
    "PO-8802": {
        "po_number": "PO-8802",
        "vendor_name": "Logistica Iberica S.A.",
        "currency": "EUR",
        "expected_total": 3250.00,
        "line_items": [
            {"sku": "CONT-40FT", "description": "40ft Maritime Container", "quantity": 1, "unit_price": 2400.00, "line_total": 2400.00},
            {"sku": "INS-CRG-02", "description": "International Cargo Insurance", "quantity": 1, "unit_price": 500.00, "line_total": 500.00},
            {"sku": "CUS-ESP-03", "description": "Customs Dispatch", "quantity": 1, "unit_price": 350.00, "line_total": 350.00},
        ],
    },
    "PO-8803": {
        "po_number": "PO-8803",
        "vendor_name": "Rheinland Transport GmbH",
        "currency": "EUR",
        "expected_total": 2100.00,
        "line_items": [
            {"sku": "TRK-DE-10", "description": "Truck Freight Stuttgart-Hamburg", "quantity": 3, "unit_price": 550.00, "line_total": 1650.00},
            {"sku": "WH-PAL-05", "description": "Pallet Warehousing", "quantity": 15, "unit_price": 30.00, "line_total": 450.00},
        ],
    },
    "PO-8804": {
        "po_number": "PO-8804",
        "vendor_name": "Pacific Rim Cargo Ltd",
        "currency": "USD",
        "expected_total": 1950.00,
        "line_items": [
            {"sku": "AIR-EXP-01", "description": "Express Air Freight", "quantity": 1, "unit_price": 1600.00, "line_total": 1600.00},
            {"sku": "HDL-TER-02", "description": "Terminal Handling Charge", "quantity": 1, "unit_price": 350.00, "line_total": 350.00},
        ],
    },
}


def lookup_po(po_number: str) -> Optional[dict[str, Any]]:
    """Returns ERP record for a given PO number."""
    return MOCK_ERP_RECORDS.get(po_number.strip().upper())
