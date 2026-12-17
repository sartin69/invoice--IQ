# InvoiceIQ code walkthrough

A guided tour for understanding (and explaining) the code. File paths are relative to the repo root.

## The big idea
A language model (or a rule-based parser) **reads** the invoice. Plain Python **checks** it. The two are kept apart on purpose: arithmetic is deterministic and testable, so the model is never trusted to decide whether totals add up, and nothing in the pipeline ever edits an extracted amount.

## What happens when you upload a file

```
file -> ingestion -> extraction -> provenance -> validation -> source policy -> JSON
```

`invoiceiq/service.py` (`process_document`) runs these steps in order. `invoiceiq/api.py` exposes it as `POST /extract`.

| Step | File | What it does |
|---|---|---|
| 1. Ingestion | `services/ingestion.py` | Rejects unsupported/empty/corrupt files. Reads text from digital PDFs with PyMuPDF. If a PDF has no selectable text, or the file is an image, runs Tesseract OCR. Adds `[Page n]` markers. Reports the text source: `digital_pdf` or `ocr`. |
| 2. Extraction | `services/extraction.py` | Turns text into an `Invoice`. Offline: the rule-based `demo_extract`. Live: OpenAI structured output (`extract_invoice`). Never invents values: absent or doubtful fields are `null` with a `field_status`. |
| 3. Provenance | `services/provenance.py` | Records which page each value appears on by matching it against the page text. No match, no entry. |
| 4. Validation | `services/validation.py` | Deterministic checks: required fields present, currency known, due date not before invoice date, `subtotal + tax - discount = total` within a tolerance (default 0.02), and each line item's arithmetic. Returns `validated` or `review_required`. |
| 5. Source policy | `services/source_policy.py` | If the text came from OCR, never report `validated`; send it to human review with a warning. Values are untouched. |

## The data contract: `invoiceiq/models.py`
- `Invoice` is a Pydantic model with `extra="forbid"`, so unknown fields are rejected. The same model validates API input, provider output and tool arguments.
- `FieldStatus` is `extracted`, `missing`, `uncertain` or `invalid`. "Uncertain" means we found something but would not trust it (for example conflicting labelled totals, an ambiguous date like `03/04/2026`, or a garbled amount).
- Money uses `Decimal`, never floats.

## The rule-based parser (`services/extraction.py`)
It is a set of small, readable heuristics, not an AI:
- `_label_values` finds `Label: value` lines, preferring more specific labels, and handles values on the next line.
- `_select` implements a safety rule: if the document gives two different values for one field, the result is *uncertain*, not "pick one".
- `_amount` parses a number. `_suspect_amount` runs first and rejects anything that could be misread (decimal commas, space thousands, letters inside numbers) so it becomes *uncertain* instead of a wrong number.
- `_parse_date` accepts ISO and named-month dates; `03/04/2026` is ambiguous without a locale, so it is not guessed.
- `_line_items` reads tables only when a header row establishes what each column means.
- `_customer_name` reads only the "BILL TO" block and rejects addresses, tax IDs and boilerplate.

The live path calls the OpenAI Responses API with the schema, a system prompt that treats the document as untrusted data, and a 30 second timeout. A provider failure raises an error; it never falls back silently to demo output.

## Safety checks added after the stress evaluation
- `services/source_policy.py`: OCR text is never auto-`validated`.
- `services/ocr_confidence.py`: Tesseract word scores are mapped to fields; low scores add warnings and mark the field `uncertain`.
- `services/grounding.py`: every key field's value must be findable in the document text (dates in many formats via `provenance._date_variants`), otherwise the invoice goes to review. Aimed at values a language model made up.
- `validation.py`: new `line_items:sum_to_subtotal` check for missing or misread lines.
- `models.InvoiceExtraction`: the schema sent to the model in live mode, converted to `Invoice` by `to_invoice()`.

## Other pieces
- **`/review` (`agent.py`)**: a bounded tool-use workflow. In demo mode it runs three allowlisted Python tools. In live mode the model may request tools (at most 2 rounds), but the tools always run on the invoice you submitted, never on data the model supplies.
- **MCP server (`mcp_server.py`)**: exposes three safe tools over stdio for MCP-compatible clients.
- **Export and duplicates (`services/export.py`, `services/duplicates.py`)**: CSV output that neutralises spreadsheet-formula injection, and stateless duplicate screening. Nothing is stored.
- **Config (`config.py`)**: settings from environment variables / `.env`. Live mode needs both an API key and `INVOICEIQ_DEMO_MODE=false`.
- **Streamlit app (`frontend/streamlit_app.py`)**: a UI that calls the API.

## Tests and evidence
| Where | What it proves |
|---|---|
| `tests/test_core.py`, `test_api.py`, `test_mcp.py` | Original behaviour: parsing, validation, API, MCP |
| `tests/test_golden.py` + `tests/golden/` | Parser and validation output for all 46 fixtures is unchanged. Failing means behaviour changed. |
| `tests/test_live_mocked.py` | The OpenAI code paths work against a fake client (request shape, errors, allowlist, bounded rounds). Does **not** prove the real API accepts them. |
| `tests/test_features.py` | Provenance, CSV export, duplicates, OCR language handling |
| `tests/test_amount_safety.py`, `test_source_policy.py` | Garbled amounts become uncertain; OCR results require review |
| `evaluation/` and `tests/test_stress.py` | Evaluation on 46 synthetic invoices, and stress tests (perturbed text, degraded scans). See `evaluation/STRESS_REPORT.md`. |

## Design decisions worth being able to explain
1. **Why validate outside the model?** Arithmetic is exact and testable; models make arithmetic and transcription mistakes.
2. **Why `null` instead of a best guess?** A wrong invoice number or date is worse than a flagged blank.
3. **Why does OCR force review?** A misspelled name still passes "name is present". The stress test found this.
4. **Why Decimal and a tolerance?** Floats mis-round money; the 0.02 tolerance allows for rounding but means a cent-level difference is not flagged.
5. **Why golden tests?** They make it safe to change the parser, because any behaviour change shows up as a failing test.

## Known limits
Synthetic evaluation only; live OpenAI untested against the real API; the rule-based parser handles common labelled layouts, not arbitrary ones; English-only parsing; `failed` status exists but is not currently produced; no authentication or data-retention features.
