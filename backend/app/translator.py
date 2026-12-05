"""Indic language detection & translation layer (backend/app/translator.py)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Tuple

import httpx

from .config import get_settings
from .models import PipelineStepStatus

# Unicode script ranges for major Indian languages
INDIC_SCRIPT_RANGES: Dict[str, Tuple[int, int]] = {
    "hi": (0x0900, 0x097F),  # Devanagari (Hindi / Marathi)
    "bn": (0x0980, 0x09FF),  # Bengali
    "gu": (0x0A80, 0x0AFF),  # Gujarati
    "ta": (0x0B80, 0x0BFF),  # Tamil
    "te": (0x0C00, 0x0C7F),  # Telugu
    "kn": (0x0C80, 0x0CFF),  # Kannada
    "ml": (0x0D00, 0x0D7F),  # Malayalam
}

# Common Romanized Tanglish / Hinglish conversational cues in code-switched transcripts
ROMANIZED_INDIC_MARKERS = {
    "ta-Latn": [
        "illa", "vendam", "panna", "pannalam", "romba", "ippo", "adhukku", "namma",
        "seri", "la?", "da ", "pa ", "irukku", "aagudhu", "mudiyadhu", "venum",
    ],
    "hi-Latn": [
        "nahi", "karna", "karenge", "kyunki", "abhi", "hamara", "theek", "bhai",
        "yaar", "hogaya", "chahiye", "lekin", "matlab", "samjhe",
    ],
}

LANGUAGE_LABELS = {
    "en": "English",
    "hi": "Hindi (Devanagari)",
    "ta": "Tamil",
    "te": "Telugu",
    "kn": "Kannada",
    "ml": "Malayalam",
    "bn": "Bengali",
    "gu": "Gujarati",
    "ta-Latn": "Tamil-English (Code-switched)",
    "hi-Latn": "Hindi-English (Code-switched)",
}


@dataclass
class TranslationResult:
    original_language: str
    translated_text: str
    step_status: PipelineStepStatus


def detect_language(text: str) -> str:
    """Detect Indic scripts or Romanized code-switched Indic text."""
    script_counts: Dict[str, int] = {lang: 0 for lang in INDIC_SCRIPT_RANGES}
    for ch in text:
        cp = ord(ch)
        for lang, (lo, hi) in INDIC_SCRIPT_RANGES.items():
            if lo <= cp <= hi:
                script_counts[lang] += 1

    best_script = max(script_counts, key=lambda k: script_counts[k])
    if script_counts[best_script] >= 3:
        return best_script

    lowered = f" {text.lower()} "
    for code, markers in ROMANIZED_INDIC_MARKERS.items():
        hits = sum(1 for m in markers if re.search(rf"\b{re.escape(m.strip())}\b", lowered))
        if hits >= 2:
            return code

    return "en"


def _stub_translate_code_switched(text: str, lang_code: str) -> str:
    """Provide clean readable English translation in stub mode for Indic/code-switched text."""
    # Phrase-level glossary for common engineering code-switched phrases (Hindi/Tamil + English)
    replacements = {
        "நாம்": "we",
        "இப்போது": "currently",
        "வேண்டாம்": "do not use",
        "ஏனென்றால்": "because",
        "அதிகமாக": "excessively",
        "अभी": "currently",
        "नहीं": "not",
        "क्योंकि": "because",
        "हम": "we",
        "vendam": "should avoid",
        "pannalam": "can adopt",
        "panna": "to implement",
        "mudiyadhu": "cannot support",
        "romba": "very",
        "adhukku": "for that",
        "namma": "our",
        "nahi": "not",
        "kyunki": "because",
        "karenge": "will implement",
        "karna": "to do",
        "chahiye": "need",
    }
    translated = text
    for src, tgt in replacements.items():
        translated = re.sub(re.escape(src), tgt, translated, flags=re.IGNORECASE)

    # Strip remaining non-ASCII Indic script runs into clean annotation if any remain unmapped
    has_native_script = any(ord(c) > 127 and not c.isspace() for c in translated)
    if has_native_script:
        # Keep English technical terms intact and annotate stub translation
        ascii_parts = re.sub(r"[^\x00-\x7F]+", " ", translated)
        ascii_parts = re.sub(r"\s+", " ", ascii_parts).strip()
        lang_label = LANGUAGE_LABELS.get(lang_code, lang_code)
        return (
            f"[Translated from {lang_label} via Translator Stub]: {ascii_parts}"
            if ascii_parts
            else f"[Translated from {lang_label} via Translator Stub]: {text}"
        )

    return translated


class TranslatorAdapter:
    """Modular adapter for Sarvam AI / Bhashini / Google Translate APIs."""

    def __init__(self) -> None:
        self.settings = get_settings()

    async def translate_to_english(self, raw_text: str) -> TranslationResult:
        lang = detect_language(raw_text)
        if lang == "en":
            return TranslationResult(
                original_language="en",
                translated_text=raw_text,
                step_status=PipelineStepStatus(
                    step="Indic Translator",
                    status="skipped",
                    detail="Detected English text; translation not required.",
                ),
            )

        s = self.settings
        lang_label = LANGUAGE_LABELS.get(lang, lang)
        base_lang = lang.split("-")[0]

        if s.TRANSLATOR_API_URL and s.TRANSLATOR_API_KEY:
            try:
                url = s.TRANSLATOR_API_URL.strip().rstrip("/")
                if s.TRANSLATOR_PROVIDER == "sarvam" and url in {
                    "https://sarvam.ai",
                    "http://sarvam.ai",
                    "https://api.sarvam.ai",
                }:
                    url = "https://api.sarvam.ai/translate"

                async with httpx.AsyncClient(timeout=30.0) as client:
                    if s.TRANSLATOR_PROVIDER == "sarvam":
                        resp = await client.post(
                            url,
                            headers={
                                "api-subscription-key": s.TRANSLATOR_API_KEY,
                                "Content-Type": "application/json",
                            },
                            json={
                                "input": raw_text[:1000],
                                "source_language_code": "auto",
                                "target_language_code": "en-IN",
                                "mode": "formal",
                                "model": "mayura:v1",
                            },
                        )
                        resp.raise_for_status()
                        data = resp.json()
                        translated = data.get("translated_text") or data.get("output") or raw_text

                    elif s.TRANSLATOR_PROVIDER == "google":
                        resp = await client.post(
                            url,
                            params={"key": s.TRANSLATOR_API_KEY},
                            json={"q": raw_text, "source": base_lang, "target": "en", "format": "text"},
                        )
                        resp.raise_for_status()
                        data = resp.json()
                        translated = data["data"]["translations"][0]["translatedText"]

                    else:
                        # Bhashini ULCA / generic REST translator
                        headers = {"Authorization": s.TRANSLATOR_API_KEY, "Content-Type": "application/json"}
                        if s.TRANSLATOR_USER_ID:
                            headers["userID"] = s.TRANSLATOR_USER_ID
                        resp = await client.post(
                            url,
                            headers=headers,
                            json={"text": raw_text, "source_language": base_lang, "target_language": "en"},
                        )
                        resp.raise_for_status()
                        data = resp.json()
                        translated = (
                            data.get("translated_text")
                            or data.get("translation")
                            or data.get("output")
                            or raw_text
                        )

                return TranslationResult(
                    original_language=lang,
                    translated_text=translated.strip(),
                    step_status=PipelineStepStatus(
                        step="Indic Translator",
                        status="completed",
                        detail=f"Detected {lang_label}; translated to English via {s.TRANSLATOR_PROVIDER} API.",
                    ),
                )
            except Exception as exc:
                stubbed = _stub_translate_code_switched(raw_text, lang)
                return TranslationResult(
                    original_language=lang,
                    translated_text=stubbed,
                    step_status=PipelineStepStatus(
                        step="Indic Translator",
                        status="stubbed",
                        detail=f"Detected {lang_label}. Live translator failed ({exc}); used stub fallback.",
                    ),
                )

        stubbed = _stub_translate_code_switched(raw_text, lang)
        return TranslationResult(
            original_language=lang,
            translated_text=stubbed,
            step_status=PipelineStepStatus(
                step="Indic Translator",
                status="stubbed",
                detail=f"Detected {lang_label}; translated via Indic stub (set TRANSLATOR_API_URL/KEY for live API).",
            ),
        )
