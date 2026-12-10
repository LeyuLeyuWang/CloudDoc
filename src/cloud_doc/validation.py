from decimal import Decimal, localcontext

from .schemas import Invoice


def warnings_for(invoice: Invoice) -> list[str]:
    warnings = [
        f"MISSING_{key.upper()}"
        for key in ("vendor_name", "invoice_date", "total", "currency")
        if getattr(invoice, key) is None
    ]
    if invoice.currency != "USD":
        return warnings + ["CURRENCY_CHECK_SKIPPED"]
    tolerance = Decimal("0.01")
    with localcontext() as ctx:
        ctx.prec = 64
        if None not in (invoice.subtotal, invoice.tax, invoice.total):
            if abs(invoice.subtotal + invoice.tax - invoice.total) > tolerance:
                warnings.append("TOTAL_MISMATCH")
        amounts = [line.amount for line in invoice.line_items]
        if amounts and None not in amounts and invoice.subtotal is not None:
            if abs(sum(amounts) - invoice.subtotal) > tolerance:
                warnings.append("SUBTOTAL_MISMATCH")
        for line in invoice.line_items:
            if None not in (line.quantity, line.unit_price, line.amount):
                if abs(line.quantity * line.unit_price - line.amount) > tolerance:
                    warnings.append("LINE_AMOUNT_MISMATCH")
                    break
    return warnings
