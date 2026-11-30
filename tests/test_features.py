import csv
import io
import shutil

import pymupdf
import pytest
from fastapi.testclient import TestClient

from invoiceiq.api import app
from invoiceiq.config import get_settings
from invoiceiq.models import Invoice
from invoiceiq.service import process_document
from invoiceiq.services.duplicates import find_duplicates
from invoiceiq.services.export import invoice_to_csv, safe_cell
from invoiceiq.services.ingestion import IngestionError, extract_document
from invoiceiq.services.provenance import locate_sources, split_pages

client = TestClient(app)


def pdf(*pages: str) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        doc.new_page().insert_text((72, 72), text)
    return doc.tobytes()


# ---- provenance -----------------------------------------------------------------------------------------------
def test_split_pages_uses_ingestion_markers():
    pages = split_pages("[Page 1]\nalpha\n\n[Page 2]\nbeta")
    assert list(pages) == [1, 2]
    assert pages[1].strip() == "alpha" and pages[2].strip() == "beta"


def test_multi_page_provenance_points_at_the_right_pages():
    data = pdf("Supplier: Acme LLC\nInvoice Number: A-9\nInvoice Date: 2026-02-01\nCurrency: AED",
               "Customer: Buyer Co\nSubtotal: 100.00\nTax: 5.00\nTotal: 105.00")
    response = process_document(data, "multi.pdf")
    sources = response.invoice.source_pages
    assert sources["supplier_name"] == [1]
    assert sources["invoice_date"] == [1]
    assert sources["total_amount"] == [2]
    assert sources["subtotal"] == [2]
    assert response.metadata.page_count == 2


def test_provenance_never_invents_pages_and_ignores_missing_fields():
    invoice = Invoice(supplier_name="Not On Page LLC", total_amount="105.00")
    assert locate_sources(invoice, "[Page 1]\nSupplier: Someone Else\nTotal: 999.00") == {}
    assert locate_sources(invoice, "no page markers at all") == {}


def test_provenance_overrides_model_claimed_pages(monkeypatch):
    import invoiceiq.service as service
    original = service.extract_invoice

    def lying(text):
        invoice, mode = original(text)
        invoice.source_pages = {"supplier_name": [42]}
        return invoice, mode

    monkeypatch.setattr(service, "extract_invoice", lying)
    result = process_document(pdf("Supplier: Acme LLC\nInvoice Number: A-1"), "a.pdf")
    assert result.invoice.source_pages["supplier_name"] == [1]


def test_amount_matching_does_not_match_inside_larger_numbers():
    invoice = Invoice(total_amount="105")
    assert locate_sources(invoice, "[Page 1]\nTotal: 1050.00") == {}
    assert locate_sources(invoice, "[Page 1]\nTotal: 105.00") == {"total_amount": [1]}


def test_extract_response_contract_is_unchanged_apart_from_populated_source_pages():
    body = client.post("/extract", files={"file": ("i.pdf", pdf("Supplier: Acme LLC\nInvoice Number: A-1"), "application/pdf")}).json()
    assert set(body) == {"document_id", "invoice", "validation", "processing_status", "processing_errors", "metadata"}
    assert body["invoice"]["source_pages"]["supplier_name"] == [1]


# ---- CSV export -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("value", ["=HYPERLINK(\"http://evil\",\"x\")", "+1+1", "-2+3", "@SUM(A1)", "\tcmd"])
def test_csv_neutralises_formula_injection_from_untrusted_text(value):
    assert safe_cell(value).startswith("'")


def test_csv_leaves_numbers_dates_and_normal_text_alone():
    invoice = Invoice(supplier_name="=cmd|' /C calc'!A0", invoice_number="A-1", invoice_date="2026-02-01", discount="-5.00", total_amount="105.00")
    rows = list(csv.reader(io.StringIO(invoice_to_csv(invoice))))
    header, values = rows
    cell = dict(zip(header, values))
    assert cell["supplier_name"].startswith("'=")
    assert cell["invoice_number"] == "A-1"
    assert cell["invoice_date"] == "2026-02-01"
    assert cell["discount"] == "-5.00"  # a real negative amount is a number, not text
    assert cell["total_amount"] == "105.00"
    assert cell["customer_name"] == ""


