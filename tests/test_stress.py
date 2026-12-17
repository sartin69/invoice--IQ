"""Regression guards for the stress evaluation (evaluation/stress.py).

They lock in behaviour that is currently SAFE. Known gaps (see evaluation/STRESS_REPORT.md)
are deliberately not asserted so they stay visible rather than hidden.
"""
import shutil

import pytest

from evaluation.stress import ocr_round_trip, text_perturbations

RESULT = text_perturbations()
PER = RESULT["per_perturbation"]


@pytest.mark.parametrize("name", ["blank_lines", "tabs_and_trailing_space", "uppercase_labels", "page_marker_and_footer", "prompt_injection_line"])
def test_benign_layout_noise_does_not_change_extraction(name):
    assert PER[name]["pass"] == PER[name]["cases"] > 0


@pytest.mark.parametrize("name", ["total_one_digit_misread", "ambiguous_numeric_date", "conflicting_second_total", "total_line_missing"])
def test_clear_corruptions_are_routed_to_review(name):
    assert PER[name]["pass"] == PER[name]["cases"] > 0


def test_no_text_perturbation_yields_wrong_values_marked_validated():
    assert RESULT["total_unsafe_acceptance"] == 0


@pytest.fixture(scope="module")
def ocr():
    return ocr_round_trip()


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract not installed")
@pytest.mark.parametrize("kind", ["clean", "blur", "jpeg_q20"])
def test_ocr_round_trip_on_mild_degradation_is_exact(ocr, kind):
    stats = ocr[kind]
    assert stats["ocr_failed"] == 0
    assert stats["fields_all_correct"] == stats["cases"]
