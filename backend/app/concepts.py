"""Concept groups: a small, general vocabulary of an incubation hub.

Different teams describe the same problem in different words ("readings go missing before dawn"
vs. "telemetry dropouts when the modem browns out"). Each group lists surface forms of one concept.
The groups act as HippoRAG synonym edges between phrase nodes, as query expansion for keyword
search, and as the *mechanism* check in discovery: two records only match when they share a
symptom **and** a domain, so shared wording alone (a look-alike) is not enough.

``kind`` is ``symptom`` (what goes wrong), ``domain`` (the technology or field it happens in) or
``topic`` (business themes). Nothing here names a startup or a sample document.
"""

from __future__ import annotations

import re
from typing import Dict, List, Set

CONCEPTS: Dict[str, Dict] = {
    # --- symptoms -----------------------------------------------------------------
    "data_loss": {"kind": "symptom", "label": "data missing / dropouts", "terms": [
        "data gap", "data gaps", "gaps in data", "missing readings", "readings go missing", "readings missing",
        "went missing", "go missing", "dropout", "dropouts", "drop out", "drops out", "packet loss", "lost packets",
        "telemetry loss", "no data", "silent", "goes silent", "went silent", "stopped reporting", "stop reporting",
        "data completeness", "incomplete data", "lost uplink", "lost connection", "disconnects", "disconnected",
        "disconnect", "offline", "connectivity", "intermittent", "burst of readings", "arrive in a burst", "backfill"]},
    "time_of_day": {"kind": "symptom", "label": "time-of-day pattern", "terms": [
        "dawn", "before dawn", "early morning", "before sunrise", "overnight", "at night", "night", "4 am", "5 am",
        "6 am", "7 am", "evening", "after 9 pm", "pre-dawn"]},
    "accuracy_low": {"kind": "symptom", "label": "accuracy too low", "terms": [
        "accuracy", "false positive", "false positives", "misclassif", "precision", "recall", "error rate"]},
    "delay": {"kind": "symptom", "label": "delays and waiting", "terms": [
        "delayed", "delay", "weeks late", "waiting for", "stuck", "slipped", "backlog"]},
    "low_engagement": {"kind": "symptom", "label": "users disengage", "terms": [
        "engagement", "drop-off", "churn", "inactive", "go quiet", "retention", "streak", "streaks", "reminder",
        "reminders", "sessions"]},
    # --- domains ------------------------------------------------------------------
    "iot_device": {"kind": "domain", "label": "IoT devices and radios", "terms": [
        "sensor", "sensors", "sensor node", "nodes", "node", "gateway", "gateways", "modem", "gsm", "lora", "lorawan",
        "nb-iot", "antenna", "firmware", "telemetry", "device", "devices", "wearable", "wearables", "uplink", "radio", "4g", "2g"]},
    "power": {"kind": "domain", "label": "power supply", "terms": [
        "solar", "battery", "batteries", "brown-out", "brownout", "browns out", "voltage", "low voltage", "power dip",
        "power cut", "charging", "charge controller", "watchdog", "power-cycle", "power cycle"]},
    "resilience": {"kind": "domain", "label": "retry and buffering", "terms": [
        "store-and-forward", "store and forward", "buffer", "buffering", "retry", "retries", "backoff",
        "exponential backoff", "reconnect", "queue", "resend"]},
    "audio_ml": {"kind": "domain", "label": "audio and ML models", "terms": [
        "audio", "cough", "speech", "voice", "noise", "noisy", "classifier", "ml model", "machine learning",
        "asr", "dataset", "labelled"]},
    "payments": {"kind": "domain", "label": "payments and lending", "terms": [
        "upi", "bank", "bank api", "lending", "credit", "credit line", "ledger", "ledgers", "payment", "payments",
        "aggregator", "nbfc", "kyc", "reconcile", "reconciliation", "khata"]},
    "cold_chain": {"kind": "domain", "label": "cold chain", "terms": [
        "cold chain", "cold-chain", "refrigerated", "reefer", "cold storage", "perishable", "insulated", "insulation",
        "chiller", "temperature-controlled"]},
    "electric_vehicle": {"kind": "domain", "label": "electric vehicles", "terms": [
        "ev", "evs", "electric vehicle", "electric vehicles", "e-van", "e-vans", "e-rickshaw", "e-rickshaws",
        "electric van", "electric three-wheeler", "charging station"]},
    "edtech": {"kind": "domain", "label": "learning products", "terms": [
        "learner", "learners", "student", "students", "tutor", "tutors", "course", "courses", "peer learning",
        "classroom", "campus"]},
    "agriculture": {"kind": "domain", "label": "agriculture", "terms": [
        "farm", "farms", "farmer", "farmers", "soil", "irrigation", "crop", "crops", "produce", "mandi", "fpo"]},
    "healthcare": {"kind": "domain", "label": "healthcare", "terms": [
        "clinic", "clinics", "patient", "patients", "phc", "phcs", "health centre", "vitals", "nurse", "doctor"]},
    "retail": {"kind": "domain", "label": "small retail", "terms": [
        "kirana", "kirana store", "kirana stores", "shopkeeper", "shopkeepers", "merchant", "merchants"]},
    # --- business topics ----------------------------------------------------------
    "funding": {"kind": "topic", "label": "funding", "terms": [
        "grant", "grants", "subsidy", "subsidies", "investor", "investors", "term sheet", "runway", "funding",
        "fundraise", "angel", "seed round", "not renewed"]},
    "regulation": {"kind": "topic", "label": "regulation", "terms": [
        "rbi", "regulation", "regulatory", "compliance", "licence", "license", "consent", "guidelines", "approval"]},
    "pricing": {"kind": "topic", "label": "pricing and unit economics", "terms": [
        "pricing", "price", "unit cost", "cost per", "margin", "unit economics", "freemium", "subscription"]},
    "pilot": {"kind": "topic", "label": "pilots", "terms": ["pilot", "pilots", "trial", "field trial"]},
    "partnership": {"kind": "topic", "label": "partners", "terms": [
        "partner", "partners", "partnership", "sandbox access", "integration", "vendor", "supplier"]},
    "team": {"kind": "topic", "label": "team", "terms": [
        "co-founder", "cofounder", "hiring", "team left", "founder left", "bandwidth"]},
}

_COMPILED = {
    name: [re.compile(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])") for t in spec["terms"]]
    for name, spec in CONCEPTS.items()
}


def concepts_in(text: str) -> Dict[str, List[str]]:
    """Concept name -> the surface forms found in the text."""
    low = text.lower()
    out: Dict[str, List[str]] = {}
    for name, pats in _COMPILED.items():
        hits = [p.pattern for p in pats if p.search(low)]
        if hits:
            out[name] = [CONCEPTS[name]["terms"][i] for i, p in enumerate(pats) if p.search(low)]
    return out


def concept_tokens(text: str) -> Set[str]:
    return set(concepts_in(text))


def kinds(names: Set[str], kind: str) -> Set[str]:
    return {n for n in names if CONCEPTS.get(n, {}).get("kind") == kind}


def expansion_terms(names: Set[str]) -> List[str]:
    """Surface forms of the given concepts, for keyword-search query expansion."""
    terms: List[str] = []
    for n in names:
        terms.extend(CONCEPTS[n]["terms"])
    return terms


def label(name: str) -> str:
    return CONCEPTS.get(name, {}).get("label", name)
