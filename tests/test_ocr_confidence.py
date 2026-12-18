from datetime import date
from decimal import Decimal

from invoiceiq.models import FieldStatus, Invoice, ValidationResult
from invoiceiq.services.ocr_confidence import (OcrWord, apply_confidence_warnings, field_confidence,
                                               words_from_tesseract)


def _invoice(**kw):
    base = dict(supplier_name="Acme LLC", invoice_number="A-3", invoice_date=date(2026, 3, 5), total_amount=Decimal("10.50"))
    base.update(kw)
    return Invoice(**base)


def _words(*pairs):
    return [OcrWord(1, t, c) for t, c in pairs]


def test_tesseract_rows_without_confidence_or_text_are_dropped():
    data = {"text": ["", "Acme", " ", "LLC"], "conf": ["-1", "96", "90", "40.5"]}
    assert [(w.text, w.conf) for w in words_from_tesseract(data, 1)] == [("Acme", 96.0), ("LLC", 40.5)]


def test_multi_word_value_takes_lowest_word_confidence():
    words = _words(("Acme", 96), ("LLC", 41), ("Invoice", 95))
    assert field_confidence(_invoice(), words)["supplier_name"] == 41


def test_amount_and_trailing_punctuation_are_matched():
    words = _words(("Total:", 95), ("10.50", 55), ("A-3,", 90))
    conf = field_confidence(_invoice(), words)
    assert conf["total_amount"] == 55 and conf["invoice_number"] == 90


def test_date_in_another_format_is_found():
    words = _words(("05/03/2026", 62))
    # ambiguous numeric form is not matched; an unambiguous written form is
    assert "invoice_date" not in field_confidence(_invoice(), words)
    assert field_confidence(_invoice(), _words(("2026-03-05", 62)))["invoice_date"] == 62


def test_unlocated_field_is_omitted_not_guessed():
    assert "supplier_name" not in field_confidence(_invoice(), _words(("Other", 99)))


def test_repeated_value_uses_worst_occurrence():
    words = _words(("A-3", 95), ("A-3", 30))
    assert field_confidence(_invoice(), words)["invoice_number"] == 30


def test_policy_flags_only_fields_below_threshold_and_leaves_values():
    invoice = _invoice()
    validation = ValidationResult(status="review_required", human_review_required=True)
    out = apply_confidence_warnings(validation, invoice, {"total_amount": 55, "invoice_number": 90}, 80)
    assert "ocr_confidence:total_amount" in out.checks_failed and "ocr_confidence:invoice_number" not in out.checks_failed
    assert invoice.field_status["total_amount"] == FieldStatus.uncertain
    assert invoice.total_amount == Decimal("10.50")
    assert validation.warnings == []  # input untouched


def test_policy_returns_same_object_when_nothing_is_low_and_threshold_zero_disables():
    validation = ValidationResult(status="review_required", human_review_required=True)
    assert apply_confidence_warnings(validation, _invoice(), {"total_amount": 99}, 80) is validation
    assert apply_confidence_warnings(validation, _invoice(), {"total_amount": 0}, 0) is validation


def test_policy_never_downgrades_failed():
    out = apply_confidence_warnings(ValidationResult(status="failed", human_review_required=True), _invoice(), {"total_amount": 10}, 80)
    assert out.status == "failed"
