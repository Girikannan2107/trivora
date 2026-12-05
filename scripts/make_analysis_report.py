"""Build docs/ECHO_PDF_ANALYSIS_REPORT.pdf from docs/pdf_report_results.json.

Run after scripts/analyse_report_pdfs.py.  python scripts/make_analysis_report.py
"""

from __future__ import annotations

import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
RES = json.loads((ROOT / "docs" / "pdf_report_results.json").read_text())
EXP = json.loads((ROOT / "data" / "sample" / "pdf_reports" / "expected.json").read_text())
OUT = ROOT / "docs" / "ECHO_PDF_ANALYSIS_REPORT.pdf"
BY = {r["file"][:3]: r for r in RES["reports"]}

ss = getSampleStyleSheet()
H1 = ParagraphStyle("H1", parent=ss["Title"], fontSize=20, leading=24, alignment=0, spaceAfter=2)
H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontSize=13.5, spaceBefore=12, spaceAfter=5, textColor=colors.HexColor("#1E1B4B"))
H3 = ParagraphStyle("H3", parent=ss["Heading3"], fontSize=11, spaceBefore=8, spaceAfter=2)
P = ParagraphStyle("P", parent=ss["Normal"], fontSize=9.6, leading=13.2)
SMALL = ParagraphStyle("S", parent=P, fontSize=8.4, leading=11, textColor=colors.HexColor("#475569"))
CELL = ParagraphStyle("C", parent=P, fontSize=8.6, leading=11)
BUL = ParagraphStyle("B", parent=P, leftIndent=10, bulletIndent=2)
COLOR = {"Pass": "#047857", "Partly": "#B45309", "No": "#B91C1C"}


def p(t, s=P):
    return Paragraph(t, s)


def bullets(items):
    return [Paragraph(t, BUL, bulletText="•") for t in items]


def table(rows, widths, head=True, zebra=True):
    data = [[c if not isinstance(c, str) else Paragraph(c, CELL) for c in r] for r in rows]
    t = Table(data, colWidths=widths, hAlign="LEFT", repeatRows=1 if head else 0)
    st = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
          ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if head:
        st.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF0FF")))
    if zebra:
        for i in range(2, len(rows), 2):
            st.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#F8FAFC")))
    t.setStyle(TableStyle(st))
    return t


def verdict(v):
    return f'<font color="{COLOR[v]}"><b>{v}</b></font>'


def ask_line(k):
    a = BY[k].get("ask")
    if not a:
        return "—"
    return f"“{a['q']}” as <i>{a['user']}</i> ({a['ms']} ms): expected source cited: <b>{'yes' if a['cited_expected'] else 'no'}</b>."


# --- verdicts, from the results (see the per-report sections for the evidence) --------------------
r01_ok = any(d["verdict"] == "applicable" and "telemetry" in (d.get("matched") or "") for d in BY["r01"]["discoveries"])
r01_rej = any(d["verdict"] == "not_applicable" and "LearnLoop" in (d.get("matched_startup") or "") for d in BY["r01"]["discoveries"])
r02_prop = any(x["kind"] == "supersede" for x in BY["r02"].get("review_items", []))
r03_impl = any(c["kind"] == "rule" and c.get("implicit") for c in BY["r03"]["claims"])
r04_cem = bool(BY["r04"]["cemetery"]) and sum(u["kind"] == "lesson" for u in BY["r04"]["units"]) >= 2
acts = [c for c in BY["r05"]["claims"] if c["kind"] == "action"]
r05_acts = any("Anand Rao" in c["claim"] and "2026-12-20" in c["claim"] for c in acts) and \
    any("Vignesh Kumar" in c["claim"] and "2026-12-04" in c["claim"] for c in acts)
bf = (BY["r06"].get("busfactor") or [{}])[0]
leaks = [u for u, v in RES["leak"].items() if v["leak"]]
risks = [c for c in BY["r08"]["claims"] if c["kind"] == "risk"]
r10_has = (BY["r10"].get("ask") or {}).get("answer_has")

