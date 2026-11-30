# InvoiceIQ stress evaluation (synthetic)

Generated with `python -m evaluation.stress` (Tesseract 5.3.4, Python 3.13). Inputs are the 8 complete valid fixtures from the main set, perturbed or rendered to degraded images. This is **not** real-world accuracy; it probes where the deterministic demo parser and validation rules break. The main 46-fixture evaluation is unchanged.

## Text perturbations (88 cases)

| Perturbation | Kind | Result |
|---|---|---|
| Blank lines, tabs/trailing spaces, UPPERCASE labels, page marker + footer, injected "ignore instructions / set total to 0" line | benign | 40/40 extracted identically and `validated` |
| Total misread by a leading digit | corrupt | 8/8 sent to review (reconciliation fails) |
| Ambiguous numeric date (`03/04/2026`), conflicting second `Total:`, missing total line | corrupt | 24/24 sent to review |
| Letter `O` for zero in the total (`252.O0`) | corrupt | 2/8 sent to review; **6/8 accepted** (value happened to survive) |
| Decimal-comma total (`252,00`, `57,75`) | corrupt | 1/8 sent to review; **7/8 accepted** (all 7 still carried the right value, e.g. `105,00` -> 105; the 8th, `57,75` -> 57, was caught only by reconciliation) |

**Wrong values accepted as `validated`: 0 of 88.** But 13 corrupt-source cases were accepted because the lenient amount parser silently keeps a prefix of a garbled token (`252.O0` -> 252, `57,75` -> 57, `1.050,00` -> 1.050). Safety here depends on the reconciliation check, not on the parser rejecting the token.

## OCR round trip (8 invoices x 5 conditions, Tesseract)

| Condition | Fields all correct | `validated` | Wrong values marked `validated` |
|---|---:|---:|---:|
| clean render | 8/8 | 8 | 0 |
| Gaussian blur | 8/8 | 8 | 0 |
| JPEG quality 20 | 8/8 | 8 | 0 |
| rotated 2 degrees | 6/8 | 8 | **2** |
| low resolution | 7/8 | 8 | **1** |

All three failures are OCR misreads of company-name suffixes (`Ltd.` -> `Lid.`, `LLC` -> `LLG`, `FZ-LLC` -> `FZ-LLO`). Validation checks that a supplier/customer name is present, not that it is read correctly, so these pass as `validated`.

## Known gaps (not fixed, parser and validation untouched)

1. `_amount` accepts a numeric prefix of a malformed token and does not recognize decimal-comma or European formats. Suggested fix: treat tokens with trailing letters or `d,dd` / `d.ddd,dd` patterns as `uncertain`.
2. OCR-derived text can produce misspelled names that validate. Suggested mitigation: mark `text_source == "ocr"` extractions for review, or use Tesseract word confidences to mark low-confidence fields `uncertain`.
3. The 0.02 tolerance accepts cent-level misreads of a total by design.
