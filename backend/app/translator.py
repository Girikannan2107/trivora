"""Indic language detection and translation to English.

Detection looks at Unicode script ranges (Devanagari, Tamil, Telugu, Kannada, Malayalam, Bengali,
Gujarati) and at romanised code-switched cues (Tanglish, Hinglish). English text is passed through.

When a translator is configured (``TRANSLATOR_PROVIDER`` = sarvam | google | bhashini, with
``TRANSLATOR_API_URL`` / ``TRANSLATOR_API_KEY``) the text is sent in pieces of at most 900
characters, cut at sentence or line ends, and the pieces are joined again. Without one — or when
the call fails — the original text is kept and the document is marked "not translated", so
nothing is made up. The original text is always stored next to the English text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Tuple

import httpx

from .config import get_settings

INDIC_SCRIPT_RANGES: Dict[str, Tuple[int, int]] = {
    "hi": (0x0900, 0x097F), "bn": (0x0980, 0x09FF), "gu": (0x0A80, 0x0AFF), "ta": (0x0B80, 0x0BFF),
    "te": (0x0C00, 0x0C7F), "kn": (0x0C80, 0x0CFF), "ml": (0x0D00, 0x0D7F),
}
ROMANIZED_MARKERS = {
    "ta-Latn": ["illa", "vendam", "pannalam", "romba", "ippo", "adhukku", "namma", "irukku", "aagudhu",
                "mudiyadhu", "venum"],
    "hi-Latn": ["nahi", "karna", "karenge", "kyunki", "abhi", "hamara", "theek", "hogaya", "chahiye", "lekin",
                "matlab"],
}
LANGUAGE_LABELS = {"en": "English", "hi": "Hindi", "ta": "Tamil", "te": "Telugu", "kn": "Kannada",
                   "ml": "Malayalam", "bn": "Bengali", "gu": "Gujarati", "ta-Latn": "Tamil-English (code-switched)",
                   "hi-Latn": "Hindi-English (code-switched)"}
PIECE = 900


@dataclass
class TranslationResult:
    original_language: str
    text: str
    status: str  # skipped | translated | not_translated
    detail: str


def detect_language(text: str) -> str:
    counts = {lang: 0 for lang in INDIC_SCRIPT_RANGES}
    letters = 0
    for ch in text:
        if ch.isalpha():
            letters += 1
            cp = ord(ch)
            for lang, (lo, hi) in INDIC_SCRIPT_RANGES.items():
                if lo <= cp <= hi:
                    counts[lang] += 1
                    break
    if letters:
        lang, n = max(counts.items(), key=lambda kv: kv[1])
        if n / letters > 0.2:
            return lang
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
    if s.TRANSLATOR_PROVIDER == "sarvam":
        if url in ("https://sarvam.ai", "https://api.sarvam.ai"):
            url = "https://api.sarvam.ai/translate"
        r = client.post(url, headers={"api-subscription-key": s.TRANSLATOR_API_KEY},
                        json={"input": piece, "source_language_code": "auto", "target_language_code": "en-IN",
                              "mode": "formal", "model": "mayura:v1"})
        r.raise_for_status()
        return r.json().get("translated_text") or ""
    if s.TRANSLATOR_PROVIDER == "google":
        r = client.post(url, params={"key": s.TRANSLATOR_API_KEY},
                        json={"q": piece, "source": lang.split("-")[0], "target": "en", "format": "text"})
        r.raise_for_status()
        return r.json()["data"]["translations"][0]["translatedText"]
    headers = {"Authorization": s.TRANSLATOR_API_KEY}
    if s.TRANSLATOR_USER_ID:
        headers["userID"] = s.TRANSLATOR_USER_ID
    r = client.post(url, headers=headers, json={"text": piece, "source_language": lang.split("-")[0],
                                                "target_language": "en"})
    r.raise_for_status()
    data = r.json()
    return data.get("translated_text") or data.get("translation") or data.get("output") or ""


def translate_to_english(text: str, enabled: bool = True) -> TranslationResult:
    lang = detect_language(text)
    label = LANGUAGE_LABELS.get(lang, lang)
    if lang == "en":
        return TranslationResult("en", text, "skipped", "English; no translation needed.")
    s = get_settings()
    if not (enabled and s.translator_configured):
        return TranslationResult(lang, text, "not_translated",
                                 f"Detected {label}. No translator configured; the original text is kept.")
    try:
        with httpx.Client(timeout=30.0) as client:
            parts = [_translate_piece(client, p, lang) for p in pieces(text)]
        if not all(parts):
            raise ValueError("empty translation returned")
        return TranslationResult(lang, "\n".join(parts), "translated",
                                 f"Detected {label}; translated with {s.TRANSLATOR_PROVIDER} in {len(parts)} piece(s).")
    except Exception as exc:  # keep the original rather than inventing a translation
        return TranslationResult(lang, text, "not_translated",
                                 f"Detected {label}. Translator failed ({type(exc).__name__}); original text kept.")
