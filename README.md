# InvoiceIQ

[![tests](https://github.com/sartin69/invoice--iq/actions/workflows/tests.yml/badge.svg)](https://github.com/sartin69/invoice--iq/actions/workflows/tests.yml)

InvoiceIQ is a local invoice extraction and validation prototype. It reads digital PDF text directly, routes scanned PDFs and images to Tesseract OCR when installed, extracts structured fields using a configured OpenAI model or a clearly labelled local demo parser, and runs financial checks in deterministic Python.

It is an assistive review tool. It does not approve invoices, initiate payments, change extracted amounts, or provide accounting/tax advice.

**What this project demonstrates:** a typed extraction pipeline (FastAPI, Pydantic, PyMuPDF, Tesseract, OpenAI structured outputs), deterministic financial validation kept separate from the language model, a reproducible evaluation, adversarial stress testing with documented findings, and CI. Start with [`docs/CODE_WALKTHROUGH.md`](docs/CODE_WALKTHROUGH.md) for a guided tour of the code and [`evaluation/STRESS_REPORT.md`](evaluation/STRESS_REPORT.md) for what the stress tests found and fixed.

**Honest status:** the offline demo parser is tested on synthetic invoices only. Live OpenAI extraction is implemented and tested against a mocked client, but has not been run against the real API. See [Limitations](#limitations).

## Architecture

```mermaid
flowchart LR
  U[PDF / PNG / JPEG] --> S[Streamlit]
  S --> A[FastAPI]
  A --> I[PDF extraction / optional Tesseract OCR]
  I --> E[Demo parser or OpenAI structured extraction]
  E --> P[Pydantic invoice schema]
  P --> V[Deterministic validation]
  V --> R[Validated JSON]
  F[Synthetic labeled fixtures] --> Q[Evaluation runner]
  V --> T[Allowlisted review tools]
  V --> M[Safe MCP tools]
```

## Features

- `POST /extract`: supported file validation, size limit, multi-page digital PDF extraction, optional OCR, structured invoice data, validation and processing metadata.
- `POST /validate`: independently validates a structured invoice.
- `GET /health`, `GET /evaluation/summary`, and `POST /review`.
- `POST /export/csv?part=header|line_items`: CSV of a supplied structured invoice; free-text cells that could run as spreadsheet formulas are prefixed with `'`.
- `POST /duplicates`: stateless duplicate screening of up to 500 supplied invoices (exact supplier + number, or possible: same supplier, total and date). A review aid, nothing is stored.
- `source_pages`: best-effort page numbers where each extracted value visibly appears in the document text. Fields not found get no entry; values are never guessed.
- Pydantic models, field extraction state, line items, and structured validation outcomes.
- Demo parser for offline operation, with no provider calls; OpenAI Responses API structured extraction when explicitly configured.
- 46 synthetic text fixtures (30 legacy and 16 customer-generalization cases) and a reproducible comparison between baseline and improved deterministic parser configurations.
- Allowlisted review helpers and three MCP tools over stdio.
- Streamlit processing, evaluation, and limitations pages calling the FastAPI backend.

## Quick start (Windows PowerShell)

Python 3.11 or 3.13 (both run in CI). Requires [Git](https://git-scm.com/).

```powershell
git clone https://github.com/sartin69/invoice--iq
cd invoice--iq
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
Copy-Item .env.example .env
python -m invoiceiq
```

In a second PowerShell window:

```powershell
cd invoice--iq
.\.venv\Scripts\Activate.ps1
streamlit run frontend/streamlit_app.py
```

FastAPI docs: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). Streamlit: [http://localhost:8501](http://localhost:8501).

### Demo mode

`.env.example` defaults to `INVOICEIQ_DEMO_MODE=true`; it runs without credentials. The local deterministic parser recognizes common labelled variants for supplier/customer, invoice identifiers and dates, currency, subtotal, VAT/tax, discount, totals, and simple item tables. It accepts ISO and named-month dates, and leaves ambiguous numeric dates or conflicting labelled values uncertain for human review. This heuristic parser is not an LLM or a general-purpose invoice understanding model; unusual layouts still require review or live extraction.

### OpenAI configuration

Live extraction is opt-in and requires an OpenAI API key with API billing/model access. A ChatGPT subscription alone is not an API key. The app calls `client.responses.parse(...)` only when `OPENAI_API_KEY` is present and `INVOICEIQ_DEMO_MODE=false`; otherwise it uses the local demo parser. `load_dotenv()` does not override variables already set in the process environment, so inherited shell variables take precedence over `.env`.

To prepare the local configuration in PowerShell, copy the example once and edit it locally:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set these values in the ignored `.env` file; enter the key only in that local file (never in source, a commit, chat, or a command line):

```dotenv
OPENAI_API_KEY=your-key
OPENAI_MODEL=gpt-4o-mini
INVOICEIQ_DEMO_MODE=false
```

Restart the backend after editing configuration; settings are cached for the life of the process. Check `GET /health`: it should report `mode: live` and the configured model before uploading anything. A real `/extract` or live `/review` request sends document-derived text to the OpenAI API and may incur charges. No request is made just by starting the app or opening `/health`; this project has not made a live provider request as part of its local tests. Do not send sensitive documents unless authorized and you understand provider data handling. Provider errors surface as errors; the app does not silently downgrade to demo output.

To return to offline demo mode, set `INVOICEIQ_DEMO_MODE=true` in `.env`, restart the backend, and confirm `GET /health` reports `mode: demo`. You can also remove the key from `.env`; the file remains ignored by Git. For a predictable mode, close shells that may have conflicting inherited `INVOICEIQ_DEMO_MODE` or `OPENAI_API_KEY` values before launching, since those values override `.env`.

### OCR dependency

Digital PDFs work without Tesseract. Set `OCR_LANGS` (default `eng`, e.g. `eng+ara`) to choose Tesseract language packs; the packs must be installed separately. This only changes OCR; the demo parser's labels are English, so Arabic invoices are not parsed reliably yet. Images and scanned PDFs require both the `pytesseract` Python package and the Tesseract executable on `PATH`. Install Tesseract separately on Windows and check `tesseract --version`. Without it, OCR-dependent files return an actionable error.

## JSON response

`POST /extract` returns a stable JSON structure. Values below are illustrative, not a measured processing run:

```json
{
  "document_id": "e9d551ef-4e9b-4b21-baaa-b29ac15f3e00",
  "invoice": {
    "supplier_name": "ABC Supplies LLC",
    "invoice_number": "INV-1042",
    "invoice_date": "2026-09-15",
    "due_date": "2026-10-15",
    "currency": "AED",
    "subtotal": "1000.00",
    "tax_amount": "50.00",
    "total_amount": "1050.00",
    "line_items": [],
    "field_status": {"due_date": "extracted"},
    "source_pages": {}
  },
  "validation": {
    "status": "review_required",
    "warnings": ["Missing important field: supplier name"],
    "errors": [],
    "checks_passed": ["totals:reconcile"],
    "checks_failed": ["required:supplier_name"],
    "human_review_required": true
  },
  "processing_status": "completed",
  "processing_errors": [],
  "metadata": {"extraction_mode": "demo", "text_source": "digital_pdf", "elapsed_ms": 20.0, "page_count": 1}
}
```

`validated` means implemented checks passed (text read by OCR is never reported as `validated`; see below); `review_required` means key fields/checks need review; `failed` is reserved for a hard processing/business error. A discrepancy is not a fraud determination. Missing fields remain null rather than being invented.

## Evaluation

```powershell
python -m invoiceiq.evaluation
```

The output reports per-field exact or numeric-within-0.02 accuracy, complete-invoice accuracy, financial reconciliation accuracy (including false reconciliation acceptance/rejection), validation classification (false acceptance of review-required invoices and false review of valid invoices), schema validity, end-to-end fixture success, and measured local latency. API cost is not applicable because this evaluation calls only the deterministic parser. Results are written to ignored file `evaluation/results/latest.json`.

### Stress evaluation

```powershell
python -m evaluation.stress
```

Perturbs the valid fixtures (layout noise, corrupted totals, ambiguous dates) and round-trips them through degraded images and Tesseract. It reports wrong-values-marked-`validated` ("unsafe acceptance"). Findings and known gaps are in `evaluation/STRESS_REPORT.md`; it is separate from the main evaluation, which is unchanged.

The current 46-fixture set has 8 valid and 38 review-required cases under today's validation rules. The original 30 fixtures all omit the now-required customer name; their historical labels are preserved, and the 22 old `known_valid` labels are disclosed as conflicts rather than counted as valid acceptance. The additional 16 cases include 8 complete valid invoices and 8 invalid/review cases.

This comparison measures a deterministic parser ablation on synthetic labeled text only. It does not measure live model performance, OCR, broad layout generalization, or real-world accuracy. The baseline deliberately omits due date and discount. The improved configuration extracts them where present; this is not an LLM prompt comparison. The latest recorded run is in `evaluation/REPORT.md`; rerun the command above to refresh it.

## Tests

```powershell
pytest -q
```

Install with `requirements-dev.txt` (adds pytest/httpx). `constraints.txt` holds the exact versions the tests were run against: `pip install -r requirements-dev.txt -c constraints.txt`. CI (`.github/workflows/tests.yml`) runs the suite offline in demo mode.

All tests run offline with generated PDFs and no provider key (227 passing on Python 3.13, Linux, Tesseract 5.3.4). The API-module hang seen on the original Windows machine did not reproduce on Linux; if it recurs, run `pytest tests/test_api.py -x -v` under a shell timeout and check for an inherited `INVOICEIQ_DEMO_MODE`/`OPENAI_API_KEY`. `tests/test_golden.py` locks the parser and validation outputs for every fixture (regenerate with `python tests/golden/generate_golden.py` only for an intended, reviewed behaviour change). `tests/test_live_mocked.py` exercises the live OpenAI code paths with a stubbed client; this checks our wiring, not that the real API accepts the requests. Live provider execution has still never been run.

## Controlled review tools and MCP

`POST /review` runs allowlisted Python functions for validation, total calculation, and missing-field flags. In demo mode the workflow executes these tools deterministically. With OpenAI live mode it exposes a strict named tool set through the Responses API, validates invoice arguments using Pydantic, bounds tool rounds/calls, and feeds actual Python tool results back for a concise summary. Inputs are validated; invoice values are preserved. For routine arithmetic, deterministic Python is preferable to asking a model to calculate.

MCP exposes `validate_structured_invoice`, `calculate_invoice_total`, and `list_missing_invoice_fields` over stdio. Launch in a separate terminal:

```powershell
python -m invoiceiq.mcp_server
```

Configure an MCP-compatible host to launch this command using the project virtual environment. Example: call `calculate_invoice_total` with `{"subtotal": 1000, "tax": 50, "discount": 0}` and receive `{"calculated_total":"1050"}`. Tools operate only on caller-supplied structured fields; there is no arbitrary file or external-system access. MCP is a tool protocol for compatible clients, separate from HTTP REST, and is not connected to Streamlit. This environment has no preconfigured MCP client, so a client handshake remains to be tested.

With the SDK CLI installed, the official development inspector can launch the server with `mcp dev invoiceiq/mcp_server.py`. Run that from the repository root inside the project virtual environment.

## Limitations

- The demo parser uses reusable label and table heuristics. Unusual layouts, OCR errors, unlabelled fields, and complex tax/discount structures can still require human review; demo output is not a measure of real-world model accuracy.
- OCR-derived results are always routed to human review (`review_required`, check `source:ocr_unverified`) because a misread name or identifier still passes the presence checks. Values are not changed. This is applied by `invoiceiq/services/source_policy.py` after validation; the validation rules themselves are unchanged.
- `source_pages` is best-effort text matching of the extracted value against page text; it is not a bounding box, and values that do not appear verbatim (for example after normalisation) get no entry.
- Amounts that could be misread (decimal commas such as `57,75`, space-grouped thousands such as `1 050.00`, letters inside numbers such as `252.O0`) are reported as `uncertain` instead of being parsed. The parser does not interpret European number formats, so those invoices need human review.
- Because OCR results always require review, the tool cannot fully automate scanned invoices. Tesseract word confidences now add field-level warnings (default threshold 80, `OCR_CONFIDENCE_THRESHOLD`), but they miss about 1 in 4 misreads in our synthetic study (4 of 17 were read with confidence 92+), so the blanket review rule stays.
- Extra checks (added after the stress evaluation): line items must add up to the subtotal (`line_items:sum_to_subtotal`), and key fields must appear in the document text (`grounding:<field>`), which catches values a model invented. Both only add warnings or send an invoice to review; they never change a value. The line-item check is thinly covered by the fixtures (2 of 46 have line items).
- Live mode sends the model a reduced schema (`InvoiceExtraction`, without the free-form `field_status` and `source_pages` dictionaries) because OpenAI strict mode rejects open dictionaries. This is linted locally but still unverified against the real API.
- `failed` status is reserved but not currently produced by the validation rules, which only emit `validated` or `review_required`.
- OCR quality depends on scan quality/Tesseract language packs; Arabic is not configured by default.
- The 46 fixtures are synthetic text, not a representative sample of real invoices or varied scanned PDFs. No real model metrics are recorded; OCR was only measured on synthetic renders (stress evaluation).
- Live OpenAI extraction is implemented but requires credentials and was not run in this environment.
- Live LLM extraction/tool calling requires credentials and was not exercised in this environment.
- No database, authentication, retention policy, production hardening, accounting integrations, or compliance claim. Uploaded data is not intentionally persisted by the application.
