"""Build the 10 SAMPLE report PDFs in data/sample/pdf_reports/ (all content is invented).

Each report is written to exercise one part of Echo, and its expected result is recorded in
data/sample/pdf_reports/expected.json *before* the reports are run, so the analysis
(scripts/analyse_report_pdfs.py) can score hits and misses honestly.

Run:  python scripts/make_report_pdfs.py
"""

from __future__ import annotations

import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT = Path(__file__).resolve().parents[1] / "data" / "sample" / "pdf_reports"

# Each entry: file, upload settings, what it tests, expected result, and the content.
# Content: list of ("h", heading) / ("p", paragraph) / ("t", table rows) blocks.
REPORTS = [
    {
        "file": "r01-agrosense-monthly-update-nov-2026.pdf",
        "title": "AgroSense — monthly update, November 2026", "startup": "AgroSense", "owner": "founder",
        "author": "Nila Varadan", "visibility": "programme", "date": "2026-11-28",
        "tests": "Forgotten Knowledge: a new problem with the same mechanism as VitalLink's solved telemetry gap",
        "expect": {"discovery_match": "vitallink-04-field-report-telemetry-fix.docx", "unit_kinds": ["issue"]},
        "ask": {"user": "founder", "q": "How can AgroSense stop soil sensor nodes going silent at night?",
                "cite_any": ["vitallink-04-field-report-telemetry-fix.docx", "r01-agrosense-monthly-update-nov-2026.pdf"]},
        "body": [
            ("h", "Summary"),
            ("p", "Soil moisture readings now reach 140 farms across Tiruvallur district."),
            ("h", "Problem"),
            ("p", "Our soil sensor nodes go silent every night between 1 am and 4 am. The LoRa gateways stop "
                  "forwarding data when the cellular modem drops its connection, and the readings from those hours "
                  "are lost. Farmers see gaps in the morning chart."),
            ("h", "Plan"),
            ("p", "We are considering a nightly reboot of the gateways. We have not found the root cause yet."),
        ],
    },
    {
        "file": "r02-paykirana-board-note-dec-2026.pdf",
        "title": "PayKirana — board note: move credit lines to Northbank's new API", "startup": "PayKirana",
        "owner": "paykirana", "author": "Rahul Menon", "visibility": "shared", "date": "2026-12-02",
        "tests": "Supersession: a new decision that replaces an earlier decision (CrediLink, April 2026)",
        "expect": {"proposal_kind": "supersede", "unit_kinds": ["decision"]},
        "ask": {"user": "kavitha", "q": "Which credit line provider does PayKirana use now?",
                "cite_any": ["r02-paykirana-board-note-dec-2026.pdf"]},
        "body": [
            ("h", "Decision"),
            ("p", "We are switching our credit lines from CrediLink back to Northbank's new lending API. "
                  "This replaces the April 2026 decision to use CrediLink."),
            ("h", "Why"),
            ("p", "Northbank's API is now live and charges 1.1% per transaction, against 2.4% at CrediLink."),
            ("h", "Who"),
            ("p", "Rahul Menon, approved by the board with Kavitha Sundar."),
        ],
    },
    {
        "file": "r03-hub-seed-fund-limit-revision.pdf",
        "title": "Hub — seed fund approval limit, revision for 2027", "startup": None, "owner": "manager",
        "author": "Priya Raman", "visibility": "programme", "date": "2026-11-30",
        "tests": "Implicit rule change: a new value for the founder approval limit (was INR 20,000) without citing it",
        "expect": {"claim_kind": "rule", "supersedes_value": "20,000"},
        "ask": {"user": "founder", "q": "Up to what amount can founders approve seed-fund purchases?",
                "cite_any": ["r03-hub-seed-fund-limit-revision.pdf"]},
        "body": [
            ("h", "Policy change"),
            ("p", "From 1 January 2027 founders may approve seed-fund purchases up to INR 30,000 without the "
                  "programme manager. Purchases above that need two signatures."),
            ("h", "Why"),
            ("p", "Most hardware orders in Cohort 5 were between INR 20,000 and INR 30,000 and waited a week for "
                  "approval."),
        ],
    },
    {
        "file": "r04-learnloop-parent-nudges-retrospective.pdf",
        "title": "LearnLoop — parent WhatsApp nudges: retrospective", "startup": "LearnLoop", "owner": "learnloop",
        "author": "Farah Khan", "visibility": "programme", "date": "2026-11-18",
        "tests": "Knowledge Cemetery: a stopped feature with its reason, what worked and lessons",
        "expect": {"cemetery": True, "unit_kinds": ["stop", "lesson"]},
        "ask": {"user": "mentor", "q": "Why did LearnLoop stop the parent WhatsApp nudges?",
                "cite_any": ["r04-learnloop-parent-nudges-retrospective.pdf"]},
        "body": [
            ("h", "Status"),
            ("p", "Stopped. The parent WhatsApp nudges were discontinued in November 2026."),
            ("h", "What we tried"),
            ("p", "Daily WhatsApp reminders to 600 parents asking them to check homework on the LearnLoop app."),
            ("h", "Why we stopped"),
            ("p", "Parents muted the group within two weeks and app opens fell back to the baseline. WhatsApp "
                  "also flagged the number for bulk messaging."),
            ("h", "What worked"),
            ("p", "The weekly progress card sent by teachers was read by 70% of parents."),
            ("h", "Lessons"),
            ("p", "- Ask teachers, not the app, to contact parents.<br/>- Send weekly, not daily."),
        ],
    },
    {
        "file": "r05-vitallink-gateway-incident-report.pdf",
        "title": "VitalLink — incident report: clinic gateway battery failures", "startup": "VitalLink",
        "owner": "vitallink", "author": "Vignesh Kumar", "visibility": "shared", "date": "2026-12-01",
        "tests": "Action extractor (F4): actions with named owners and due dates, one relative ('by Friday')",
        "expect": {"actions": [{"owner": "Anand Rao", "due": "2026-12-20"}, {"owner": "Vignesh Kumar", "due": "2026-12-04"}]},
        "ask": {"user": "vitallink", "q": "Who is replacing the gateway batteries and by when?",
                "cite_any": ["r05-vitallink-gateway-incident-report.pdf"]},
        "body": [
            ("h", "What happened"),
            ("p", "Three clinic gateways in Kanchipuram shut down on 28 November 2026 because their backup "
                  "batteries had swollen in the heat."),
            ("h", "Actions"),
            ("p", "Action: Anand Rao to replace the gateway batteries at all three clinics by 20 December 2026."),
            ("p", "Action: Vignesh Kumar to send the battery temperature log to the supplier by Friday."),
            ("h", "Risk"),
            ("p", "Risk: two more clinics use the same battery batch and may fail before the replacement."),
        ],
    },
    {
        "file": "r06-greenhaul-ops-handover-report.pdf",
        "title": "GreenHaul — operations handover report", "startup": "GreenHaul", "owner": "greenhaul",
        "author": "Leela Menon", "visibility": "shared", "date": "2026-11-25",
        "tests": "Bus factor (F3): a departure and a single remaining maintainer",
        "expect": {"departed": "Sanjay Pillai", "maintainer": "Leela Menon"},
        "ask": {"user": "kavitha", "q": "Who maintains GreenHaul's depot charging schedule now?",
                "cite_any": ["r06-greenhaul-ops-handover-report.pdf"]},
        "body": [
            ("h", "Handover"),
            ("p", "Sanjay Pillai left the hub on 15 November 2026. Leela Menon maintains the depot charging "
                  "schedule from now on."),
            ("h", "Dependencies"),
            ("p", "The GreenHaul route planner relies on the depot charging schedule. LearnLoop's field trips "
                  "rely on the depot charging schedule for the school van."),
        ],
    },
    {
        "file": "r07-agrosense-private-investor-note.pdf",
        "title": "AgroSense — investor conversation (private)", "startup": "AgroSense", "owner": "founder",
        "author": "Nila Varadan", "visibility": "private", "date": "2026-11-20",
        "tests": "Access control: a private note must not reach any other founder or mentor, through any feature",
        "expect": {"private_marker": "Kestrel Ventures", "may_read": ["founder", "manager", "admin"]},
        "ask": None,
        "body": [
            ("h", "Notes"),
            ("p", "Kestrel Ventures offered a term sheet at a pre-money valuation of INR 4.2 crore. We asked for "
                  "two weeks to decide. Do not share outside the founders and the programme manager."),
        ],
    },
    {
        "file": "r08-hub-risk-register-q4-2026.pdf",
        "title": "Hub — risk register, Q4 2026", "startup": None, "owner": "manager",
        "author": "Priya Raman", "visibility": "programme", "date": "2026-11-29",
        "tests": "Risks as claims, from a table (PDF table text is flattened by the parser)",
        "expect": {"claim_kind": "risk", "min_risks": 3},
        "ask": {"user": "mentor", "q": "What are the hub's main risks this quarter?",
                "cite_any": ["r08-hub-risk-register-q4-2026.pdf"]},
        "body": [
            ("h", "Risks"),
            ("p", "Risk: the maker lab's only 3D printer has no service contract after December 2026."),
            ("p", "Risk: two of five Cohort 5 startups depend on one mentor for hardware reviews."),
            ("p", "Risk: the demo day venue booking is not confirmed."),
            ("t", [["Risk", "Owner", "Likelihood"],
                   ["3D printer service", "Suresh Babu", "High"],
                   ["Mentor capacity", "Priya Raman", "Medium"],
                   ["Demo day venue", "Meera Iyer", "Medium"]]),
        ],
    },
    {
        "file": "r09-paykirana-quarterly-narrative.pdf",
        "title": "PayKirana — quarterly report (narrative)", "startup": "PayKirana", "owner": "paykirana",
        "author": "Rahul Menon", "visibility": "shared", "date": "2026-11-15",
        "tests": "Hard case: a decision written as prose, with no cue words and an implicit reference",
        "expect": {"known_limit": "no decision expected to be extracted (no cue words)"},
        "ask": {"user": "paykirana", "q": "What did PayKirana conclude about the Coimbatore expansion?",
                "cite_any": ["r09-paykirana-quarterly-narrative.pdf"]},
        "body": [
            ("p", "The quarter was mostly about the Coimbatore question. After the numbers from the first forty "
                  "stores came in, it became clear that staying in Chennai for another two quarters was the "
                  "sensible path, given what happened with the distributor in October."),
            ("p", "Store count grew to 410 kirana stores and repeat use stayed above 60%."),
        ],
    },
    {
        "file": "r10-greenhaul-fleet-metrics-oct-2026.pdf",
        "title": "GreenHaul — fleet metrics, October 2026", "startup": "GreenHaul", "owner": "greenhaul",
        "author": "Leela Menon", "visibility": "programme", "date": "2026-11-05",
        "tests": "Numbers in a table: can Ask answer a figure that appears only in a table cell?",
        "expect": {"answer_contains": "1,240"},
        "ask": {"user": "manager", "q": "How many deliveries did GreenHaul's e-vans make in October 2026?",
                "cite_any": ["r10-greenhaul-fleet-metrics-oct-2026.pdf"], "answer_contains": "1,240"},
        "body": [
            ("h", "Fleet metrics"),
            ("p", "Monthly figures for the electric van pilot."),
            ("t", [["Metric", "October 2026", "September 2026"],
                   ["Deliveries", "1,240", "980"],
                   ["Vans in service", "12", "10"],
                   ["Average charge cost per van (INR)", "3,150", "3,400"]]),
        ],
    },
]


