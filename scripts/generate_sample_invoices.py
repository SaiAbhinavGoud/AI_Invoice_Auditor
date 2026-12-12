"""Generate realistic multilingual sample invoices (PDF, DOCX, PNG) in data/inbox/."""
from pathlib import Path
from PIL import Image, ImageDraw
from docx import Document
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from config.settings import settings


def create_pdf_invoice(path: Path, lines: list[str]) -> None:
    c = canvas.Canvas(str(path), pagesize=letter)
    y = 750
    for idx, line in enumerate(lines):
        font = "Helvetica-Bold" if idx == 0 else "Helvetica"
        size = 14 if idx == 0 else 10
        c.setFont(font, size)
        c.drawString(50, y, line)
        y -= 20
    c.save()


def create_docx_invoice(path: Path, lines: list[str], rows: list[list[str]]) -> None:
    doc = Document()
    doc.add_heading(lines[0], level=1)
    for line in lines[1:]:
        doc.add_paragraph(line)
    table = doc.add_table(rows=1, cols=len(rows[0]))
    hdr = table.rows[0].cells
    for i, text in enumerate(rows[0]):
        hdr[i].text = text
    for row in rows[1:]:
        cells = table.add_row().cells
        for i, text in enumerate(row):
            cells[i].text = text
    doc.save(str(path))


def create_png_invoice(path: Path, lines: list[str]) -> None:
    img = Image.new("RGB", (900, 600), color="white")
    draw = ImageDraw.Draw(img)
    y = 30
    for line in lines:
        draw.text((40, y), line, fill="black")
        y += 28
    img.save(str(path))


def generate_all() -> list[Path]:
    inbox = Path(settings.inbox_dir)
    inbox.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []

    # 1. Clean English PDF (matches PO-8801)
    p1 = inbox / "invoice_en_clean.pdf"
    create_pdf_invoice(
        p1,
        [
            "INVOICE - Global Freight Solutions LLC",
            "Invoice Number: INV-2026-1001",
            "Invoice Date: 2026-11-15",
            "PO Number: PO-8801",
            "Vendor Tax ID: US-94-3321100",
            "Contact: billing@globalfreight.example.com",
            "Currency: USD",
            "Line Items:",
            "SKU: FRT-OCN-40 | 40ft Ocean Container Freight | Qty: 2 | Unit Price: 1800.00 | Total: 3600.00",
            "SKU: CUS-CLR-01 | Customs Clearance Fee | Qty: 2 | Unit Price: 450.00 | Total: 900.00",
            "Total Amount: 4500.00",
        ],
    )
    created.append(p1)

    # 2. Spanish DOCX with price/qty discrepancy vs PO-8802
    p2 = inbox / "factura_es_discrepancy.docx"
    create_docx_invoice(
        p2,
        [
            "FACTURA COMERCIAL - Logistica Iberica S.A.",
            "Numero de Factura: INV-2026-1002",
            "Fecha de Factura: 2026-11-20",
            "Orden de Compra (PO): PO-8802",
            "NIF Proveedor: ES-B12345678",
            "Moneda: EUR",
            "Importe Total: 3850.00",
        ],
        [
            ["SKU", "Descripcion", "Cantidad", "Precio Unitario", "Total Linea"],
            ["CONT-40FT", "Contenedor Maritimo 40ft", "1", "2700.00", "2700.00"],
            ["INS-CRG-02", "Seguro de Carga Internacional", "1", "800.00", "800.00"],
            ["CUS-ESP-03", "Despacho Aduanero", "1", "350.00", "350.00"],
        ],
    )
    created.append(p2)

    # 3. German PDF with missing PO number
    p3 = inbox / "rechnung_de_missing_po.pdf"
    create_pdf_invoice(
        p3,
        [
            "RECHNUNG - Rheinland Transport GmbH",
            "Rechnungsnummer: INV-2026-1003",
            "Rechnungsdatum: 2026-11-25",
            "Steuernummer: DE-998877665",
            "IBAN: DE89370400440532013000",
            "Wahrung: EUR",
            "Positionen:",
            "SKU: TRK-DE-10 | LKW-Fracht Stuttgart-Hamburg | Menge: 3 | Einzelpreis: 550.00 | Gesamt: 1650.00",
            "SKU: WH-PAL-05 | Palettenlagerung | Menge: 15 | Einzelpreis: 30.00 | Gesamt: 450.00",
            "Gesamtbetrag: 2100.00",
        ],
    )
    created.append(p3)

    # 4. Scanned PNG image invoice (matches PO-8804)
    p4 = inbox / "invoice_scanned_en.png"
    create_png_invoice(
        p4,
        [
            "PACIFIC RIM CARGO LTD - COMMERCIAL INVOICE",
            "Invoice Number: INV-2026-1004",
            "Invoice Date: 2026-12-01",
            "PO Number: PO-8804",
            "Currency: USD",
            "SKU: AIR-EXP-01 | Express Air Freight | Qty: 1 | Unit Price: 1600.00 | Total: 1600.00",
            "SKU: HDL-TER-02 | Terminal Handling Charge | Qty: 1 | Unit Price: 350.00 | Total: 350.00",
            "Total Amount: 1950.00",
        ],
    )
    created.append(p4)

    return created


if __name__ == "__main__":
    files = generate_all()
    print(f"Generated {len(files)} sample invoices:", [f.name for f in files])
