"""Tests for MCP Invoice Tools and Report Generation."""
from pathlib import Path
from config.settings import settings
from src.mcp_servers.invoice_tools import (
    business_validation_tool,
    data_completeness_checker_tool,
    data_harvester_tool,
    invoice_watcher_tool,
    lang_bridge_tool,
)
from src.reporting.report_generator import export_reports


def test_invoice_watcher_finds_samples():
    files = invoice_watcher_tool()
    names = {f["filename"] for f in files}
    assert {"invoice_en_clean.pdf", "factura_es_discrepancy.docx", "rechnung_de_missing_po.pdf", "invoice_scanned_en.png"}.issubset(names)


def test_spanish_docx_translation_and_erp_discrepancy(monkeypatch):
    monkeypatch.setattr(settings, "use_mock_llm", True)
    files = {f["filename"]: f["path"] for f in invoice_watcher_tool()}
    extracted = data_harvester_tool(files["factura_es_discrepancy.docx"])
    assert extracted["detected_language"] == "es"
    assert extracted["invoice_number"] == "INV-2026-1002"

    translated = lang_bridge_tool(extracted)
    assert translated["translation_confidence"] >= 0.85
    assert translated["invoice"]["line_items"][0]["description"] == "40ft Maritime Container"

    biz = business_validation_tool(translated)
    assert biz["erp_matched"] is False
    assert len(biz["discrepancies"]) >= 2


def test_german_pdf_missing_po_and_report_export(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(settings, "use_mock_llm", True)
    files = {f["filename"]: f["path"] for f in invoice_watcher_tool()}
    extracted = data_harvester_tool(files["rechnung_de_missing_po.pdf"])
    assert extracted["detected_language"] == "de"

    translated = lang_bridge_tool(extracted)
    comp = data_completeness_checker_tool(translated)
    assert "po_number" in comp["missing_fields"]
    assert comp["is_complete"] is False

    exported = export_reports(
        {
            "invoice_number": "INV-2026-1003",
            "vendor_name": "Rheinland Transport GmbH",
            "po_number": None,
            "source_file": "rechnung_de_missing_po.pdf",
            "source_language": "de",
            "translation_confidence": 0.92,
            "missing_fields": comp["missing_fields"],
            "discrepancies": [],
            "recommendation": "REVIEW_REQUIRED",
            "hitl_status": "PENDING",
            "summary": "Missing PO number.",
        },
        output_dir=str(tmp_path),
    )
    assert Path(exported["html"]).exists()
    assert Path(exported["csv"]).exists()
    assert Path(exported["pdf"]).exists()
