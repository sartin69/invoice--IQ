"""The live-mode schema must satisfy OpenAI strict structured outputs, which we cannot call in CI.

These tests lint the schema locally against the rules we know about, so a regression (for example adding a
free-form dict field) fails here instead of on the first real API call. They do NOT prove the API accepts it;
that needs the live test.
"""
from decimal import Decimal

import pytest
from openai.lib._pydantic import to_strict_json_schema

from invoiceiq.models import Invoice, InvoiceExtraction
import invoiceiq.services.extraction as extraction


def _objects(node, defs):
    if isinstance(node, dict):
        if "$ref" in node:
            yield from _objects(defs[node["$ref"].split("/")[-1]], defs)
        if node.get("type") == "object" or "properties" in node:
            yield node
        for value in node.values():
            yield from _objects(value, defs)
    elif isinstance(node, list):
        for item in node:
            yield from _objects(item, defs)


def test_strict_schema_builds_and_every_object_is_closed_and_fully_required():
    schema = to_strict_json_schema(InvoiceExtraction)
    seen = list(_objects(schema, schema.get("$defs", {})))
    assert seen
    for obj in seen:
        assert obj.get("additionalProperties") is False, obj          # no free-form dictionaries
        assert set(obj["properties"]) == set(obj.get("required", [])), obj  # strict mode requires every key


def test_extraction_schema_has_no_dict_fields():
    schema = to_strict_json_schema(InvoiceExtraction)
    assert "field_status" not in schema["properties"] and "source_pages" not in schema["properties"]


def test_extraction_fields_are_exactly_invoice_minus_code_owned_fields():
    assert set(InvoiceExtraction.model_fields) == set(Invoice.model_fields) - {"field_status", "source_pages"}


def test_to_invoice_round_trips_values_and_starts_with_empty_code_owned_fields():
    inv = InvoiceExtraction(supplier_name="Acme", total_amount="10.50", line_items=[{"description": "x", "line_total": "10.50"}]).to_invoice()
    assert isinstance(inv, Invoice)
    assert inv.total_amount == Decimal("10.50") and inv.line_items[0].line_total == Decimal("10.50")
    assert inv.field_status == {} and inv.source_pages == {}


def test_prompt_does_not_ask_model_for_field_status_or_provenance():
    assert "field_status" not in extraction.SYSTEM_PROMPT and "source_pages" not in extraction.SYSTEM_PROMPT


def test_public_invoice_contract_is_unchanged():
    assert {"field_status", "source_pages"} <= set(Invoice.model_fields)


def test_old_invoice_schema_would_fail_the_lint():
    """Guards the guard: the previous live schema really did contain open dictionaries."""
    schema = to_strict_json_schema(Invoice)
    assert any(obj.get("additionalProperties") is not False for obj in _objects(schema, schema.get("$defs", {})))
