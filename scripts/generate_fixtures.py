"""Render the hand-defined synthetic cases as text PDFs and raster invoices."""

import json
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1] / "fixtures"
# Format, issuer, ISO date, currency, quantity, price, subtotal, tax, total.
CASES = [
    ("pdf", "Paper Moon Test Studio", "2026-01-08", "USD", "2", "12.50", "25.00", "2.00", "27.00"),
    ("png", "Mock Finch Supply", "2026-02-11", "USD", "3", "0.10", "0.30", "0.00", "0.30"),
    ("jpeg", "Example Lantern Works", "2026-03-02", "USD", "1", "8.00", "8.00", "0.64", "8.64"),
    ("pdf", "Synthetic Cedar Press", None, "USD", "4", "2.25", "9.00", "0.00", "9.00"),
    ("png", "Demo Loom", "2026-05-06", "EUR", "1", "91.00", "91.00", "18.20", "109.20"),
    ("pdf", "Sample Coral Desk", "2026-06-20", "USD", "2", "30.00", "60.00", "0.00", "55.00"),
    ("jpeg", None, "2026-07-19", "USD", "3", "5.00", "15.00", "0.00", "15.00"),
    ("pdf", "Fictional Prism Lab", "2026-08-07", None, "1", "33.25", "33.25", None, None),
    ("png", "Demo Slate Mill", "2026-09-15", "USD", "0.5", "4.00", "2.00", "0.00", "2.00"),
    ("pdf", "Synthetic Willow Print", "2026-10-09", "USD", "1", "12.00", "18.00", "1.44", "19.44"),
]


def generate(root=ROOT):
    for path in ("invoices", "expected"):
        (root / path).mkdir(parents=True, exist_ok=True)
    for n, (ext, vendor, date, currency, qty, price, sub, tax, total) in enumerate(CASES, 1):
        stem = f"sample-{n:02}"
        lines = [
            dict(
                description="Sample paper",
                quantity=qty,
                unit_price=price,
                amount=f"{Decimal(qty) * Decimal(price):.2f}",
            )
        ]
        if n == 10:
            lines.append(
                dict(description="Test binding", quantity="2", unit_price="3.00", amount="6.00")
            )
        truth = dict(
            invoice_number=f"DEMO-{n:03}",
            vendor_name=vendor,
            invoice_date=date,
            currency=currency,
            subtotal=sub,
            tax=tax,
            total=total,
            line_items=lines,
        )
        (root / "expected" / f"{stem}.json").write_text(
            json.dumps(truth, indent=2) + "\n", encoding="utf8"
        )
        rows = ["SYNTHETIC INVOICE", truth["invoice_number"]]
        header = [v for v in (vendor, date, currency) if v]
        rows += header if n % 2 else list(reversed(header))
        rows += ["", "Description | Quantity | Unit price | Amount"]
        rows += [" | ".join(item.values()) for item in lines]
        rows += ["", f"Subtotal   {sub}"]
        if n == 6:
            rows.append("Discount   5.00")
        if tax:
            rows.append(f"Tax   {tax}")
        if total:
            rows.append(f"Total   {total}")
        path = root / "invoices" / f"{stem}.{ext}"
        if ext == "pdf":
            canvas = Canvas(str(path), invariant=1)
            for i, row in enumerate(rows):
                canvas.setFont("Helvetica-Bold" if i == 0 else "Helvetica", 18 if i == 0 else 13)
                canvas.drawString(42 + (n % 3) * 18, 755 - i * 31, row)
            canvas.save()
        else:
            img = Image.new("RGB", (900, 640), "#f5f4ef" if ext == "jpeg" else "white")
            draw = ImageDraw.Draw(img)
            for i, row in enumerate(rows):
                draw.text(
                    (40 + (n % 3) * 20, 30 + i * 40),
                    row,
                    font=ImageFont.load_default(size=23),
                    fill="black",
                )
            if ext == "jpeg":
                img = img.rotate(0.4, resample=Image.Resampling.BICUBIC, fillcolor="white")
            img.save(path)


if __name__ == "__main__":
    generate()
