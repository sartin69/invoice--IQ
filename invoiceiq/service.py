from time import perf_counter
from uuid import uuid4
from invoiceiq.models import ExtractionResponse, ProcessingMetadata
from invoiceiq.services.extraction import extract_invoice
from invoiceiq.services.grounding import apply_grounding_policy, find_ungrounded
from invoiceiq.config import get_settings
from invoiceiq.services.ingestion import extract_document
from invoiceiq.services.ocr_confidence import apply_confidence_warnings, field_confidence
from invoiceiq.services.provenance import locate_sources
from invoiceiq.services.source_policy import apply_source_policy
from invoiceiq.services.validation import validate_invoice


def process_document(data: bytes, filename: str) -> ExtractionResponse:
    started = perf_counter()
    doc = extract_document(data, filename)
    invoice, mode = extract_invoice(doc.text)
    invoice.source_pages = locate_sources(invoice, doc.text)  # overwrites any model-claimed provenance
    validation = apply_source_policy(validate_invoice(invoice), doc.source)  # OCR text is never auto-`validated`
    validation = apply_grounding_policy(validation, invoice, find_ungrounded(invoice, doc.text))  # values not found in the text
    if doc.words:  # OCR only: flag the specific fields Tesseract itself was unsure about
        validation = apply_confidence_warnings(validation, invoice, field_confidence(invoice, doc.words), get_settings().ocr_confidence_threshold)
    return ExtractionResponse(
        document_id=str(uuid4()), invoice=invoice, validation=validation,
        processing_status="completed" if not validation.errors else "failed",
        metadata=ProcessingMetadata(extraction_mode=mode, text_source=doc.source,
                                   elapsed_ms=round((perf_counter() - started) * 1000, 2), page_count=doc.page_count),
    )

