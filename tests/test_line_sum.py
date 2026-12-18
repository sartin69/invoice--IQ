"""Line items must add up to the subtotal; a missing or misread line is flagged."""
from decimal import Decimal

from invoiceiq.models import Invoice
from invoiceiq.services.validation import validate_invoice

HEAD = dict(supplier_name="Acme LLC", customer_name="Buyer Co", invoice_number="A-1", invoice_date="2026-02-01", currency="AED")


def line(qty, price, total, tax=None):
    return {"description": "Item", "quantity": qty, "unit_price": price, "line_total": total, **({"tax": tax} if tax is not None else {})}


def invoice(lines, subtotal, tax="5.00", total=None):
    total = total if total is not None else str(Decimal(subtotal) + Decimal(tax))
    return Invoice(**HEAD, subtotal=subtotal, tax_amount=tax, total_amount=total, line_items=lines)


def test_matching_lines_pass_and_invoice_validates():
    result = validate_invoice(invoice([line("2", "30.00", "60.00"), line("1", "40.00", "40.00")], "100.00"))
    assert "line_items:sum_to_subtotal" in result.checks_passed
    assert result.status == "validated"


def test_dropped_line_item_is_flagged_even_though_totals_reconcile():
    # Subtotal 100 + tax 5 = total 105 reconciles, but only 60 of the 100 is itemised.
    result = validate_invoice(invoice([line("2", "30.00", "60.00")], "100.00"))
    assert "totals:reconcile" in result.checks_passed
    assert "line_items:sum_to_subtotal" in result.checks_failed
    assert result.status == "review_required"
    assert any("missing or misread" in w for w in result.warnings)


def test_line_tax_is_excluded_from_the_net_sum():
    # line_total includes tax (qty * price + tax): 2 * 30 + 3 = 63; net 60.
    result = validate_invoice(invoice([line("2", "30.00", "63.00", tax="3.00"), line("1", "40.00", "40.00")], "100.00", tax="3.00"))
    assert "line_items:sum_to_subtotal" in result.checks_passed


def test_difference_within_tolerance_passes_and_beyond_fails():
    assert "line_items:sum_to_subtotal" in validate_invoice(invoice([line("1", "100.01", "100.01")], "100.00")).checks_passed
    assert "line_items:sum_to_subtotal" in validate_invoice(invoice([line("1", "100.10", "100.10")], "100.00")).checks_failed


def test_not_judged_when_there_is_nothing_to_compare():
    for inv in (invoice([], "100.00"),  # no line items
                invoice([line("1", "100.00", "100.00"), {"description": "Unpriced"}], "100.00"),  # a line has no total
                Invoice(**HEAD, total_amount="105.00", line_items=[line("1", "100.00", "100.00")])):  # no subtotal
        result = validate_invoice(inv)
        assert "line_items:sum_to_subtotal" not in result.checks_passed + result.checks_failed
