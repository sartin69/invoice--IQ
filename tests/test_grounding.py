"""Extracted values must be found in the source text; otherwise the field is uncertain and review is required."""
import json
from datetime import date

import pymupdf
import pytest

import invoiceiq.service as service
from invoiceiq.evaluation import FIXTURES
from invoiceiq.models import FieldStatus, Invoice, ValidationResult
from invoiceiq.services.extraction import demo_extract
from invoiceiq.services.grounding import GROUNDED_FIELDS, apply_grounding_policy, find_ungrounded
from invoiceiq.services.ingestion import DocumentText
from invoiceiq.services.provenance import _date_variants, _found, locate_sources

CASES = [json.loads(r.lstrip("\ufeff")) for r in FIXTURES.read_text(encoding="utf-8").splitlines() if r.strip()]
CLEAN = "Supplier: Acme LLC\nCustomer: Buyer Co\nInvoice Number: A-1\nInvoice Date: 2026-02-01\nCurrency: AED\nSubtotal: 100.00\nTax: 5.00\nTotal: 105.00"
GOOD = ValidationResult(status="validated", checks_passed=["totals:reconcile"], human_review_required=False)


@pytest.mark.parametrize("config", ["baseline", "improved"])
@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_demo_parser_never_returns_a_value_absent_from_its_text(case, config):
    text = "[Page 1]\n" + case["text"]
    invoice = demo_extract(case["text"], config)
    invoice.source_pages = locate_sources(invoice, text)
    assert find_ungrounded(invoice, text) == []


@pytest.mark.parametrize("written", ["2026-02-01", "2026/02/01", "1 February 2026", "01 February 2026", "1st February 2026", "Feb 1, 2026",
                                     "February 1 2026", "01-Feb-2026", "1-February-2026", "2026.02.01"])
def test_common_written_forms_of_a_date_are_recognised(written):
    assert _found(_date_variants(date(2026, 2, 1)), f"Invoice Date: {written}", False)


@pytest.mark.parametrize("written", ["1 Sept 2026", "Sep. 1, 2026", "1 September, 2026"])
def test_september_spellings(written):
    assert _found(_date_variants(date(2026, 9, 1)), written, False)


def test_unambiguous_numeric_dates_are_recognised_but_ambiguous_ones_are_not():
    assert _found(_date_variants(date(2026, 9, 15)), "15/09/2026", False)
    assert _found(_date_variants(date(2026, 5, 5)), "05/05/2026", False)
    assert not _found(_date_variants(date(2026, 4, 3)), "03/04/2026", False)  # could be 3 April or 4 March
    assert not _found(_date_variants(date(2026, 3, 4)), "03/04/2026", False)


def test_find_ungrounded_reports_only_fields_that_hold_a_value():
    invoice = Invoice(supplier_name="Acme LLC", invoice_number="A-1", source_pages={"supplier_name": [1]})
    assert find_ungrounded(invoice, "[Page 1]\nSupplier: Acme LLC") == ["invoice_number"]


def test_text_without_page_markers_cannot_be_judged():
    assert find_ungrounded(Invoice(supplier_name="Acme LLC"), "Supplier: Acme LLC") == []


def test_policy_marks_fields_uncertain_adds_warning_and_keeps_values():
    invoice = Invoice(supplier_name="Acme LLC", invoice_number="A-9", field_status={"invoice_number": FieldStatus.extracted})
    result = apply_grounding_policy(GOOD, invoice, ["invoice_number"])
    assert result.status == "review_required" and result.human_review_required
    assert "grounding:invoice_number" in result.checks_failed
    assert any("invoice number does not appear" in w for w in result.warnings)
    assert invoice.invoice_number == "A-9" and invoice.field_status["invoice_number"] == FieldStatus.uncertain
    assert GOOD.status == "validated" and GOOD.warnings == []  # input not mutated


def test_policy_without_findings_returns_the_same_result_and_never_downgrades_failed():
    assert apply_grounding_policy(GOOD, Invoice(), []) is GOOD
    failed = ValidationResult(status="failed", errors=["x"], human_review_required=True)
    assert apply_grounding_policy(failed, Invoice(supplier_name="Z"), ["supplier_name"]).status == "failed"


def test_end_to_end_a_value_the_model_invented_is_flagged(monkeypatch):
    original = service.extract_invoice

    def inventing(text):
        invoice, mode = original(text)
        invoice.invoice_number = "INV-99999"  # not in the document
        return invoice, mode

    monkeypatch.setattr(service, "extract_invoice", inventing)
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), CLEAN)
    response = service.process_document(doc.tobytes(), "a.pdf")
    assert response.validation.status == "review_required"
    assert response.invoice.invoice_number == "INV-99999"  # preserved, not "corrected"
    assert response.invoice.field_status["invoice_number"] == FieldStatus.uncertain
    assert "grounding:invoice_number" in response.validation.checks_failed


def test_end_to_end_a_normal_digital_pdf_is_unaffected():
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), CLEAN)
    response = service.process_document(doc.tobytes(), "a.pdf")
    assert response.validation.status == "validated"
    assert not [c for c in response.validation.checks_failed if c.startswith("grounding:")]
