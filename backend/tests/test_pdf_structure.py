"""PDF text keeps its structure: headings, whole sentences across wrapped lines, and table rows."""

import os

from app.layer import _unit_name
from app.parsing import _pdf_structure, parse_file

PDFS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                    "data", "sample", "pdf_reports")


def _parse(name):
    with open(os.path.join(PDFS, name), "rb") as fh:
        return parse_file(name, fh.read()).text


def test_pdf_headings_and_wrapped_sentences():
    text = _parse("r04-learnloop-parent-nudges-retrospective.pdf")
    assert "## Why we stopped" in text and "## Lessons" in text
    assert "WhatsApp also flagged the number for bulk messaging." in text  # wrapped line joined
    assert "- Send weekly, not daily." in text


def test_pdf_table_rows_stay_together():
    text = _parse("r10-greenhaul-fleet-metrics-oct-2026.pdf")
    assert "| Deliveries | 1,240 | 980 |" in text


def test_structure_keeps_labelled_lines_separate():
    raw = "Actions\nAction: Anand Rao to replace the batteries by 20 December 2026.\nAction: Vignesh Kumar to send the log."
    out = _pdf_structure(raw)
    assert "## Actions" in out
    assert "\nAction: Vignesh Kumar" in out


def test_unit_names_drop_time_phrases_only():
    assert _unit_name("the depot charging schedule from now on") == "depot charging schedule"
    assert _unit_name("maker lab booking sheet since March 2026") == "maker lab booking sheet"
    assert _unit_name("sign-off on purchases") == "sign-off on purchases"
