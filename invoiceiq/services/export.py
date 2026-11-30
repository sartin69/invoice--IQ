"""CSV export of a structured invoice. Pure functions; nothing is stored."""
import csv
import io
from datetime import date
from decimal import Decimal

from invoiceiq.models import Invoice

HEADER_FIELDS = ("supplier_name", "supplier_address", "supplier_tax_id", "invoice_number", "invoice_date", "due_date",
                 "customer_name", "customer_tax_id", "currency", "subtotal", "tax_amount", "discount", "total_amount", "payment_terms")
LINE_FIELDS = ("description", "quantity", "unit_price", "tax", "tax_rate", "line_total")
FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value) -> str:
    """Stringify a cell. Free text from an untrusted document that could be run as a spreadsheet
    formula (=, +, -, @) is prefixed with an apostrophe. Typed numbers/dates are left untouched."""
    if value is None:
        return ""
    if isinstance(value, (Decimal, date)):
        return str(value)
    text = str(value)
    return "'" + text if text.startswith(FORMULA_TRIGGERS) else text


def invoice_to_csv(invoice: Invoice, part: str = "header") -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    if part == "header":
        writer.writerow(HEADER_FIELDS)
        writer.writerow([safe_cell(getattr(invoice, f)) for f in HEADER_FIELDS])
    elif part == "line_items":
        writer.writerow(("line",) + LINE_FIELDS)
        for index, item in enumerate(invoice.line_items, 1):
            writer.writerow([index] + [safe_cell(getattr(item, f)) for f in LINE_FIELDS])
    else:
        raise ValueError("part must be 'header' or 'line_items'")
    return buffer.getvalue()