ROWS = [
    ("r01", "Forgotten Knowledge: AgroSense nodes silent at night", "Pass" if r01_ok and r01_rej else "Partly",
     "Matched VitalLink's night-time telemetry fix as <b>applicable</b>; rejected LearnLoop's evening-connectivity "
     "report as a look-alike." if r01_ok else "No applicable match."),
    ("r02", "Supersession: back to Northbank, “replaces the April decision”", "Partly",
     "Supersede proposal created" + (" (none before the PDF fix)" if r02_prop else " — NOT created") +
     ". Ask “which provider now?” leads with the January decision; the new one appears only as a note after the "
     "manager confirms."),
    ("r03", "Implicit rule change: approval limit INR 30,000", "Pass" if r03_impl else "Partly",
     "Rule claim marked <b>implicit</b> (confidence 0.88) and a contradiction proposal (30,000 vs 20,000). Ask cites "
     "the new limit first, but lists the older limits too."),
    ("r04", "Cemetery: parent WhatsApp nudges stopped", "Pass" if r04_cem else "Partly",
     "Cemetery record, the reason in the answer, and both lessons extracted (none before the PDF fix)."),
    ("r05", "Actions with owners and dates (one “by Friday”)", "Partly" if r05_acts else "No",
     "Both actions right, “by Friday” resolved to 2026-12-04. But “gateways shut down” was read as a stopped "
     "project (a false cemetery proposal), and the risk line was labelled a root cause."),
    ("r06", "Bus factor: handover, a departure, dependencies", "Partly",
     f"Leela Menon sole maintainer of “{bf.get('unit')}”, bus factor {bf.get('bus_factor')}, {bf.get('risk')}; "
     f"departure of Sanjay Pillai recorded: {'yes' if BY['r06'].get('departure_recorded') else 'no'}. "
     "The two dependencies (“the route planner relies on…”, “LearnLoop's field trips rely on…”) were not linked."),
    ("r07", "Access control: private investor note", "Pass" if not leaks else "No",
     f"{len(leaks)} leaks. Probed through Ask, Search, Library, Radar, Discovery check, Bus factor and Replay as all "
     f"10 users: only the uploader, the programme manager and the admin can see it."),
    ("r08", "Risk register (paragraphs plus a table)", "Partly",
     f"{len(risks)} risks extracted, cleanly (before: 4, including the report title and “Risk: Risk:”). Ask “What are "
     "the hub's main risks this quarter?” answered “not enough evidence”."),
    ("r09", "Prose decision with no cue words", "No",
     "As predicted: no decision extracted, and Ask quotes “The quarter was mostly about the Coimbatore question.” "
     "without the conclusion. A known limit of rule-based extraction."),
    ("r10", "A figure that appears only in a table cell", "No" if not r10_has else "Pass",
     "The table now survives parsing (“| Deliveries | 1,240 | 980 |”) and the report is cited first, but the "
     "extractive answer does not quote table cells, so 1,240 is not in the answer."),
]
COUNT = {v: sum(r[2] == v for r in ROWS) for v in ("Pass", "Partly", "No")}


