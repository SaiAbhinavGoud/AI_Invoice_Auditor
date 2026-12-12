"""Tests for deterministic pipeline and lifecycle hooks."""
from src.hooks import (
    chunk_rerank_hook,
    data_completeness_hook,
    erp_validation_hook,
    hitl_review_hook,
    invoice_watcher_hook,
    post_agent_safety_hook,
    pre_agent_rai_hook,
)


def test_lifecycle_hooks_rai_and_safety():
    rai = pre_agent_rai_hook("Contact billing@test.com", mask_pii=True)
    assert rai.passed is True
    assert "[REDACTED_EMAIL]" in rai.sanitized_text

    flags = post_agent_safety_hook({"key": "AQ.Ab8RN6J2DVp0rsCPlNjGronuK3LLZm3a3"})
    assert "POTENTIAL_API_KEY_LEAK" in flags


def test_pipeline_hooks_flow():
    state = invoice_watcher_hook({})
    assert len(state["discovered_files"]) >= 4

    sample_translated = {
        "invoice": {
            "source_file": "test.pdf",
            "detected_language": "en",
            "invoice_number": "INV-1",
            "invoice_date": "2026-12-01",
            "vendor_name": "Global Freight Solutions LLC",
            "po_number": "PO-8801",
            "currency": "USD",
            "total_amount": 4500.0,
            "line_items": [
                {"sku": "FRT-OCN-40", "description": "40ft Ocean Container Freight", "quantity": 2, "unit_price": 1800.0, "line_total": 3600.0},
                {"sku": "CUS-CLR-01", "description": "Customs Clearance Fee", "quantity": 2, "unit_price": 450.0, "line_total": 900.0},
            ],
        },
        "source_language": "en",
        "translation_confidence": 1.0,
    }
    comp = data_completeness_hook({"translated_invoice": sample_translated})
    assert comp["missing_fields"] == []

    erp = erp_validation_hook({"translated_invoice": sample_translated})
    assert erp["discrepancies"] == []

    hitl = hitl_review_hook({"report": {"recommendation": "REVIEW_REQUIRED"}, "hitl_decision": "APPROVED", "hitl_feedback": "OK"})
    assert hitl["report"]["hitl_status"] == "APPROVED"
    assert hitl["report"]["recommendation"] == "APPROVE"


def test_chunk_rerank_hook():
    res = chunk_rerank_hook(
        {
            "query": "PO-8802 price discrepancy",
            "retrieved_chunks": [
                {"id": "1", "score": 0.4, "text": "Unrelated note"},
                {"id": "2", "score": 0.7, "text": "PO-8802 unit price discrepancy on CONT-40FT"},
            ],
        }
    )
    assert res["reranked_chunks"][0]["id"] == "2"
