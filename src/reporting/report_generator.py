"""Generates HTML, PDF, and CSV validation reports from ValidationReport."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
from jinja2 import Template
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from config.settings import settings

HTML_TEMPLATE = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<title>Audit Report - {{ report.invoice_number }}</title>
<style>
  body { font-family: Arial, sans-serif; margin: 32px; color: #1f2937; }
  h1 { color: #111827; }
  .badge { padding: 4px 10px; border-radius: 4px; font-weight: bold; }
  .APPROVE { background: #d1fae5; color: #065f46; }
  .REVIEW_REQUIRED { background: #fef3c7; color: #92400e; }
  .REJECT { background: #fee2e2; color: #991b1b; }
  table { border-collapse: collapse; width: 100%; margin-top: 16px; }
  th, td { border: 1px solid #d1d5db; padding: 8px; text-align: left; }
  th { background: #f3f4f6; }
</style>
</head>
<body>
  <h1>Invoice Audit Report: {{ report.invoice_number }}</h1>
  <p><strong>Vendor:</strong> {{ report.vendor_name }} | <strong>PO:</strong> {{ report.po_number or 'MISSING' }}</p>
  <p><strong>Source File:</strong> {{ report.source_file }} | <strong>Language:</strong> {{ report.source_language }} (Confidence: {{ report.translation_confidence }})</p>
  <p><strong>Recommendation:</strong> <span class="badge {{ report.recommendation }}">{{ report.recommendation }}</span> | <strong>HITL Status:</strong> {{ report.hitl_status }}</p>
  <p><strong>Summary:</strong> {{ report.summary }}</p>
  <h2>Missing Fields</h2>
  <ul>{% for f in report.missing_fields %}<li>{{ f }}</li>{% else %}<li>None</li>{% endfor %}</ul>
  <h2>Discrepancies</h2>
  <table>
    <tr><th>Field</th><th>SKU</th><th>Invoice</th><th>ERP</th><th>Severity</th><th>Message</th></tr>
    {% for d in report.discrepancies %}
    <tr><td>{{ d.field }}</td><td>{{ d.line_item_sku or '-' }}</td><td>{{ d.invoice_value }}</td><td>{{ d.erp_value }}</td><td>{{ d.severity }}</td><td>{{ d.message }}</td></tr>
    {% else %}
    <tr><td colspan="6">No discrepancies detected.</td></tr>
    {% endfor %}
  </table>
</body>
</html>"""


def export_reports(report: dict[str, Any], output_dir: str | None = None) -> dict[str, str]:
    out = Path(output_dir or settings.reports_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"audit_{report.get('invoice_number', 'unknown').replace('/', '_')}"

    html_path = out / f"{stem}.html"
    html_path.write_text(Template(HTML_TEMPLATE).render(report=report), encoding="utf-8")

    csv_path = out / f"{stem}.csv"
    rows = report.get("discrepancies") or [
        {
            "field": "NONE",
            "line_item_sku": "-",
            "invoice_value": "-",
            "erp_value": "-",
            "severity": "NONE",
            "message": "No discrepancies detected",
        }
    ]
    pd.DataFrame(rows).to_csv(csv_path, index=False)

    pdf_path = out / f"{stem}.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=letter)
    y = 750
    lines = [
        f"AI Invoice Auditor - Report: {report.get('invoice_number')}",
        f"Vendor: {report.get('vendor_name')} | PO: {report.get('po_number') or 'MISSING'}",
        f"Language: {report.get('source_language')} | Translation Confidence: {report.get('translation_confidence')}",
        f"Recommendation: {report.get('recommendation')} | HITL: {report.get('hitl_status')}",
        f"Missing Fields: {', '.join(report.get('missing_fields', [])) or 'None'}",
        f"Summary: {report.get('summary')}",
        "Discrepancies:",
    ]
    for d in report.get("discrepancies", []):
        lines.append(f"  - [{d.get('severity')}] {d.get('message')}")
    if not report.get("discrepancies"):
        lines.append("  - None")

    for idx, line in enumerate(lines):
        c.setFont("Helvetica-Bold" if idx == 0 else "Helvetica", 12 if idx == 0 else 10)
        c.drawString(45, y, line[:95])
        y -= 18
        if y < 50:
            c.showPage()
            y = 750
    c.save()

    return {"html": str(html_path), "csv": str(csv_path), "pdf": str(pdf_path)}
