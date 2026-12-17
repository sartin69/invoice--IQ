"""Warn when an extracted value cannot be found in the document text.

Arithmetic checks cannot tell whether a supplier name, invoice number or date is right. A cheaper
question has a definite answer: does the value actually appear in the text we were given? If not,
the reader (most likely a language model) rewrote, normalised or invented it. Values are never
changed; the field is marked `uncertain` and the invoice goes to human review.

This cannot catch an OCR misreading (the misread text is what we search) or a wrong-field mixup.
"""
from invoiceiq.models import FieldStatus, Invoice, ValidationResult
from invoiceiq.services.provenance import split_pages

GROUNDED_FIELDS = ("supplier_name", "customer_name", "invoice_number", "invoice_date", "due_date",
                   "subtotal", "tax_amount", "discount", "total_amount")


def find_ungrounded(invoice: Invoice, text: str) -> list[str]:
    """Fields that hold a value but have no matching page. Empty when the text has no page markers (cannot judge)."""
    if not split_pages(text):
        return []
    return [f for f in GROUNDED_FIELDS if getattr(invoice, f) is not None and f not in invoice.source_pages]


def apply_grounding_policy(validation: ValidationResult, invoice: Invoice, ungrounded: list[str]) -> ValidationResult:
    """Return a copy of `validation` with warnings for ungrounded fields, and mark those fields uncertain on `invoice`.

    Only the status label of a field changes; no extracted value is altered.
    """
    if not ungrounded:
        return validation
    result = validation.model_copy(deep=True)
    for field in ungrounded:
        label = field.replace("_", " ")
        warning = f"The extracted {label} does not appear in the document text; it may have been misread or invented. Verify it against the source."
        if warning not in result.warnings:
            result.warnings.append(warning)
        check = f"grounding:{field}"
        if check not in result.checks_failed:
            result.checks_failed.append(check)
        invoice.field_status[field] = FieldStatus.uncertain
    if result.status == "validated":
        result.status = "review_required"
    result.human_review_required = True
    return result
