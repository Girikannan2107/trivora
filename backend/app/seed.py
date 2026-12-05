"""Demo data: an incubation hub's last two cohorts. Every record is marked DEMO — not real.

The seed runs each artifact through the real pipeline (with curated knowledge units so the
demo does not depend on an LLM), lets the engine raise its review cases, then has the
program analyst decide some of them so the graph, courses and runs all have history.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

from . import db
from .governance import audit_event, log
from .models import ExtractedKnowledgeUnit as U
from .security import hash_password

DEMO_PASSWORD = "trivora2026"

DEMO_USERS = [
    ("admin", "D. Manikandan", "admin", "admin@hub.example"),
    ("mentor", "Ananya Iyer", "analyst", "ananya@hub.example"),
    ("k.subramanian", "Karthik Subramanian", "analyst", "karthik@hub.example"),
    ("founder", "Rahul Bora", "learner", "rahul@startup.example"),
    ("p.das", "Priya Das", "learner", "priya@startup.example"),
]


def _d(y: int, m: int, d: int) -> datetime:
    return datetime(y, m, d, 10, 0, tzinfo=timezone.utc)


# (title, source_type, space, pod, author, date, content, units)
ARTIFACTS: List[Tuple[str, str, str, str, str, datetime, str, List[U]]] = [
    (
        "Cohort-02 FinSetu Pitch & Mentor Review — Digital Credit Underwriting vs Physical KYC",
        "pdf", "FinSetu-UPI", "FinTech & Regulatory Pod", "Ananya Iyer (EIR)", _d(2025, 2, 14),
        "DEMO RECORD. Rejected instant Account Aggregator digital credit underwriting without physical KYC because "
        "RBI digital lending KYC checks and manual bank-statement verification took 4 days, causing 68% onboarding "
        "drop-off for Tier-3 rural merchants. Decision: Adopted assisted BC-agent physical KYC onboarding.",
        [U(memory_type="REJECTED_DECISION",
           summary="Rejected instant Account Aggregator digital credit underwriting without physical KYC",
           rationale_or_constraint="RBI digital lending KYC checks and manual bank-statement verification took 4 days, "
                                   "causing 68% onboarding drop-off for Tier-3 rural merchants.", confidence_score=0.96),
         U(memory_type="DECISION",
           summary="Adopted assisted BC-agent physical KYC onboarding for rural merchant credit underwriting",
           rationale_or_constraint="Field BC-agents verified merchant shop documents in person, bringing underwriting "
                                   "completion up to 79% despite slower KYC turnaround.", confidence_score=0.93)],
    ),
    (
        "Cohort-02 MedScan Sprint Review — Firebase Realtime Sync for Clinic Tablets",
        "text", "MedScan-Vernacular", "HealthTech & Field Ops Pod", "Rohan Deshmukh (Founder)", _d(2025, 3, 20),
        "DEMO RECORD. Rejected Firebase realtime sync for rural clinic tablets because offline write conflicts created "
        "duplicate patient records whenever ASHA workers reconnected on 2G.",
        [U(memory_type="REJECTED_DECISION",
           summary="Rejected Firebase realtime sync for rural clinic tablets",
           rationale_or_constraint="Offline write conflicts created duplicate patient records whenever ASHA workers "
                                   "reconnected on 2G networks in the clinic.", confidence_score=0.92)],
    ),
    (
        "Cohort-03 MedScan Postmortem — Rural Clinic Tablet Offline Sync Drops",
        "text", "MedScan-Vernacular", "HealthTech & Field Ops Pod", "Rohan Deshmukh (Founder)", _d(2025, 6, 9),
        "DEMO RECORD. Postmortem: fixed intermittent clinic tablet offline sync drops and duplicate patient records "
        "by a local-first SQLite outbox queue with idempotent UUID batch sync on reconnect.",
        [U(memory_type="PROBLEM_SOLUTION",
           summary="Fixed rural clinic tablet offline sync drops and duplicate patient records with a local-first SQLite outbox",
           rationale_or_constraint="Direct writes failed mid-consultation on 2G; deterministic client UUIDs and SQLite "
                                   "outbox retries eliminated duplicate patient records after offline sync.",
           confidence_score=0.95)],
    ),
    (
        "Cohort-03 AgriPulse Mentor Sync — Tamil-English Voice Onboarding Review",
        "transcript", "AgriPulse-Tamil", "AgriTech & Vernacular AI Pod", "Karthik Subramanian (Mentor)", _d(2025, 9, 18),
        "DEMO RECORD. Karthik: namma AgriPulse farmer app-la voice onboarding romba slow-aa irukku. "
        "நாம் இப்போது raw WAV audio upload வேண்டாம், ஏனென்றால் rural 3G bandwidth அதிகமாக fail ஆகுது. "
        "Decision: Adopted client-side compressed Opus audio chunking with Sarvam Indic ASR because raw WAV uploads "
        "timed out on rural 3G networks.",
        [U(memory_type="DECISION",
           summary="Adopted client-side Opus voice chunking with Sarvam Indic ASR for farmer onboarding",
           rationale_or_constraint="Uncompressed WAV voice uploads timed out on rural 3G; 16 kbps Opus chunking cut "
                                   "payload size by 88% and raised voice onboarding completion from 41% to 89%.",
           confidence_score=0.92)],
    ),
    (
        "Cohort-03 KrishiCold Mentor Review — WhatsApp Ordering for FPO Cold Storage",
        "text", "KrishiCold", "AgriTech & Vernacular AI Pod", "Karthik Subramanian (Mentor)", _d(2025, 10, 7),
        "DEMO RECORD. कृषिकोल्ड — मेंटर समीक्षा। किसान उत्पादक संगठन (FPO) के लिए व्हाट्सएप ऑर्डरिंग अभी नहीं, क्योंकि "
        "भुगतान ऐप से बाहर जाता है। Rejected WhatsApp-based cold storage slot booking for FPOs because WhatsApp could not "
        "take UPI payments inside the chat, and 54% of farmers abandoned at the payment link.",
        [U(memory_type="REJECTED_DECISION",
           summary="Rejected WhatsApp-based cold storage slot booking for FPOs",
           rationale_or_constraint="WhatsApp could not take UPI payments inside the chat, and 54% of farmers "
                                   "abandoned the booking at the external payment link.", confidence_score=0.9),
         U(memory_type="DECISION",
           summary="Adopted IVR missed-call booking for KrishiCold cold storage slots",
           rationale_or_constraint="Feature-phone farmers could book by missed call and pay the FPO in cash on "
                                   "arrival; bookings grew 3x in the pilot mandi.", confidence_score=0.8)],
    ),
    (
        "Cohort-03 ShikshaSetu Board Note — Freemium vs School Subscription",
        "pptx", "ShikshaSetu", "EdTech & GTM Pod", "Neha Kapoor (Mentor)", _d(2025, 11, 12),
        "DEMO RECORD. Rejected B2C freemium for vernacular test prep because CAC of ₹1,450 was above a 6-month LTV of "
        "₹600. Decision: moved to B2B school subscription sold through district channel partners.",
        [U(memory_type="REJECTED_DECISION",
           summary="Rejected B2C freemium pricing for vernacular test prep",
           rationale_or_constraint="CAC of ₹1,450 was above a 6-month LTV of ₹600; paid conversion stayed at 1.8%.",
           confidence_score=0.91),
         U(memory_type="DECISION",
           summary="Moved ShikshaSetu to B2B school subscription sold through district channel partners",
           rationale_or_constraint="School subscription brought CAC down to ₹210 per student with 92% annual "
                                   "retention through channel partners.", confidence_score=0.89)],
    ),
    (
        "2026 Incubation Hub Policy Update — RBI Account Aggregator & DigiLocker e-KYC Sandbox Live",
        "pptx", "Hub-Regulatory-Sandbox-2026", "Incubation Hub Policy Desk", "Meera Nair (Program Director)", _d(2026, 1, 22),
        "DEMO RECORD. Constraint change: RBI Account Aggregator + DigiLocker instant e-KYC sandbox and OCEN 4.0 APIs "
        "went live across the hub, cutting rural merchant KYC and bank-statement verification from 4 days to 18 "
        "seconds. The physical KYC blocker behind rejected digital credit underwriting is now eliminated.",
        [U(memory_type="CONSTRAINT_CHANGE",
           summary="RBI Account Aggregator + DigiLocker instant e-KYC sandbox and OCEN 4.0 went live across the hub",
           rationale_or_constraint="Consent-based bank-statement verification and e-KYC now take 18 seconds instead "
                                   "of 4 days, removing the physical KYC blocker behind digital credit underwriting.",
           confidence_score=0.97)],
    ),
    (
        "2026 Hub Platform Note — WhatsApp Business Payments Now Available to Hub Startups",
        "text", "Hub-Platform-2026", "Incubation Hub Policy Desk", "Meera Nair (Program Director)", _d(2026, 2, 16),
        "DEMO RECORD. Constraint change: WhatsApp Business payments with UPI are now available to hub startups through "
        "the hub's BSP partnership, so customers can now pay inside the WhatsApp chat without an external payment link.",
        [U(memory_type="CONSTRAINT_CHANGE",
           summary="WhatsApp Business UPI payments are now available to hub startups inside the chat",
           rationale_or_constraint="The hub's BSP partnership lets customers pay by UPI inside WhatsApp, removing the "
                                   "external payment link where farmers and customers dropped off.",
           confidence_score=0.94)],
    ),
    (
        "Cohort-04 FinSetu Pivot Review — Onboarding on Account Aggregator e-KYC",
        "text", "FinSetu-UPI", "FinTech & Regulatory Pod", "Ananya Iyer (EIR)", _d(2026, 3, 3),
        "DEMO RECORD. Decision: moved FinSetu merchant onboarding from BC-agent physical KYC to Account Aggregator "
        "e-KYC, keeping BC-agents only as a fallback, since the hub sandbox now verifies KYC in seconds.",
        [U(memory_type="DECISION",
           summary="Moved FinSetu merchant onboarding from BC-agent physical KYC to Account Aggregator e-KYC",
           rationale_or_constraint="The hub's e-KYC sandbox verifies merchants in seconds; BC-agents now cover only "
                                   "the 12% of merchants without DigiLocker documents.", confidence_score=0.93)],
    ),
    (
        "Cohort-04 AgriPulse Field Notes — Low-End Android Crashes",
        "transcript", "AgriPulse-Tamil", "AgriTech & Vernacular AI Pod", "Karthik Subramanian (Mentor)", _d(2026, 4, 9),
        "DEMO RECORD. Fixed crashes on 1 GB RAM Android phones by moving voice decoding off the UI thread, as "
        "farmers in Thanjavur reported the app closing mid-recording. Team thinks a PWA might be enough for the "
        "next district.",
        [U(memory_type="PROBLEM_SOLUTION",
           summary="Fixed AgriPulse crashes on 1 GB RAM Android phones by moving voice decoding off the UI thread",
           rationale_or_constraint="Farmers in Thanjavur reported the app closing mid-recording on low-end phones.",
           confidence_score=0.82),
         U(memory_type="DECISION",
           summary="Considering a PWA instead of the native app for the next district",
           rationale_or_constraint="Team thinks a PWA might be enough for the next district.", confidence_score=0.74)],
    ),
]


def seed(force: bool = False) -> Dict[str, Any]:
    from .pipeline import run_ingestion
    from .review import decide, list_cases

    if db.count(db.users) and not force:
        return {"seeded": False}
    if force:
        db.wipe_all()

    now = db.iso()
    for username, name, role, email in DEMO_USERS:
        db.insert_row(db.users, {"id": db.new_id(), "username": username, "full_name": name, "email": email,
                                 "role": role, "password_hash": hash_password(DEMO_PASSWORD), "active": True,
                                 "failed_attempts": 0, "created_at": now, "prefs": {}})
    audit_event("system", "system", "Demo data loaded", "", "", f"{len(DEMO_USERS)} accounts · {len(ARTIFACTS)} documents")

    analyst = {"username": "mentor", "role": "analyst"}
    for title, stype, space, pod, author, date, content, units in ARTIFACTS:
        run_ingestion(title=title, project_name=space, team_name=pod, author=author, doc_date=date,
                      filename=f"{title[:40].lower().replace(' ', '_')}.{ 'txt' if stype in ('text', 'transcript') else stype}",
                      user=analyst, text=content, source_type=stype, forced_units=units, quiet=True)

    # The analyst works part of the queue so the graph, trail and evaluation have history.
    from fastapi import HTTPException

    def decide_(cid: str, decision: str, note: str) -> None:
        try:
            decide(cid, decision, note, analyst)
        except HTTPException:
            pass  # e.g. a second proposal on a memory the first one already moved

    cases = list_cases("open")
    for c in cases:
        tgt = (c.get("target_title") or "").lower()
        if c["trigger"] == "invalidate" and "account aggregator" in tgt:
            decide_(c["id"], "confirm", "Sandbox verified with two merchants; FinSetu can revisit.")
        elif c["trigger"] == "supersede" and "bc-agent" in tgt and c["space"] == "FinSetu-UPI":
            decide_(c["id"], "confirm", "Pivot review signed off by the pod.")
        elif c["trigger"] == "solves" and "firebase" in tgt:
            decide_(c["id"], "confirm", "Postmortem matches the original failure.")
        elif c["trigger"] == "thin_evidence" and "pwa" in c["title"].lower():
            decide_(c["id"], "need_info", "Ask the team for the PWA install-rate numbers before we record this.")

    # Courses, Zoho-Learn style
    mems = {m["summary"]: m["id"] for m in db.rows(db.select(db.memories.c.id, db.memories.c.summary))}

    def ids(*prefixes: str) -> List[str]:
        return [mid for s, mid in mems.items() for p in prefixes if s.startswith(p)]

    def course(title: str, desc: str, space_: Any, groups: List[Tuple[str, List[str]]]) -> None:
        lessons = [{"id": f"L{i + 1}", "title": t, "memory_ids": m} for i, (t, m) in enumerate(groups) if m]
        db.insert_row(db.courses, {"id": db.new_id(), "title": title, "description": desc, "space": space_,
                                   "lessons": lessons, "created_by": "mentor", "created_at": db.iso()})

    course("Cohort-04 onboarding: what earlier cohorts learned",
           "Five decisions every new founder should know before the first mentor review — what was tried, "
           "what failed, and what has changed since.", None, [
               ("KYC and digital lending in rural markets", ids("Rejected instant Account Aggregator")),
               ("When the regulator changes the ground", ids("RBI Account Aggregator")),
               ("Offline-first for field health apps", ids("Fixed rural clinic tablet")),
               ("Voice onboarding on 3G", ids("Adopted client-side Opus")),
               ("Pricing: freemium vs subscription", ids("Rejected B2C freemium")),
           ])
    course("FinSetu-UPI: from physical KYC to e-KYC",
           "How one startup's rejection became an opportunity when the hub's sandbox went live.", "FinSetu-UPI", [
               ("The original rejection", ids("Rejected instant Account Aggregator")),
               ("The workaround", ids("Adopted assisted BC-agent")),
               ("The pivot", ids("Moved FinSetu merchant onboarding")),
           ])

    founder = {"username": "founder", "role": "learner"}
    from .learn import list_courses, record_progress
    first = next((c for c in list_courses(None) if c["title"].startswith("Cohort-04")), None)
    if first:
        record_progress(first["id"], "L1", None, founder)

    # A few tracked queries and one evaluation so Flow Track has every experiment.
    from .knowledge import ask, deja_vu
    from .models import AskRequest
    deja_vu("We plan instant digital credit for rural merchants using Account Aggregator data", "Cohort-05 LendLite",
            5, {"username": "founder", "role": "learner"})
    deja_vu("Let farmers book cold storage over WhatsApp and pay by UPI", "Cohort-05 AgroBox", 5,
            {"username": "founder", "role": "learner"})
    ask(AskRequest(question="Why did FinSetu reject digital credit underwriting, and has anything changed?"),
        {"username": "mentor", "role": "analyst"})
    from .evaluate import run_evaluation
    run_evaluation({"username": "admin", "role": "admin"})

    log("INFO", "seed", f"Demo data loaded: {db.count(db.documents)} documents, {db.count(db.memories)} memories")
    return {"seeded": True, "documents": db.count(db.documents), "memories": db.count(db.memories),
            "edges": db.count(db.edges), "open_cases": len(list_cases("open"))}