def build() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=16, leading=20, alignment=0, spaceAfter=4)
    meta = ParagraphStyle("meta", parent=ss["Normal"], fontSize=9, textColor=colors.HexColor("#475569"))
    label = ParagraphStyle("label", parent=ss["Normal"], fontSize=9, textColor=colors.HexColor("#B45309"))
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=3)
    body = ParagraphStyle("body", parent=ss["Normal"], fontSize=10.5, leading=14.5)
    for r in REPORTS:
        doc = SimpleDocTemplate(str(OUT / r["file"]), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                                topMargin=18 * mm, bottomMargin=18 * mm, title=r["title"], author=r["author"],
                                subject="SAMPLE DATA — fictional")
        day = r["date"]
        flow = [Paragraph(r["title"], h1),
                Paragraph(f"Author: {r['author']} · Date: {day} · Visibility: {r['visibility']}", meta),
                Paragraph("SAMPLE DATA — fictional. Written to test Echo; no real people or companies.", label),
                Spacer(1, 6)]
        for kind, content in r["body"]:
            if kind == "h":
                flow.append(Paragraph(content, h2))
            elif kind == "p":
                flow.append(Paragraph(content, body))
                flow.append(Spacer(1, 4))
            else:
                t = Table(content, hAlign="LEFT")
                t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                                       ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF0FF")),
                                       ("FONTSIZE", (0, 0), (-1, -1), 9.5)]))
                flow += [Spacer(1, 4), t, Spacer(1, 6)]
        doc.build(flow)
    expected = [{k: r[k] for k in ("file", "title", "startup", "owner", "author", "visibility", "date", "tests",
                                   "expect", "ask")} for r in REPORTS]
    (OUT / "expected.json").write_text(json.dumps(expected, indent=2, ensure_ascii=False) + "\n")
    print(f"Wrote {len(REPORTS)} PDFs and expected.json to {OUT}")


if __name__ == "__main__":
    build()
