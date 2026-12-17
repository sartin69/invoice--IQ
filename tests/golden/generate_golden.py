"""Regenerate golden snapshots of current behaviour. Run only when a behaviour change is intended and reviewed:
    python tests/golden/generate_golden.py
"""
import json
from pathlib import Path

from invoiceiq.evaluation import FIXTURES
from invoiceiq.services.extraction import demo_extract
from invoiceiq.services.validation import validate_invoice

OUT = Path(__file__).with_name("parser_validation_golden.json")


def snapshot() -> dict:
    cases = [json.loads(r.lstrip("﻿")) for r in FIXTURES.read_text(encoding="utf-8").splitlines() if r.strip()]
    result = {}
    for case in cases:
        for config in ("baseline", "improved"):
            inv = demo_extract(case["text"], config)
            val = validate_invoice(inv)
            result[f"{case['id']}::{config}"] = {
                "invoice": inv.model_dump(mode="json", exclude={"source_pages"}),
                "validation": val.model_dump(mode="json"),
            }
    return result


if __name__ == "__main__":
    OUT.write_text(json.dumps(snapshot(), indent=1, sort_keys=True), encoding="utf-8")
    print(f"wrote {OUT} ({len(snapshot())} entries)")
