"""Rebuild the two DOCX sample files from their Markdown sources (keeps the binaries reproducible).

    python data/sample/make_docx.py
"""
import re
import sys
from pathlib import Path

import docx

HERE = Path(__file__).parent / "seed"
SOURCES = ["vitallink-04-field-report-telemetry-fix", "greenhaul-03-pause-retrospective"]


def build(name: str) -> None:
    src = Path(__file__).parent / "docx-src" / f"{name}.md"
    d = docx.Document()
    for line in src.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        m = re.match(r"^(#{1,3})\s+(.*)", line)
        if m:
            d.add_heading(m.group(2), level=len(m.group(1)))
        elif re.match(r"^\s*(?:-|\d+\.)\s+", line):
            style = "List Number" if re.match(r"^\s*\d+\.", line) else "List Bullet"
            d.add_paragraph(re.sub(r"^\s*(?:-|\d+\.)\s+", "", line), style=style)
        else:
            d.add_paragraph(line.lstrip("> ").strip())
    core = d.core_properties
    core.author, core.title = "Echo sample data (fictional)", name
    d.save(HERE / f"{name}.docx")


if __name__ == "__main__":
    for n in (sys.argv[1:] or SOURCES):
        build(n)
        print("built", n)
