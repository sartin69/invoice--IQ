"""Amounts that could be misread are reported as uncertain, never guessed."""
import pytest

from invoiceiq.models import FieldStatus
from invoiceiq.services.extraction import _suspect_amount, demo_extract
from invoiceiq.services.validation import validate_invoice

BASE = "Supplier: Acme LLC\nCustomer: Buyer Co\nInvoice Number: A-1\nInvoice Date: 2026-02-01\nCurrency: AED\nSubtotal: 100.00\nTax: 5.00\n"


@pytest.mark.parametrize("value", ["1,050.00", "1,050", "AED 1,050.00", "AED1,050.00", "1050.00 AED", "$1,050.00", "(50.00)", "-50.00",
                                   "50.00CR", "5% 50.00", "12.500", "0.50", "1,234,567.89", "Amount: 105.00"])
def test_normal_amount_formats_are_not_flagged(value):
    assert not _suspect_amount(value)


@pytest.mark.parametrize("value", ["57,75", "105,00", "1.050,00", "252.O0", "1O5.00", "1 050.00", "1 050", "12\u00a0345,67", "5O.00", "l050.00"])
def test_ambiguous_or_garbled_amounts_are_flagged(value):
    assert _suspect_amount(value)


@pytest.mark.parametrize("total", ["105,00", "57,75", "1.050,00", "1O5.00", "1 050.00"])
def test_suspect_total_becomes_uncertain_not_a_wrong_number(total):
    invoice = demo_extract(BASE + f"Total: {total}\n")
    assert invoice.total_amount is None
    assert invoice.field_status["total_amount"] == FieldStatus.uncertain
    validation = validate_invoice(invoice)
    assert validation.status == "review_required" and validation.human_review_required


def test_clean_total_is_still_extracted_and_validated():
    invoice = demo_extract(BASE + "Total: 105.00\n")
    assert str(invoice.total_amount) == "105.00"
    assert validate_invoice(invoice).status == "validated"
