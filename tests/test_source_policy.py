"""OCR-derived results are routed to human review; digital PDFs are unaffected."""
import shutil

import pymupdf
import pytest

import invoiceiq.service as service
from invoiceiq.models import ValidationResult
from invoiceiq.services.ingestion import DocumentText
from invoiceiq.services.source_policy import OCR_CHECK, OCR_WARNING, apply_source_policy

CLEAN = "Supplier: Acme LLC\nCustomer: Buyer Co\nInvoice Number: A-1\nInvoice Date: 2026-02-01\nCurrency: AED\nSubtotal: 100.00\nTax: 5.00\nTotal: 105.00"
GOOD = ValidationResult(status="validated", checks_passed=["totals:reconcile"], human_review_required=False)


def test_digital_pdf_result_is_returned_unchanged():
    assert apply_source_policy(GOOD, "digital_pdf") == GOOD


def test_ocr_validated_becomes_review_required_with_explanation():
    result = apply_source_policy(GOOD, "ocr")
    assert result.status == "review_required" and result.human_review_required
    assert OCR_WARNING in result.warnings and OCR_CHECK in result.checks_failed
    assert result.checks_passed == ["totals:reconcile"]  # nothing else is altered


def test_policy_does_not_mutate_its_input_and_is_idempotent():
    once = apply_source_policy(GOOD, "ocr")
    assert GOOD.status == "validated" and GOOD.warnings == []
    assert apply_source_policy(once, "ocr") == once


def test_failed_status_is_never_downgraded():
    failed = ValidationResult(status="failed", errors=["x"], human_review_required=True)
    assert apply_source_policy(failed, "ocr").status == "failed"


def test_process_document_marks_ocr_text_for_review(monkeypatch):
    monkeypatch.setattr(service, "extract_document", lambda data, name: DocumentText(f"[Page 1]\n{CLEAN}", "ocr", 1))
    response = service.process_document(b"ignored", "scan.png")
    assert response.invoice.total_amount is not None  # values are preserved, never changed
    assert response.validation.status == "review_required"
    assert response.metadata.text_source == "ocr"


def test_process_document_still_validates_digital_pdf():
    page = pymupdf.open()
    page.new_page().insert_text((72, 72), CLEAN)
    response = service.process_document(page.tobytes(), "a.pdf")
    assert response.metadata.text_source == "digital_pdf" and response.validation.status == "validated"


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract not installed")
def test_real_ocr_image_end_to_end_requires_review():
    doc = pymupdf.open()
    doc.new_page().insert_text((60, 70), CLEAN, fontsize=12, lineheight=1.5)
    png = doc[0].get_pixmap(matrix=pymupdf.Matrix(2.5, 2.5)).tobytes("png")
    response = service.process_document(png, "scan.png")
    assert response.metadata.text_source == "ocr" and response.validation.status == "review_required"
