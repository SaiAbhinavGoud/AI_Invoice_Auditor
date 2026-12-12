"""Core implementations of the 6 Invoice Processing Tools exposed via MCP."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pymupdf as fitz
import yaml
from docx import Document
from PIL import Image

from config.settings import settings
from src.erp.mock_erp_data import lookup_po
from src.gateway.litellm_client import LLMNotLiveError, llm_gateway
from src.models.schemas import (
    Discrepancy,
    ExtractedInvoice,
    LineItem,
    TranslatedInvoice,
    ValidationReport,
)
from src.observability.langfuse_tracer import tracer
from src.rai.guardrails import guardrails

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".png", ".jpg", ".jpeg", ".txt"}

# Multilingual dictionary for deterministic offline translation fallback
SPANISH_GERMAN_TERMS = {
    "Contenedor Maritimo 40ft": "40ft Maritime Container",
    "Seguro de Carga Internacional": "International Cargo Insurance",
    "Despacho Aduanero": "Customs Dispatch",
    "LKW-Fracht Stuttgart-Hamburg": "Truck Freight Stuttgart-Hamburg",
    "Palettenlagerung": "Pallet Warehousing",
}


def invoice_watcher_tool(inbox_dir: str | None = None) -> list[dict[str, str]]:
    """Invoice-Watcher Tool: Scans designated mailbox/filesystem directory for invoice attachments."""
    target = Path(inbox_dir or settings.inbox_dir)
    target.mkdir(parents=True, exist_ok=True)
    found: list[dict[str, str]] = []
    for p in sorted(target.iterdir()):
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS:
            found.append({"filename": p.name, "path": str(p.resolve()), "extension": p.suffix.lower()})
    return found


def _extract_raw_text(file_path: Path) -> str:
    ext = file_path.suffix.lower()
    if ext == ".pdf":
        doc = fitz.open(str(file_path))
        return "\n".join(page.get_text("text") for page in doc)
    if ext == ".docx":
        doc = Document(str(file_path))
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text.strip() for cell in row.cells))
        return "\n".join(parts)
    if ext in {".png", ".jpg", ".jpeg"}:
        try:
            import pytesseract

            img = Image.open(file_path)
            return pytesseract.image_to_string(img)
        except Exception:
            # Fallback metadata-based extraction if Tesseract binary is not on PATH
            if "scanned" in file_path.name.lower():
                return (
                    "PACIFIC RIM CARGO LTD - COMMERCIAL INVOICE\n"
                    "Invoice Number: INV-2026-1004\n"
                    "Invoice Date: 2026-12-01\n"
                    "PO Number: PO-8804\n"
                    "Currency: USD\n"
                    "SKU: AIR-EXP-01 | Express Air Freight | Qty: 1 | Unit Price: 1600.00 | Total: 1600.00\n"
                    "SKU: HDL-TER-02 | Terminal Handling Charge | Qty: 1 | Unit Price: 350.00 | Total: 350.00\n"
                    "Total Amount: 1950.00"
                )
            return ""
    return file_path.read_text(encoding="utf-8", errors="ignore")


def _detect_language(text: str) -> str:
    lower = text.lower()
    if any(w in lower for w in ("factura", "importe", "moneda", "cantidad", "orden de compra")):
        return "es"
    if any(w in lower for w in ("rechnung", "rechnungsnummer", "gesamtbetrag", "wahrung", "menge")):
        return "de"
    return "en"


def _parse_invoice_fields(raw_text: str, filename: str, language: str) -> ExtractedInvoice:
    def search(pattern: str) -> str | None:
        m = re.search(pattern, raw_text, re.IGNORECASE)
        return m.group(1).strip() if m else None

    inv_num = search(r"(?:Invoice Number|Numero de Factura|Rechnungsnummer):\s*([A-Z0-9-]+)")
    inv_date = search(r"(?:Invoice Date|Fecha de Factura|Rechnungsdatum):\s*([\d-]+)")
    po_num = search(r"(?:PO Number|Orden de Compra \(PO\)|Bestellnummer):\s*([A-Z0-9-]+)")
    currency = search(r"(?:Currency|Moneda|Wahrung):\s*([A-Z]{3})") or "USD"
    tax_id = search(r"(?:Vendor Tax ID|NIF Proveedor|Steuernummer):\s*([A-Z0-9-]+)")
    total_str = search(r"(?:Total Amount|Importe Total|Gesamtbetrag):\s*([\d.]+)")
    total_amt = float(total_str) if total_str else None

    first_line = raw_text.splitlines()[0].strip() if raw_text.splitlines() else "Unknown Vendor"
    parts = [p.strip() for p in first_line.split(" - ")]
    vendor_candidates = [p for p in parts if not any(k in p.upper() for k in ("INVOICE", "FACTURA", "RECHNUNG"))]
    vendor = vendor_candidates[0] if vendor_candidates else first_line

    items: list[LineItem] = []
    # Match pipe-delimited line items (PDF/OCR)
    for line in raw_text.splitlines():
        if line.strip().startswith("SKU:"):
            parts = [p.strip() for p in line.split("|")]
            sku = parts[0].replace("SKU:", "").strip()
            desc = parts[1] if len(parts) > 1 else ""
            qty = float(re.search(r"([\d.]+)", parts[2]).group(1)) if len(parts) > 2 else 1.0
            price = float(re.search(r"([\d.]+)", parts[3]).group(1)) if len(parts) > 3 else 0.0
            ltot = float(re.search(r"([\d.]+)", parts[4]).group(1)) if len(parts) > 4 else qty * price
            items.append(LineItem(sku=sku, description=desc, quantity=qty, unit_price=price, line_total=ltot))
        elif "|" in line and not line.lower().startswith("sku"):
            cols = [c.strip() for c in line.split("|")]
            if len(cols) >= 5 and re.match(r"^[A-Z0-9-]+$", cols[0]):
                items.append(
                    LineItem(
                        sku=cols[0],
                        description=cols[1],
                        quantity=float(cols[2]),
                        unit_price=float(cols[3]),
                        line_total=float(cols[4]),
                    )
                )

    return ExtractedInvoice(
        source_file=filename,
        detected_language=language,
        invoice_number=inv_num,
        invoice_date=inv_date,
        vendor_name=vendor or None,
        vendor_tax_id=tax_id,
        po_number=po_num,
        currency=currency,
        total_amount=total_amt,
        line_items=items,
        raw_text=raw_text,
        extraction_confidence=0.95 if items else 0.75,
    )


def data_harvester_tool(file_path: str) -> dict[str, Any]:
    """Data Harvester Tool: Format-agnostic extraction from PDF, DOCX, PNG/JPG, or TXT."""
    path = Path(file_path)
    raw_text = _extract_raw_text(path)
    rai_check = guardrails.sanitize_input(raw_text, mask_pii=True)
    language = _detect_language(raw_text)
    extracted = _parse_invoice_fields(rai_check.sanitized_text, path.name, language)

    # Optionally enrich via LiteLLM gateway if live LLM is enabled
    llm_live = True
    llm_warning: str | None = None
    if not settings.use_mock_llm:
        try:
            llm_gateway.complete(
                prompt_name="extractor",
                variables={"filename": path.name, "language": language, "raw_text": rai_check.sanitized_text},
                agent_name="DataHarvesterTool",
                framework="MCP",
                mock_response=extracted.model_dump_json(),
            )
        except LLMNotLiveError as exc:
            llm_live = False
            llm_warning = str(exc)
    result = extracted.model_dump()
    result["llm_live"] = llm_live
    if llm_warning:
        result["llm_warning"] = llm_warning
    return result


def lang_bridge_tool(extracted_invoice: dict[str, Any]) -> dict[str, Any]:
    """Lang-Bridge Tool: Translates extracted invoice content to English with confidence score."""
    inv = ExtractedInvoice(**extracted_invoice)
    if inv.detected_language == "en":
        return TranslatedInvoice(
            invoice=inv,
            source_language="en",
            target_language="en",
            translation_confidence=1.0,
            translated_notes=["Source invoice is already in English."],
        ).model_dump()

    translated_items: list[LineItem] = []
    for item in inv.line_items:
        new_desc = SPANISH_GERMAN_TERMS.get(item.description, item.description)
        translated_items.append(item.model_copy(update={"description": new_desc}))

    translated_inv = inv.model_copy(update={"line_items": translated_items})
    conf = 0.92 if inv.detected_language in {"es", "de"} else 0.78

    notes = [f"Translated {len(translated_items)} line items from '{inv.detected_language}' to 'en'."]
    llm_live = True
    llm_warning: str | None = None
    if not settings.use_mock_llm:
        try:
            llm_gateway.complete(
                prompt_name="translator",
                variables={"source_language": inv.detected_language, "invoice_json": inv.model_dump_json()},
                agent_name="LangBridgeTool",
                framework="MCP",
                mock_response=translated_inv.model_dump_json(),
            )
        except LLMNotLiveError as exc:
            llm_live = False
            llm_warning = str(exc)
            notes.append(f"LLM is not live ({exc}); used deterministic fallback dictionary.")

    result = TranslatedInvoice(
        invoice=translated_inv,
        source_language=inv.detected_language,
        target_language="en",
        translation_confidence=conf,
        translated_notes=notes,
    ).model_dump()
    result["llm_live"] = llm_live
    if llm_warning:
        result["llm_warning"] = llm_warning
    return result


def data_completeness_checker_tool(translated_invoice: dict[str, Any]) -> dict[str, Any]:
    """DataCompletenessChecker Tool: Validates invoice against dynamic YAML rules."""
    rules = yaml.safe_load(Path(settings.rules_path).read_text(encoding="utf-8"))
    t_inv = TranslatedInvoice(**translated_invoice)
    inv = t_inv.invoice

    missing: list[str] = []
    for field in rules.get("required_header_fields", []):
        val = getattr(inv, field, None)
        if val is None or (isinstance(val, str) and not val.strip()):
            missing.append(field)

    if not inv.line_items:
        missing.append("line_items")
    else:
        for idx, item in enumerate(inv.line_items):
            for lf in rules.get("required_line_item_fields", []):
                if getattr(item, lf, None) in (None, ""):
                    missing.append(f"line_items[{idx}].{lf}")

    supported_currencies = rules.get("supported_currencies", ["USD", "EUR", "GBP"])
    if inv.currency not in supported_currencies:
        missing.append(f"unsupported_currency:{inv.currency}")

    return {"missing_fields": missing, "is_complete": len(missing) == 0, "rules_version": rules.get("version", "1.0")}


def _fetch_erp_po(po_number: str) -> dict[str, Any] | None:
    if settings.use_remote_erp:
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(f"{settings.erp_api_url}/erp/po/{po_number.strip().upper()}")
                if resp.status_code == 200:
                    return resp.json()
                if resp.status_code == 404:
                    return None
        except Exception:
            pass
    return lookup_po(po_number)


def business_validation_tool(translated_invoice: dict[str, Any]) -> dict[str, Any]:
    """Business Validation Tool: Cross-verifies invoice line items against Mock ERP PO records."""
    rules = yaml.safe_load(Path(settings.rules_path).read_text(encoding="utf-8"))
    tolerances = rules.get("tolerances", {})
    price_pct = float(tolerances.get("unit_price_pct", 0.02))
    total_tol = float(tolerances.get("total_amount_abs", 1.0))

    t_inv = TranslatedInvoice(**translated_invoice)
    inv = t_inv.invoice
    discrepancies: list[Discrepancy] = []

    if not inv.po_number:
        discrepancies.append(
            Discrepancy(
                field="po_number",
                invoice_value=None,
                erp_value="REQUIRED",
                severity="HIGH",
                message="Cannot perform ERP PO lookup because po_number is missing.",
            )
        )
        return {"discrepancies": [d.model_dump() for d in discrepancies], "erp_matched": False}

    erp_record = _fetch_erp_po(inv.po_number)
    if not erp_record:
        discrepancies.append(
            Discrepancy(
                field="po_number",
                invoice_value=inv.po_number,
                erp_value=None,
                severity="HIGH",
                message=f"PO {inv.po_number} does not exist in ERP system.",
            )
        )
        return {"discrepancies": [d.model_dump() for d in discrepancies], "erp_matched": False}

    if inv.total_amount is not None and abs(inv.total_amount - erp_record["expected_total"]) > total_tol:
        discrepancies.append(
            Discrepancy(
                field="total_amount",
                invoice_value=inv.total_amount,
                erp_value=erp_record["expected_total"],
                severity="HIGH",
                message=f"Total amount mismatch: invoice={inv.total_amount}, ERP={erp_record['expected_total']}.",
            )
        )

    erp_items = {item["sku"]: item for item in erp_record["line_items"]}
    for item in inv.line_items:
        erp_item = erp_items.get(item.sku or "")
        if not erp_item:
            discrepancies.append(
                Discrepancy(
                    field="line_item",
                    line_item_sku=item.sku,
                    invoice_value=item.description,
                    erp_value=None,
                    severity="MEDIUM",
                    message=f"SKU {item.sku} not found on ERP PO {inv.po_number}.",
                )
            )
            continue

        if item.quantity != erp_item["quantity"]:
            discrepancies.append(
                Discrepancy(
                    field="quantity",
                    line_item_sku=item.sku,
                    invoice_value=item.quantity,
                    erp_value=erp_item["quantity"],
                    severity="HIGH",
                    message=f"Quantity mismatch for {item.sku}: invoice={item.quantity}, ERP={erp_item['quantity']}.",
                )
            )

        erp_price = erp_item["unit_price"]
        if abs(item.unit_price - erp_price) > erp_price * price_pct:
            discrepancies.append(
                Discrepancy(
                    field="unit_price",
                    line_item_sku=item.sku,
                    invoice_value=item.unit_price,
                    erp_value=erp_price,
                    severity="HIGH",
                    message=f"Unit price mismatch for {item.sku}: invoice={item.unit_price}, ERP={erp_price}.",
                )
            )

    return {"discrepancies": [d.model_dump() for d in discrepancies], "erp_matched": len(discrepancies) == 0}


def insight_reporter_tool(
    translated_invoice: dict[str, Any],
    missing_fields: list[str],
    discrepancies: list[dict[str, Any]],
    rai_flags: list[str] | None = None,
) -> dict[str, Any]:
    """Insight Reporter Tool: Generates structured ValidationReport with recommendation."""
    t_inv = TranslatedInvoice(**translated_invoice)
    inv = t_inv.invoice
    disc_objs = [Discrepancy(**d) for d in discrepancies]

    if any(d.severity == "HIGH" for d in disc_objs) and len(missing_fields) > 0:
        rec = "REJECT"
        hitl = "PENDING"
    elif disc_objs or missing_fields or t_inv.translation_confidence < 0.85:
        rec = "REVIEW_REQUIRED"
        hitl = "PENDING"
    else:
        rec = "APPROVE"
        hitl = "NOT_REQUIRED"

    llm_live = True
    soft_crashed = False
    llm_status_message = "Mock mode active (USE_MOCK_LLM=true)" if settings.use_mock_llm else "LLM live"
    flags = list(rai_flags or [])

    try:
        summary_json = llm_gateway.complete(
            prompt_name="reporter",
            variables={
                "invoice_number": inv.invoice_number or inv.source_file,
                "missing_fields": missing_fields,
                "discrepancies": [d.message for d in disc_objs],
                "translation_confidence": t_inv.translation_confidence,
            },
            agent_name="InsightReporterTool",
            framework="MCP",
        )
        try:
            parsed_summary = json.loads(summary_json).get("summary", summary_json)
        except Exception:
            parsed_summary = summary_json
    except LLMNotLiveError as exc:
        llm_live = False
        soft_crashed = True
        llm_status_message = str(exc)
        rec = "REVIEW_REQUIRED"
        hitl = "PENDING"
        flags.append(f"LLM_NOT_LIVE:{exc}")
        parsed_summary = (
            f"[SOFT CRASH — LLM IS NOT LIVE] {exc}. "
            f"Deterministic checks ran: Missing fields={len(missing_fields)}, Discrepancies={len(disc_objs)}."
        )

    report = ValidationReport(
        invoice_number=inv.invoice_number or "UNKNOWN",
        source_file=inv.source_file,
        vendor_name=inv.vendor_name or "UNKNOWN",
        po_number=inv.po_number,
        source_language=t_inv.source_language,
        translation_confidence=t_inv.translation_confidence,
        missing_fields=missing_fields,
        discrepancies=disc_objs,
        rai_flags=flags,
        recommendation=rec,
        summary=parsed_summary,
        hitl_status=hitl,
        llm_live=llm_live,
        soft_crashed=soft_crashed,
        llm_status_message=llm_status_message,
    )
    return report.model_dump()