def test_csv_line_items_and_bad_part():
    invoice = Invoice(line_items=[{"description": "Widget", "quantity": "2", "unit_price": "5.00", "line_total": "10.00"}])
    rows = list(csv.reader(io.StringIO(invoice_to_csv(invoice, "line_items"))))
    assert rows[0][:3] == ["line", "description", "quantity"] and rows[1][:3] == ["1", "Widget", "2"]
    with pytest.raises(ValueError):
        invoice_to_csv(invoice, "everything")


def test_export_endpoint():
    payload = {"supplier_name": "Acme", "invoice_number": "A-1", "total_amount": "10.50"}
    response = client.post("/export/csv", json=payload)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    assert "Acme" in response.text
    assert client.post("/export/csv?part=bogus", json=payload).status_code == 422
    assert client.post("/export/csv", json={"unknown_field": 1}).status_code == 422  # schema stays strict


# ---- duplicates ------------------------------------------------------------------------------------------------
def inv(**kw):
    return Invoice(**kw)


def test_duplicates_exact_ignores_case_and_punctuation():
    groups = find_duplicates([inv(supplier_name="Acme LLC", invoice_number="INV-001"), inv(supplier_name="ACME, LLC", invoice_number="inv 001"), inv(supplier_name="Acme LLC", invoice_number="INV-002")])
    assert groups == [{"type": "exact", "indices": [0, 1], "reason": "Same supplier and invoice number."}]


def test_duplicates_possible_when_numbers_differ_but_money_and_date_match():
    a = inv(supplier_name="Acme", invoice_number="1", invoice_date="2026-01-01", total_amount="50.00")
    b = inv(supplier_name="Acme", invoice_number="2", invoice_date="2026-01-01", total_amount="50")
    assert [g["type"] for g in find_duplicates([a, b])] == ["possible"]


def test_duplicates_never_match_records_with_missing_fields():
    assert find_duplicates([inv(), inv(), inv(supplier_name="Acme"), inv(supplier_name="Acme")]) == []


def test_duplicates_exact_pair_is_not_double_reported_as_possible():
    a = inv(supplier_name="Acme", invoice_number="1", invoice_date="2026-01-01", total_amount="50")
    assert [g["type"] for g in find_duplicates([a, a.model_copy()])] == ["exact"]


def test_duplicates_endpoint_and_size_limit():
    body = {"invoices": [{"supplier_name": "Acme", "invoice_number": "1"}, {"supplier_name": "acme", "invoice_number": "1"}]}
    assert client.post("/duplicates", json=body).json()["groups"][0]["indices"] == [0, 1]
    assert client.post("/duplicates", json={"invoices": [{}] * 501}).status_code == 422


# ---- OCR languages ---------------------------------------------------------------------------------------------
def test_default_ocr_language_is_english():
    assert get_settings().ocr_languages == "eng"


@pytest.mark.parametrize("bad", ["eng;rm -rf /", "eng ara", "../x", "", "eng+"])
def test_invalid_ocr_language_is_rejected_before_calling_tesseract(monkeypatch, bad):
    monkeypatch.setattr(get_settings(), "ocr_languages", bad)
    page = pymupdf.open().new_page()
    png = page.get_pixmap().tobytes("png")
    with pytest.raises(IngestionError, match="OCR_LANGS"):
        extract_document(png, "scan.png")


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract not installed")
def test_ocr_still_reads_text_with_default_language():
    page = pymupdf.open().new_page()
    page.insert_text((60, 70), "Supplier: Acme LLC\nTotal: 10.50", fontsize=14)
    doc = extract_document(page.get_pixmap(matrix=pymupdf.Matrix(2.5, 2.5)).tobytes("png"), "scan.png")
    assert doc.source == "ocr" and "Acme" in doc.text


def test_unsupported_missing_language_pack_gives_actionable_error(monkeypatch):
    if not shutil.which("tesseract"):
        pytest.skip("Tesseract not installed")
    monkeypatch.setattr(get_settings(), "ocr_languages", "zzz")
    page = pymupdf.open().new_page()
    page.insert_text((60, 70), "Supplier: Acme", fontsize=14)
    with pytest.raises(IngestionError, match="Tesseract"):
        extract_document(page.get_pixmap().tobytes("png"), "scan.png")


def test_invalid_ocr_language_is_rejected_for_scanned_pdf_too(monkeypatch):
    monkeypatch.setattr(get_settings(), "ocr_languages", "bad lang")
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(page.rect, stream=pymupdf.open().new_page().get_pixmap().tobytes("png"))
    with pytest.raises(IngestionError, match="OCR_LANGS"):
        extract_document(doc.tobytes(), "scan.pdf")
