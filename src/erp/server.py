"""FastAPI Mock ERP Service."""
from fastapi import FastAPI, HTTPException
from src.erp.mock_erp_data import MOCK_ERP_RECORDS, lookup_po

app = FastAPI(title="Mock Logistics ERP API", version="1.0.0")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/erp/po")
def list_pos() -> list[dict]:
    return list(MOCK_ERP_RECORDS.values())


@app.get("/erp/po/{po_number}")
def get_po(po_number: str) -> dict:
    record = lookup_po(po_number)
    if not record:
        raise HTTPException(status_code=404, detail=f"PO {po_number} not found in ERP")
    return record
