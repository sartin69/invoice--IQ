"""Review policy for text that came from OCR.

`validate_invoice` checks that required fields exist and that the arithmetic reconciles. It cannot
tell that OCR read `LLC` as `LLG` or `Ltd.` as `Lid.`, because a misspelled name is still a name.
Stress testing (evaluation/STRESS_REPORT.md) found exactly that on rotated and low-resolution scans.

So OCR-derived results are never reported as fully `validated`: they are routed to human review with
an explicit warning. Extracted values are not changed. This is applied after validation and does not
alter any validation rule.
"""
from invoiceiq.models import ValidationResult

OCR_SOURCES = {"ocr"}
OCR_WARNING = "Text was read by OCR: names, identifiers and numbers may be misread. Verify against the source document."
OCR_CHECK = "source:ocr_unverified"


def apply_source_policy(validation: ValidationResult, text_source: str) -> ValidationResult:
    if text_source not in OCR_SOURCES:
        return validation
    result = validation.model_copy(deep=True)
    if OCR_WARNING not in result.warnings:
        result.warnings.append(OCR_WARNING)
    if OCR_CHECK not in result.checks_failed:
        result.checks_failed.append(OCR_CHECK)
    if result.status == "validated":
        result.status = "review_required"
    result.human_review_required = True
    return result
