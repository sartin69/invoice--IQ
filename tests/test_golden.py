"""Characterization tests: lock current parser and validation behaviour on all fixtures.

Snapshots were generated from the code as it was before the improvements branch.
If one of these fails, behaviour changed; review the diff before regenerating
with tests/golden/generate_golden.py.
"""
import json
from pathlib import Path

import pytest

from invoiceiq.evaluation import run_evaluation
from invoiceiq.services.extraction import demo_extract
from invoiceiq.services.validation import validate_invoice

GOLDEN = Path(__file__).parent / "golden"
FIXTURES = Path(__file__).parents[1] / "evaluation" / "fixtures.jsonl"
SNAPSHOT = json.loads((GOLDEN / "parser_validation_golden.json").read_text(encoding="utf-8"))
CASES = [json.loads(r.lstrip("﻿")) for r in FIXTURES.read_text(encoding="utf-8").splitlines() if r.strip()]


@pytest.mark.parametrize("config", ["baseline", "improved"])
@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_parser_and_validation_match_golden(case, config):
    invoice = demo_extract(case["text"], config)
    expected = SNAPSHOT[f"{case['id']}::{config}"]
    assert invoice.model_dump(mode="json", exclude={"source_pages"}) == expected["invoice"]
    assert validate_invoice(invoice).model_dump(mode="json") == expected["validation"]


def test_snapshot_covers_every_fixture():
    assert len(SNAPSHOT) == len(CASES) * 2


def test_evaluation_metrics_match_golden(tmp_path, monkeypatch):
    import invoiceiq.evaluation as evaluation
    monkeypatch.setattr(evaluation, "RESULTS", tmp_path)  # never touch evaluation/results
    result = run_evaluation()
    for config in result["configurations"].values():
        config.pop("average_latency_ms", None)
    golden = json.loads((GOLDEN / "evaluation_golden.json").read_text(encoding="utf-8"))
    assert result == golden
