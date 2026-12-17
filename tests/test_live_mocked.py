"""Live-mode code paths exercised with a stubbed OpenAI client: no network, no key, no cost.

These verify our wiring (request shape, error handling, allowlist and bounds).
They do NOT prove the real OpenAI API accepts these requests; that needs one
supervised live run (see README).
"""
import json
from types import SimpleNamespace

import pytest

import invoiceiq.agent as agent
import invoiceiq.services.extraction as extraction
from invoiceiq.models import FieldStatus, Invoice, InvoiceExtraction

LIVE = SimpleNamespace(live_llm=True, api_key="test-key-not-real", model="test-model", max_document_chars=50, demo_mode=False)


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(extraction, "get_settings", lambda: LIVE)
    monkeypatch.setattr(agent, "get_settings", lambda: LIVE)
    return monkeypatch


def fake_openai(monkeypatch, parse=None, create=None, record=None):
    class FakeClient:
        def __init__(self, **kwargs):
            if record is not None:
                record["client_kwargs"] = kwargs
            self.responses = SimpleNamespace(parse=parse, create=create)
    monkeypatch.setattr("openai.OpenAI", FakeClient)


def test_live_extraction_request_shape_and_status_backfill(live):
    seen = {}

    def parse(**kwargs):
        seen.update(kwargs)
        return SimpleNamespace(output_parsed=InvoiceExtraction(supplier_name="Acme", total_amount="10"))

    fake_openai(live, parse=parse, record=seen)
    invoice, mode = extraction.extract_invoice("x" * 200)
    assert mode == "openai"
    assert seen["model"] == "test-model"
    assert seen["text_format"] is InvoiceExtraction
    assert seen["input"][0]["content"] == extraction.SYSTEM_PROMPT
    assert len(seen["input"][1]["content"]) == 50  # truncated to max_document_chars
    assert seen["client_kwargs"]["timeout"] == 30.0 and seen["client_kwargs"]["max_retries"] == 1
    assert invoice.field_status["supplier_name"] == FieldStatus.extracted
    assert invoice.field_status["invoice_number"] == FieldStatus.missing


def test_live_failure_is_not_downgraded_to_demo(live):
    def parse(**kwargs):
        raise TimeoutError("provider down; secret-detail")

    fake_openai(live, parse=parse)
    with pytest.raises(RuntimeError) as exc:
        extraction.extract_invoice("Supplier: Acme LLC")
    assert "secret-detail" not in str(exc.value)


def test_live_empty_parse_result_is_an_error(live):
    fake_openai(live, parse=lambda **k: SimpleNamespace(output_parsed=None))
    with pytest.raises(RuntimeError):
        extraction.extract_invoice("Supplier: Acme LLC")


def test_api_maps_provider_failure_to_502_without_leaking(live, monkeypatch):
    from fastapi.testclient import TestClient
    import pymupdf
    from invoiceiq.api import app

    def parse(**kwargs):
        raise ConnectionError("internal-host:443")

    fake_openai(live, parse=parse)
    monkeypatch.setattr("invoiceiq.service.extract_invoice", extraction.extract_invoice)
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Supplier: Acme LLC")
    response = TestClient(app).post("/extract", files={"file": ("a.pdf", doc.tobytes(), "application/pdf")})
    assert response.status_code == 502
    assert "internal-host" not in response.text


def call(name, args, call_id="c1"):
    return SimpleNamespace(type="function_call", name=name, arguments=json.dumps(args), call_id=call_id)


def response(output=(), text="", rid="r1"):
    return SimpleNamespace(output=list(output), output_text=text, id=rid)


INVOICE = Invoice(supplier_name="Acme", customer_name="Buyer", invoice_number="1", invoice_date="2026-01-01",
                  currency="AED", subtotal="100", tax_amount="5", total_amount="999")


def test_live_review_runs_tool_then_summarizes_and_validation_uses_real_invoice(live):
    # The model passes a *different* invoice to the tool; results must still describe the real one.
    forged = Invoice.model_validate({**INVOICE.model_dump(mode="json"), "total_amount": "105"}).model_dump(mode="json")
    replies = iter([response([call("validate_invoice", {"invoice": forged})]), response(text="Looks fine.", rid="r2")])
    fake_openai(live, create=lambda **k: next(replies))
    result = agent.review_invoice(INVOICE)
    assert result["mode"] == "openai_tool_calling"
    assert result["summary"] == "Looks fine."
    assert result["validation"]["status"] == "review_required"  # real invoice total is 999, not 105
    assert "totals:reconcile" in result["validation"]["checks_failed"]
    assert "totals:reconcile" in result["tool_results"][0]["result"]["checks_failed"]  # tool ran on the real invoice, not the forged one


def test_live_review_calculate_totals_ignores_model_supplied_amounts(live):
    replies = iter([response([call("calculate_totals", {"subtotal": 1, "tax_amount": 1, "discount": 0})]), response(text="ok", rid="r2")])
    fake_openai(live, create=lambda **k: next(replies))
    result = agent.review_invoice(INVOICE)
    assert result["tool_results"][0]["result"]["computed_total"] == "105"  # 100 + 5 from the real invoice, not 1 + 1


def test_live_review_rejects_tool_outside_allowlist(live):
    fake_openai(live, create=lambda **k: response([call("run_shell", {})]))
    with pytest.raises(ValueError, match="allowlist"):
        agent.review_invoice(INVOICE)


def test_live_review_rejects_malformed_arguments(live):
    bad = SimpleNamespace(type="function_call", name="validate_invoice", arguments="{not json", call_id="c1")
    fake_openai(live, create=lambda **k: response([bad]))
    with pytest.raises(ValueError, match="malformed"):
        agent.review_invoice(INVOICE)


def test_live_review_is_bounded_by_max_rounds(live):
    calls = {"n": 0}

    def create(**kwargs):
        calls["n"] += 1
        return response([call("calculate_totals", {"subtotal": 1, "tax_amount": 1, "discount": None})])

    fake_openai(live, create=create)
    agent.review_invoice(INVOICE)
    assert calls["n"] == 1 + agent.MAX_TOOL_ROUNDS
