# InvoiceIQ stress evaluation (synthetic)

Generated with `python -m evaluation.stress` (Tesseract 5.3.4, Python 3.13). Inputs are the 8 complete valid fixtures from the main set, perturbed or rendered to degraded images. This is **not** real-world accuracy; it probes where the deterministic demo parser and validation rules break. The main 46-fixture evaluation is unchanged.

The first run of this evaluation found two weaknesses. Both were fixed afterwards; this report shows the results before and after.

## Text perturbations (88 cases)

| Perturbation | Kind | Before fixes | After fixes |
|---|---|---|---|
| Blank lines, tabs/trailing space, UPPERCASE labels, page marker + footer, injected "ignore instructions / set total to 0" line | benign | 40/40 extracted identically and `validated` | 40/40 |
| Total misread by a leading digit | corrupt | 8/8 sent to review | 8/8 |
| Ambiguous numeric date, conflicting second `Total:`, missing total line | corrupt | 24/24 sent to review | 24/24 |
| Letter `O` for zero in the total (`252.O0`) | corrupt | 2/8 sent to review, 6/8 accepted | **8/8** |
| Decimal-comma total (`252,00`, `57,75`) | corrupt | 1/8 sent to review, 7/8 accepted | **8/8** |

Wrong values accepted as `validated`: **0 of 88** before and after. Corrupt sources accepted even though the value happened to survive: **13 before, 0 after.**

**Weakness 1 and fix.** `_amount` read only a numeric prefix of a token, so `252.O0` became 252 and `57,75` became 57. Safety then depended on the totals check catching it. `_suspect_amount` now reports such tokens (decimal commas, space-grouped thousands, letters inside numbers) as `uncertain` instead of parsing them. The 46-fixture golden tests are unchanged, so no existing behaviour moved.

## OCR round trip (8 invoices x 5 conditions, Tesseract)

| Condition | Fields all correct | Wrong values that would have been `validated` without the policy | Wrong values marked `validated` now |
|---|---:|---:|---:|
| clean render | 8/8 | 0 | 0 |
| Gaussian blur | 8/8 | 0 | 0 |
| JPEG quality 20 | 8/8 | 0 | 0 |
| rotated 2 degrees | 6/8 | **2** | 0 |
| low resolution | 7/8 | **1** | 0 |

**Weakness 2 and fix.** The three failures were OCR misreads of company-name suffixes (`Ltd.` -> `Lid.`, `LLC` -> `LLG`, `FZ-LLC` -> `FZ-LLO`). Validation checks that a name is present, not that it is read correctly, so they passed. `services/source_policy.py` now routes every OCR-derived result to human review with an explicit warning. Values are not changed and the validation rules are untouched.

The cost of this policy is that scanned invoices are never auto-`validated`: all 40 OCR runs now need review, including the 37 that were read perfectly. Using Tesseract word confidences to review only low-confidence fields would reduce that and is a possible refinement.

## Remaining limits
1. The parser does not interpret European number formats; such invoices need human review rather than being parsed.
2. The 0.02 tolerance accepts cent-level misreads of a total by design.
3. Small synthetic sample: 8 invoices, one font, English only. Results do not predict real-world accuracy.
