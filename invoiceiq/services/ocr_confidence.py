"""Per-field OCR confidence.

Tesseract scores every word it reads from 0 to 100. We map the extracted values back onto those words
and report the lowest score for each field. A low score means the OCR itself was unsure of those
characters. A high score does NOT prove a value is right: OCR can be confidently wrong (see
evaluation/STRESS_REPORT.md for how well the score separates right from wrong on our test set).
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from invoiceiq.models import FieldStatus, Invoice, ValidationResult
from invoiceiq.services.provenance import _date_variants, _decimal_variants

CONFIDENCE_FIELDS = ("supplier_name", "customer_name", "invoice_number", "invoice_date", "due_date",
                     "subtotal", "tax_amount", "discount", "total_amount")
STRIP = ",;:()[]\"'"


@dataclass(frozen=True)
class OcrWord:
    page: int
    text: str
    conf: float


def words_from_tesseract(data: dict, page: int) -> list[OcrWord]:
    """Convert pytesseract `image_to_data` output (dict form) to words, dropping layout rows (conf -1) and blanks."""
    words = []
    for text, conf in zip(data.get("text", []), data.get("conf", [])):
        try:
            score = float(conf)
        except (TypeError, ValueError):
            continue
        if score >= 0 and str(text).strip():
            words.append(OcrWord(page, str(text).strip(), score))
    return words


def _norm(token: str) -> str:
    return token.strip(STRIP).rstrip(".").casefold()


def _variants(value) -> set[str]:
    if isinstance(value, Decimal):
        return _decimal_variants(value)
    if isinstance(value, date):
        return _date_variants(value)
    return {str(value)}


def field_confidence(invoice: Invoice, words: list[OcrWord]) -> dict[str, float]:
    """Lowest word confidence for each field whose words can be located in the OCR output.

    If the value occurs more than once, the lowest score over all occurrences is used (conservative).
    Fields that cannot be located (for example a date the OCR split oddly) are omitted, not guessed.
    """
    normalised = [_norm(w.text) for w in words]
    result: dict[str, float] = {}
    for field in CONFIDENCE_FIELDS:
        value = getattr(invoice, field)
        if value is None:
            continue
        scores: list[float] = []
        for variant in _variants(value):
            tokens = [_norm(t) for t in variant.split()]
            if not tokens or not all(tokens):
                continue
            size = len(tokens)
            for start in range(len(words) - size + 1):
                if normalised[start:start + size] == tokens:
                    scores.append(min(w.conf for w in words[start:start + size]))
        if scores:
            result[field] = min(scores)
    return result


def apply_confidence_warnings(validation: ValidationResult, invoice: Invoice, confidences: dict[str, float], threshold: float) -> ValidationResult:
    """Add a specific warning for each field OCR read with confidence below `threshold`. Values are not changed."""
    low = {f: c for f, c in confidences.items() if c < threshold}
    if not low:
        return validation
    result = validation.model_copy(deep=True)
    for field, conf in sorted(low.items()):
        warning = f"OCR read the {field.replace('_', ' ')} with low confidence ({conf:.0f}/100). Check it against the source."
        if warning not in result.warnings:
            result.warnings.append(warning)
        check = f"ocr_confidence:{field}"
        if check not in result.checks_failed:
            result.checks_failed.append(check)
        invoice.field_status[field] = FieldStatus.uncertain
    if result.status == "validated":
        result.status = "review_required"
    result.human_review_required = True
    return result