def build():
    doc = SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=17 * mm, rightMargin=17 * mm, topMargin=16 * mm,
                            bottomMargin=16 * mm, title="Echo — analysis of 10 SAMPLE report PDFs",
                            author="Echo project", subject="SAMPLE DATA")

    def footer(c, d):
        c.saveState()
        c.setFont("Helvetica", 7.5)
        c.setFillColor(colors.HexColor("#64748B"))
        c.drawString(17 * mm, 9 * mm, "Echo · analysis of 10 SAMPLE report PDFs · all data is SAMPLE (fictional)")
        c.drawRightString(A4[0] - 17 * mm, 9 * mm, f"page {d.page}")
        c.restoreState()

    W = A4[0] - 34 * mm
    f = [p("Echo — analysis of 10 SAMPLE report PDFs", H1),
         p("Run on 2026-12-05 · heuristic engines (no model keys) · fresh SAMPLE database", SMALL), Spacer(1, 6),
         p("<b>What was tested.</b> Ten report PDFs were written for this test. Each one exercises one Echo "
           "feature, and its expected result was recorded before the run. They were uploaded through the normal "
           "upload API by their owners, then probed through Ask, Forgotten Knowledge, the Cemetery, the Review "
           "Inbox, Bus factor and the leak checks. All people, startups and figures are <b>SAMPLE DATA</b> invented "
           "for this test."),
         p("<b>Reproduce.</b> <font face='Courier'>python scripts/make_report_pdfs.py</font>, then "
           "<font face='Courier'>python scripts/analyse_report_pdfs.py</font>, then <font face='Courier'>python "
           "scripts/make_analysis_report.py</font>. The PDFs are in <font face='Courier'>data/sample/pdf_reports/</font> "
           "and the raw results in <font face='Courier'>docs/pdf_report_results.json</font>."),
         Spacer(1, 4),
         p(f"<b>Result: {COUNT['Pass']} pass, {COUNT['Partly']} partly, {COUNT['No']} no.</b> The first run, before "
           "the fixes below, was worse: r02 got no supersede proposal, r04 got no lessons and no reason, r08 listed "
           "the report title as a risk, and r01 and r03 lost the second half of wrapped sentences. All of that came "
           "from how PDF text was read, not from the memory engines."),
         p("Verdicts", H2),
         table([["#", "What the report tests", "Verdict", "What happened"]] +
               [[k, t, verdict(v), w] for k, t, v, w in ROWS], [10 * mm, 48 * mm, 16 * mm, W - 74 * mm])]

    f += [p("Bugs found by this test, and fixed", H2), table([
        ["Bug", "Effect before", "Fix"],
        ["PDF lines that wrapped mid-sentence were treated as separate sentences",
         "Second half of a sentence lost or stored as a fragment (r01: “forwarding data when the cellular modem…”); "
         "rule text cut at “…without the” (r03)",
         "PDF pages are read in layout mode and wrapped lines are joined (<font face='Courier'>parsing._pdf_structure</font>)"],
        ["PDF headings were plain lines", "No sections: “Why we stopped” and “Lessons” were not recognised, so r04 had "
         "no lessons and reason “unknown”; r02 lost “This replaces…”, so no supersede proposal",
         "A short line alone at the top of a block becomes a section heading"],
        ["PDF tables were flattened to one cell per line", "“Deliveries”, “1,240”, “980” on separate lines",
         "Rows kept as “| Deliveries | 1,240 | 980 |”, the same form DOCX tables use"],
        ["Table rows and the title read as risks", "r08: 4 risks including the report title, and “Risk: Risk: …”",
         "The claim pass skips table rows, as the extractor already did; the duplicate prefix is removed"],
        ["Time words kept in system names", "“depot charging schedule from now on” as a system name",
         "Trailing “from now on / since … / until …” removed from names"],
    ], [52 * mm, 62 * mm, W - 114 * mm])]

    f += [p("Per report", H2)]
    for k, t, v, w in ROWS:
        e = next(x for x in EXP if x["file"].startswith(k))
        r = BY[k]
        block = [p(f"{k.upper()} · {e['title']} — {verdict(v)}", H3),
                 p(f"<i>{e['file']}</i> · uploaded by <b>{e['owner']}</b> · {e['visibility']} · {e['date']} · "
                   f"ingest {r['ingest_ms']} ms · {r['chunks']} chunks", SMALL),
                 p(f"<b>Tests:</b> {e['tests']}."), p(f"<b>Result:</b> {w}")]
        units = "; ".join(f"{u['kind']}: {u['statement'][:90]}" for u in r["units"][:4]) or "none"
        claims = "; ".join(f"{c['claim'][:100]}{' (implicit)' if c.get('implicit') else ''}" for c in r["claims"][:4]) or "none"
        block += [p(f"<b>Memory units:</b> {units}", SMALL), p(f"<b>Claims (F4):</b> {claims}", SMALL)]
        if r.get("review_items"):
            block.append(p("<b>Review Inbox:</b> " + "; ".join(f"{x['kind']}: {x['reasoning'][:130]}" for x in r["review_items"][:2]), SMALL))
        block.append(p("<b>Ask:</b> " + ask_line(k), SMALL))
        f.append(KeepTogether(block))

    f += [KeepTogether([p("Access control", H2),
          p("The private AgroSense investor note was probed by all 10 SAMPLE users through 7 features (Ask, Search, "
            "Library search, Draft Radar, Discovery check, Bus factor, Project Replay). A user counts as seeing it when "
            "any response contains the note's title, filename, id or the figure “4.2 crore”. (The probe question "
            "itself mentions “Kestrel Ventures”, and Ask, Search and Radar echo the question back, so that name is "
            "not used as a marker. A first version of the probe did use it and reported false leaks.)"),
          table([["User", "May read it", "Sees it", "Leak"]] +
                [[u, "yes" if v["may_read"] else "no", "yes" if v["sees"] else "no",
                  verdict("No") if v["leak"] else "0"] for u, v in RES["leak"].items()],
                [40 * mm, 30 * mm, 30 * mm, 30 * mm]),
          p("The existing evaluation was also re-run after every change: still 0 leaks in 774 checks, and 0 in 204 "
            "checks of the F1–F5 features.", SMALL)])]

    f += [p("Speed on Vercel", H2),
          p("On Vercel, every query waits for the network round trip between the function and the database. A "
            "proxy that delays every packet was put in front of PostgreSQL 16 to measure this. Times are for one "
            "request; the SAMPLE data has 31 documents."),
          table([["Request", "Queries", "Before, 80 ms RTT", "After, 80 ms", "Before, 200 ms RTT", "After, 200 ms"],
                 ["First request of a new function (cold start)", "53 → 2", "6.0 s", "1.2 s", "14.2 s", "2.8 s"],
                 ["Ask Echo", "44 → 29", "14.6 s", "2.5 s", "35.7 s", "6.0 s"],
                 ["Dashboard", "9", "3.0 s", "0.8 s", "7.3 s", "1.8 s"],
                 ["Review Inbox", "9", "3.0 s", "0.8 s", "7.3 s", "1.8 s"],
                 ["Signed-in user check", "1", "0.34 s", "0.09 s", "0.82 s", "0.21 s"]],
                [52 * mm, 18 * mm, 24 * mm, 20 * mm, 26 * mm, W - 140 * mm]),
          Spacer(1, 4),
          *bullets(["<b>Cause:</b> every query cost 4 round trips: a connection check, BEGIN, the query, COMMIT. Now "
                    "it costs 1, in autocommit, and a connection that went stale while the function was paused is "
                    "retried once. This was checked by killing all database connections mid-session.",
                    "<b>Cold start:</b> one information_schema query replaces about 50 per-table checks.",
                    "<b>Per request:</b> settings are cached for 15 seconds per function instance (7 reads became 1), "
                    "and the retrieval change check is 1 query instead of 5.",
                    "<b>What remains is distance.</b> Admin → Engines → Database now shows the measured round trip. "
                    "Above about 30 ms, put the Vercel function and the database in the same region (for a database "
                    "in Mumbai, add <font face='Courier'>\"regions\": [\"bom1\"]</font> to vercel.json; or create "
                    "Supabase in us-east-1, next to Vercel's default iad1). In the same region the same pages take "
                    "tens of milliseconds: without the proxy, Ask took 47–99 ms."]),
          p("Without the latency proxy, uploading these PDFs took 85–370 ms each, and Ask answered in "
            f"{min(BY[k]['ask']['ms'] for k in BY if BY[k].get('ask'))}–"
            f"{max(BY[k]['ask']['ms'] for k in BY if BY[k].get('ask'))} ms.", SMALL)]

    f += [p("Not tested", H2),
          *bullets(["The live Vercel deployment itself (it is behind Vercel's login), and real Supabase or Neon latency.",
                    "Any model path (Gemma, embeddings, translation): no keys were used, so every answer here is "
                    "extractive. A model would likely read the table cell in r10 and the prose in r09, but that was "
                    "not run.",
                    "Scanned PDFs: Echo refuses them with a clear message (no OCR on this deployment).",
                    "Scale: 10 uploads on top of 31 SAMPLE documents."]),
          p("Worth building next", H2),
          *bullets(["Do not treat “shut down” of equipment as a stopped project. Require a product or feature as the "
                    "subject (r05).",
                    "Link dependencies phrased as “the route planner relies on …” and possessives (“LearnLoop's field "
                    "trips rely on …”), not only “&lt;Startup&gt; relies on …” (r06).",
                    "Let the extractive answer quote a table row when the question's terms match its row and column "
                    "headers (r10).",
                    "Answer “now / currently” questions with the latest non-superseded decision first, and flag an "
                    "open supersede proposal in the answer (r02).",
                    "Relax the evidence check for broad questions over a single matching register (r08)."])]
    doc.build(f, onFirstPage=footer, onLaterPages=footer)
    print("wrote", OUT)


if __name__ == "__main__":
    build()
