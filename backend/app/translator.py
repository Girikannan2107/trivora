"""Language detection for the 22 scheduled languages of India, and translation to English.

Detection is a heuristic, and says so:

* The Unicode script decides most languages outright: Gurmukhi (Punjabi), Gujarati, Odia, Tamil,
  Telugu, Kannada, Malayalam, Ol Chiki (Santali) and Meetei Mayek (Manipuri).
* Scripts shared by several languages are told apart by letters and common words:
  - Bengali script: Assamese uses ৰ and ৱ, Bengali does not.
  - Arabic script: Sindhi has letters such as ڄ ٻ ڃ, Kashmiri has vowel signs such as ٲ ۄ, the rest is Urdu.
  - Devanagari: Hindi, Marathi, Nepali, Sanskrit, Konkani, Maithili, Dogri and Bodo are scored on
    frequent function words; Hindi wins ties. Short Devanagari texts may be mislabelled, so an
    uploader can name the language instead (``declared``).
* Romanised code-switched text (Tanglish, Hinglish) is spotted from frequent words.

When a translator is configured (``TRANSLATOR_PROVIDER`` = sarvam | google | bhashini, with
``TRANSLATOR_API_URL`` / ``TRANSLATOR_API_KEY``) the text is sent in pieces of at most 900
characters, cut at sentence or line ends, with the language named explicitly. Without one, or when
the call fails, the original text is kept and the document is marked "not translated", so nothing
is made up. The original text is always stored next to the English text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import httpx

from . import http_retry
from .config import get_settings

# The 22 languages of the Eighth Schedule, with the codes used in this app (ISO 639).
SCHEDULED = ["as", "bn", "brx", "doi", "gu", "hi", "kn", "ks", "kok", "mai", "ml", "mni", "mr", "ne", "or",
             "pa", "sa", "sat", "sd", "ta", "te", "ur"]
LANGUAGE_LABELS: Dict[str, str] = {
    "en": "English", "as": "Assamese", "bn": "Bengali", "brx": "Bodo", "doi": "Dogri", "gu": "Gujarati",
    "hi": "Hindi", "kn": "Kannada", "ks": "Kashmiri", "kok": "Konkani", "mai": "Maithili", "ml": "Malayalam",
    "mni": "Manipuri", "mr": "Marathi", "ne": "Nepali", "or": "Odia", "pa": "Punjabi", "sa": "Sanskrit",
    "sat": "Santali", "sd": "Sindhi", "ta": "Tamil", "te": "Telugu", "ur": "Urdu",
    "ta-Latn": "Tamil-English (code-switched)", "hi-Latn": "Hindi-English (code-switched)",
}

# script -> (ranges, languages written in it)
SCRIPTS: Dict[str, Tuple[List[Tuple[int, int]], List[str]]] = {
    "deva": ([(0x0900, 0x097F), (0xA8E0, 0xA8FF)], ["hi", "mr", "ne", "sa", "kok", "mai", "doi", "brx"]),
    "beng": ([(0x0980, 0x09FF)], ["bn", "as"]),
    "guru": ([(0x0A00, 0x0A7F)], ["pa"]),
    "gujr": ([(0x0A80, 0x0AFF)], ["gu"]),
    "orya": ([(0x0B00, 0x0B7F)], ["or"]),
    "taml": ([(0x0B80, 0x0BFF)], ["ta"]),
    "telu": ([(0x0C00, 0x0C7F)], ["te"]),
    "knda": ([(0x0C80, 0x0CFF)], ["kn"]),
    "mlym": ([(0x0D00, 0x0D7F)], ["ml"]),
    "olck": ([(0x1C50, 0x1C7F)], ["sat"]),
    "mtei": ([(0xABC0, 0xABFF), (0xAAE0, 0xAAFF)], ["mni"]),
    "arab": ([(0x0600, 0x06FF), (0x0750, 0x077F), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF)], ["ur", "ks", "sd"]),
}
# kept for callers of the older API
INDIC_SCRIPT_RANGES: Dict[str, Tuple[int, int]] = {
    "hi": (0x0900, 0x097F), "bn": (0x0980, 0x09FF), "pa": (0x0A00, 0x0A7F), "gu": (0x0A80, 0x0AFF),
    "or": (0x0B00, 0x0B7F), "ta": (0x0B80, 0x0BFF), "te": (0x0C00, 0x0C7F), "kn": (0x0C80, 0x0CFF),
    "ml": (0x0D00, 0x0D7F), "sat": (0x1C50, 0x1C7F), "mni": (0xABC0, 0xABFF), "ur": (0x0600, 0x06FF),
}

DEVANAGARI_MARKERS: Dict[str, List[str]] = {
    "hi": ["है", "हैं", "और", "के", "की", "में", "नहीं", "था", "थी", "लिए", "यह", "किया", "गया", "को", "से"],
    "mr": ["आहे", "आणि", "नाही", "होते", "आम्ही", "आहेत", "केले", "करण्यात", "म्हणून", "पण", "त्यामुळे", "झाले"],
    "ne": ["छ", "छन्", "गर्न", "भएको", "हुन्छ", "थियो", "पनि", "गरेको", "हामी", "यो", "र", "लागि", "गरियो"],
    "sa": ["अस्ति", "भवति", "इति", "एव", "सः", "अपि", "तत्", "च", "वयम्", "कृतम्", "अस्माकम्", "न"],
    "kok": ["आसा", "आनी", "हांव", "जाल्यार", "करप", "नाका", "आसलें", "म्हळ्ळें", "आमी", "जालें", "केलें"],
    "mai": ["अछि", "छल", "छथि", "सेहो", "कें", "हम", "छलहुँ", "गेल", "भेल", "हमरा", "अहाँ"],
    "doi": ["ऐ", "दा", "दी", "दे", "कन्नै", "गी", "होई", "असें", "हा", "ते", "नेईं", "जे"],
    "brx": ["आरो", "जायो", "दङ", "बायो", "खौ", "नो", "मोन", "जानो", "गोनां", "आं", "जों", "सोरखार"],
}
SINDHI_LETTERS = set("ڄڃٻڀٺٽڦڱڳڪڏڌڙ")
KASHMIRI_SIGNS = set("ٲٳۄێٕ")
ASSAMESE_LETTERS = set("ৰৱ")
ROMANIZED_MARKERS = {
    "ta-Latn": ["illa", "vendam", "pannalam", "romba", "ippo", "adhukku", "namma", "irukku", "aagudhu",
                "mudiyadhu", "venum"],
    "hi-Latn": ["nahi", "karna", "karenge", "kyunki", "abhi", "hamara", "theek", "hogaya", "chahiye", "lekin",
                "matlab"],
}
PIECE = 900

# provider language codes
SARVAM_CODES = {"as": "as-IN", "bn": "bn-IN", "brx": "brx-IN", "doi": "doi-IN", "gu": "gu-IN", "hi": "hi-IN",
                "kn": "kn-IN", "ks": "ks-IN", "kok": "kok-IN", "mai": "mai-IN", "ml": "ml-IN", "mni": "mni-IN",
                "mr": "mr-IN", "ne": "ne-IN", "or": "od-IN", "pa": "pa-IN", "sa": "sa-IN", "sat": "sat-IN",
                "sd": "sd-IN", "ta": "ta-IN", "te": "te-IN", "ur": "ur-IN"}
GOOGLE_CODES = {"kok": "gom", "mni": "mni-Mtei"}


@dataclass
class TranslationResult:
    original_language: str
    text: str
    status: str  # skipped | translated | not_translated (no translator) | failed (translator error; original kept)
    detail: str


def _script_of(cp: int) -> Optional[str]:
    for name, (ranges, _) in SCRIPTS.items():
        for lo, hi in ranges:
            if lo <= cp <= hi:
                return name
    return None


def _devanagari_language(text: str) -> str:
    words = re.findall(r"[ऀ-ॿ]+", text)
    scores = {lang: 0 for lang in DEVANAGARI_MARKERS}
    for w in words:
        for lang, markers in DEVANAGARI_MARKERS.items():
            if w in markers:
                scores[lang] += 1
    best = max(scores.items(), key=lambda kv: (kv[1], kv[0] == "hi"))
    return best[0] if best[1] > scores["hi"] else "hi"


def detect_language(text: str) -> str:
    counts: Dict[str, int] = {}
    letters = 0
    for ch in text:
        if ch.isalpha() or 0x0900 <= ord(ch) <= 0xABFF and not ch.isspace():
            letters += 1
            sc = _script_of(ord(ch))
            if sc:
                counts[sc] = counts.get(sc, 0) + 1
    if letters and counts:
        script, n = max(counts.items(), key=lambda kv: kv[1])
        if n / letters > 0.2:
            langs = SCRIPTS[script][1]
            if len(langs) == 1:
                return langs[0]
            chars = set(text)
            if script == "beng":
                return "as" if chars & ASSAMESE_LETTERS else "bn"
            if script == "arab":
                if chars & SINDHI_LETTERS:
                    return "sd"
                return "ks" if chars & KASHMIRI_SIGNS else "ur"
            return _devanagari_language(text)
    words = re.findall(r"[a-z]+", text.lower())
    if words:
        for code, markers in ROMANIZED_MARKERS.items():
            hits = sum(1 for w in words if w in markers)
            if hits >= 3 and hits / len(words) > 0.02:
                return code
    return "en"


def pieces(text: str, size: int = PIECE) -> List[str]:
    out, cur = [], ""
    for part in re.split(r"(?<=[.!?।])\s+|\n", text):
        if not part.strip():
            continue
        while len(part) > size:
            out.append(part[:size])
            part = part[size:]
        if cur and len(cur) + len(part) + 1 > size:
            out.append(cur)
            cur = ""
        cur += (" " if cur else "") + part
    if cur:
        out.append(cur)
    return out


def _translate_piece(client: httpx.Client, piece: str, lang: str) -> str:
    s = get_settings()
    url = s.TRANSLATOR_API_URL.rstrip("/")
    base = lang.split("-")[0]
    if s.TRANSLATOR_PROVIDER == "sarvam":
        if url in ("https://sarvam.ai", "https://api.sarvam.ai"):
            url = "https://api.sarvam.ai/translate"
        if lang.endswith("-Latn"):  # code-mixed romanised text: mayura reads it, with automatic detection
            body = {"input": piece, "source_language_code": "auto", "target_language_code": "en-IN",
                    "mode": "code-mixed", "model": "mayura:v1"}
        else:  # sarvam-translate covers all 22 scheduled languages, named explicitly
            body = {"input": piece, "source_language_code": SARVAM_CODES.get(base, f"{base}-IN"),
                    "target_language_code": "en-IN", "model": "sarvam-translate:v1"}
        r = http_retry.post(client, url, headers={"api-subscription-key": s.TRANSLATOR_API_KEY}, json=body)
        return r.json().get("translated_text") or ""
    if s.TRANSLATOR_PROVIDER == "google":
        r = http_retry.post(client, url, params={"key": s.TRANSLATOR_API_KEY},
                        json={"q": piece, "source": GOOGLE_CODES.get(base, base), "target": "en", "format": "text"})
        return r.json()["data"]["translations"][0]["translatedText"]
    headers = {"Authorization": s.TRANSLATOR_API_KEY}
    if s.TRANSLATOR_USER_ID:
        headers["userID"] = s.TRANSLATOR_USER_ID
    r = http_retry.post(client, url, headers=headers, json={"text": piece, "source_language": base, "target_language": "en"})
    data = r.json()
    return data.get("translated_text") or data.get("translation") or data.get("output") or ""


def translate_to_english(text: str, enabled: bool = True, declared: Optional[str] = None) -> TranslationResult:
    """``declared``: a language the uploader named. It overrides detection when it is one of ours."""
    detected = detect_language(text)
    lang = declared if declared in LANGUAGE_LABELS else detected
    how = "Named by the uploader" if lang == declared and declared != detected else "Detected"
    label = LANGUAGE_LABELS.get(lang, lang)
    if lang == "en":
        return TranslationResult("en", text, "skipped", "English; no translation needed.")
    s = get_settings()
    if not (enabled and s.translator_configured):
        return TranslationResult(lang, text, "not_translated",
                                 f"{how}: {label}. No translator configured; the original text is kept.")
    try:
        with httpx.Client(timeout=30.0) as client:
            parts = [_translate_piece(client, p, lang) for p in pieces(text)]
        if not all(parts):
            raise ValueError("empty translation returned")
        return TranslationResult(lang, "\n".join(parts), "translated",
                                 f"{how}: {label}; translated with {s.TRANSLATOR_PROVIDER} in {len(parts)} piece(s).")
    except Exception as exc:  # keep the original rather than inventing a translation
        return TranslationResult(lang, text, "failed",
                                 f"{how}: {label}. Translator failed ({type(exc).__name__}); original text kept.")
