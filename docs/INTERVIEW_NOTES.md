# Interview and portfolio notes

Prep notes for talking about InvoiceIQ. Not part of the product documentation.

## How to describe the project honestly
- It is a prototype and an assistive review tool, not a production system.
- Say what is measured and what is not: the 46-invoice evaluation is synthetic; OCR was measured on synthetic renders; live OpenAI extraction has not been run against the real API.
- Be ready to say how it was built, including AI-assisted development, and to explain any module (see `CODE_WALKTHROUGH.md`).

## Five-minute walkthrough

1. Trace upload → extraction → Pydantic → independent arithmetic checks in the architecture diagram.
2. Start API and Streamlit in demo mode, upload a user-created PDF with the labeled format, and inspect the response.
3. Make the total inconsistent and show it is flagged but unchanged.
4. Open `/docs`; run fixture evaluation and describe its boundaries.
5. Explain provider and OCR boundaries, deterministic tools, MCP tools, and what representative evaluation/data controls production needs.

## Likely questions and concise answers

1. **Why validate totals outside an LLM?** Arithmetic is deterministic and testable; the model extracts candidate values but does not decide reconciliation.
2. **How do you avoid invented dates?** Missing/uncertain fields are null by contract and represented as missing.
3. **How are scans handled?** Try PDF text first, then render pages and use Tesseract when installed.
4. **What if the provider fails?** One bounded SDK request surfaces an error; output is not mislabeled demo data.
5. **What does `review_required` mean?** Fields are incomplete or a consistency check needs a human to inspect the source.
6. **What does evaluation establish?** Only measured behavior on included synthetic text fixtures, not model or OCR accuracy.
7. **Why Pydantic?** A single typed contract validates provider output, API data, and tool arguments.
8. **How are tools controlled?** Only allowlisted functions run; no arbitrary code or amount mutation is possible.
9. **REST versus MCP?** REST serves HTTP application requests; MCP describes callable tools to compatible clients; functions can be shared.
10. **What is needed for production?** Auth, retention controls, security review, representative multilingual evaluation, observability, deployment hardening, and human workflow integration.

11. **What did you do to test it beyond unit tests?** I wrote a stress evaluation (`evaluation/stress.py`) that perturbs valid invoices and round-trips them through degraded images and Tesseract. It found two real weaknesses: garbled amounts were read leniently (`57,75` became 57) and OCR misreads of company names passed validation. I fixed both and locked the fixes in with tests.
12. **Why are OCR invoices never `validated`?** Validation checks that a name exists and that arithmetic reconciles. It cannot detect that OCR read `LLC` as `LLG`. Routing OCR results to human review is the safe behaviour for an assistive tool.
13. **How do you know the parser change didn't break anything?** Golden-snapshot tests lock the parser and validation output for all 46 fixtures in both configurations; they passed unchanged.
14. **What would you do next?** Run the live OpenAI path against real invoices, use Tesseract confidences so only low-confidence fields need review, and evaluate on anonymized real invoices.
