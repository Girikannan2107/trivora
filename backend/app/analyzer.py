"""AI Analyzer Engine: Gemma 4 + LightRAG Dual-Level Extraction (backend/app/analyzer.py)."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

import httpx

from .config import get_settings
from .models import (
    DualLevelExtractionResult,
    ExtractedEntity,
    ExtractedKnowledgeUnit,
    MemoryType,
    PipelineStepStatus,
)

LIGHTRAG_JSON_SCHEMA_PROMPT = """You are Project Echo's Incubation Hub Institutional Memory Extractor using LightRAG dual-level extraction.
Analyze the provided startup pitch note, mentor review, postmortem, or cohort transcript and extract:
1. "entities": Low-level entities across categories ONLY from ["Systems", "Tools", "People", "Metrics"].
2. "knowledge_units": High-level incubation hub memory units across types ONLY from ["DECISION", "REJECTED_DECISION", "PROBLEM_SOLUTION", "CONSTRAINT_CHANGE"].
   Each unit MUST include:
   - "memory_type": one of the 4 allowed types
   - "summary": concise statement of the startup/mentor decision, rejected approach, solved blocker, or regulatory/infra constraint change
   - "rationale_or_constraint": the explicit technical, regulatory, GTM, or operational rationale/blocker behind it
   - "confidence_score": float between 0.0 and 1.0

Return STRICT JSON matching:
{
  "entities": [{"name": "...", "category": "Systems|Tools|People|Metrics", "context": "..."}],
  "knowledge_units": [{"memory_type": "...", "summary": "...", "rationale_or_constraint": "...", "confidence_score": 0.9}]
}
"""


class GemmaClient:
    """Unified Gemma 4 LLM API adapter (Google AI Studio / OpenRouter / HuggingFace / vLLM)."""

    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def is_configured(self) -> bool:
        return bool(self.settings.GEMMA_API_URL and self.settings.GEMMA_API_KEY)

    async def generate_json(self, system_prompt: str, user_prompt: str) -> Optional[Dict[str, Any]]:
        text = await self.generate_text(system_prompt, user_prompt, json_mode=True)
        if not text:
            return None
        cleaned = text.strip()
        # Strip markdown fences if model wrapped JSON
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
            if match:
                try:
                    return json.loads(match.group(0))
                except json.JSONDecodeError:
                    return None
        return None

    async def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool = False,
    ) -> Optional[str]:
        if not self.is_configured:
            return None

        s = self.settings
        base_url = s.GEMMA_API_URL.strip().rstrip("/")
        is_bare_google = base_url in {
            "https://googleapis.com",
            "http://googleapis.com",
            "https://generativelanguage.googleapis.com",
        }

        try:
            async with httpx.AsyncClient(timeout=45.0) as client:
                if s.GEMMA_PROVIDER == "google_ai_studio" or is_bare_google:
                    # Try OpenAI-compatible Google AI Studio endpoint first if configured as openai_compatible,
                    # otherwise use native generateContent (supporting both generativelanguage and aiplatform AQ. keys).
                    candidate_calls = []

                    if s.GEMMA_PROVIDER == "openai_compatible":
                        oai_url = (
                            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
                            if is_bare_google
                            else base_url
                        )
                        oai_payload: Dict[str, Any] = {
                            "model": s.GEMMA_MODEL_NAME,
                            "temperature": 0.1,
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                        }
                        if json_mode:
                            oai_payload["response_format"] = {"type": "json_object"}
                        candidate_calls.append(("openai", oai_url, oai_payload))

                    gen_cfg: Dict[str, Any] = {"temperature": 0.1}
                    if json_mode:
                        gen_cfg["responseMimeType"] = "application/json"
                    native_payload = {
                        "systemInstruction": {"parts": [{"text": system_prompt}]},
                        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                        "generationConfig": gen_cfg,
                    }

                    if "generateContent" in base_url:
                        candidate_calls.append(("google_native", base_url, native_payload))
                    else:
                        gl_base = (
                            "https://generativelanguage.googleapis.com/v1beta"
                            if is_bare_google
                            else base_url
                        )
                        candidate_calls.append(
                            (
                                "google_native",
                                f"{gl_base}/models/{s.GEMMA_MODEL_NAME}:generateContent?key={s.GEMMA_API_KEY}",
                                native_payload,
                            )
                        )
                        if s.GEMMA_API_KEY.startswith("AQ."):
                            candidate_calls.append(
                                (
                                    "google_native",
                                    f"https://aiplatform.googleapis.com/v1/publishers/google/models/{s.GEMMA_MODEL_NAME}:generateContent?key={s.GEMMA_API_KEY}",
                                    native_payload,
                                )
                            )

                    for kind, url, body in candidate_calls:
                        try:
                            headers = (
                                {
                                    "Authorization": f"Bearer {s.GEMMA_API_KEY}",
                                    "Content-Type": "application/json",
                                }
                                if kind == "openai"
                                else {"Content-Type": "application/json"}
                            )
                            resp = await client.post(url, headers=headers, json=body)
                            if resp.status_code >= 400:
                                continue
                            data = resp.json()
                            if kind == "openai":
                                return data["choices"][0]["message"]["content"]
                            return data["candidates"][0]["content"]["parts"][0]["text"]
                        except Exception:
                            continue
                    return None

                # OpenAI-compatible (OpenRouter, vLLM, HuggingFace TGI/Router, Groq, etc.)
                payload_oai: Dict[str, Any] = {
                    "model": s.GEMMA_MODEL_NAME,
                    "temperature": 0.1,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                }
                if json_mode:
                    payload_oai["response_format"] = {"type": "json_object"}

                resp = await client.post(
                    base_url,
                    headers={
                        "Authorization": f"Bearer {s.GEMMA_API_KEY}",
                        "Content-Type": "application/json",
                    },
                    json=payload_oai,
                )
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"]
        except Exception:
            return None


def _heuristic_extract_entities(text: str) -> List[ExtractedEntity]:
    """Deterministic low-level entity extraction fallback for Systems, Tools, People, Metrics."""
    entities: List[ExtractedEntity] = []
    seen = set()

    catalog = {
        "Systems": [
            "Account Aggregator", "DigiLocker", "OCEN", "UPI", "ONDC", "RBI Sandbox",
            "PostgreSQL", "Supabase", "SQLite", "Kafka", "Redis", "GraphQL", "REST",
            "ClickHouse", "Offline Sync", "Voice Onboarding", "Credit Underwriting",
        ],
        "Tools": [
            "RapidOCR", "LightRAG", "Gemma 4", "FastAPI", "Sarvam AI", "Bhashini",
            "Opus", "PgBouncer", "pgvector", "Docker", "Kubernetes",
        ],
        "Metrics": [
            "p99 latency", "p95 latency", "KYC turnaround", "onboarding drop-off",
            "3G bandwidth", "sync conflict", "N+1 queries", "burn rate", "conversion rate",
        ],
    }

    lowered = text.lower()
    for category, terms in catalog.items():
        for term in terms:
            if term.lower() in lowered and (term, category) not in seen:
                seen.add((term, category))
                entities.append(ExtractedEntity(name=term, category=category, context="Detected in document"))

    # People pattern like "@Name" or "Speaker: Name" or "Lead: Name"
    for match in re.finditer(r"(?:^|\n)\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s*:", text):
        person = match.group(1).strip()
        if person not in {"Decision", "Rejected", "Problem", "Solution", "Constraint", "Note", "Action"}:
            if (person, "People") not in seen:
                seen.add((person, "People"))
                entities.append(ExtractedEntity(name=person, category="People", context="Meeting participant / author"))

    return entities[:16]


def _split_rationale(sentence: str) -> tuple[str, str]:
    """Split a statement into (summary, rationale_or_constraint) around causal connectors."""
    for sep in [" because ", " due to ", " since ", " as it ", " — ", " - "]:
        idx = sentence.lower().find(sep)
        if idx > 15:
            left = sentence[:idx].strip(" .")
            right = sentence[idx + len(sep) :].strip(" .")
            return left, f"{sep.strip().capitalize()}: {right}" if sep.strip() in {"because", "due to", "since"} else right
    return sentence.strip(), "Captured directly from engineering artifact context."


def _heuristic_extract_units(text: str) -> List[ExtractedKnowledgeUnit]:
    """Deterministic dual-level fallback when Gemma 4 API key is not configured."""
    units: List[ExtractedKnowledgeUnit] = []
    # Split by newlines and sentence boundaries
    raw_lines = [line.strip() for line in re.split(r"[\n]+|(?<=[.!?])\s+", text) if len(line.strip()) > 22]

    for line in raw_lines:
        low = line.lower()
        clean_line = re.sub(r"^(?:decision|rejected|problem|solution|constraint(?:\s+change)?)\s*:\s*", "", line, flags=re.I).strip()

        mtype: Optional[MemoryType] = None
        conf = 0.84

        if any(k in low for k in ["rejected", "ruled out", "do not use", "did not adopt", "avoid", "dropped"]):
            mtype = "REJECTED_DECISION"
            conf = 0.91
        elif any(k in low for k in ["migrated", "offloaded", "replaced", "removed the", "now supports", "constraint", "eliminated", "streaming pipeline"]):
            mtype = "CONSTRAINT_CHANGE"
            conf = 0.89
        elif any(k in low for k in ["fixed", "solved", "resolved", "workaround", "mitigated", "root cause", "solution"]):
            mtype = "PROBLEM_SOLUTION"
            conf = 0.87
        elif any(k in low for k in ["decided", "adopted", "selected", "chose", "standardized", "decision:", "will use"]):
            mtype = "DECISION"
            conf = 0.88

        if mtype:
            summary, rationale = _split_rationale(clean_line)
            units.append(
                ExtractedKnowledgeUnit(
                    memory_type=mtype,
                    summary=summary,
                    rationale_or_constraint=rationale,
                    confidence_score=conf,
                )
            )

    # Guarantee at least one structured unit if document has substantial technical text
    if not units and len(text.strip()) > 40:
        first_chunk = text.strip().split("\n")[0][:240]
        units.append(
            ExtractedKnowledgeUnit(
                memory_type="DECISION",
                summary=first_chunk,
                rationale_or_constraint="Documented engineering record requiring institutional tracking.",
                confidence_score=0.76,
            )
        )

    return units[:8]


async def analyze_document_dual_level(
    translated_text: str,
    title: str,
    project_name: str,
    team_name: str,
) -> tuple[DualLevelExtractionResult, PipelineStepStatus]:
    """Run LightRAG Dual-Level Extraction using Gemma 4 (with deterministic fallback)."""
    gemma = GemmaClient()
    user_prompt = (
        f"Title: {title}\nProject: {project_name}\nTeam: {team_name}\n\n"
        f"Content:\n{translated_text[:9000]}"
    )

    if gemma.is_configured:
        raw_json = await gemma.generate_json(LIGHTRAG_JSON_SCHEMA_PROMPT, user_prompt)
        if raw_json and isinstance(raw_json.get("knowledge_units"), list):
            entities: List[ExtractedEntity] = []
            for ent in raw_json.get("entities", []):
                try:
                    entities.append(ExtractedEntity(**ent))
                except Exception:
                    continue

            units: List[ExtractedKnowledgeUnit] = []
            for unit in raw_json.get("knowledge_units", []):
                try:
                    units.append(ExtractedKnowledgeUnit(**unit))
                except Exception:
                    continue

            if units:
                return (
                    DualLevelExtractionResult(
                        entities=entities,
                        knowledge_units=units,
                        analyzer_mode="gemma4",
                    ),
                    PipelineStepStatus(
                        step="Gemma 4 + LightRAG",
                        status="completed",
                        detail=f"Extracted {len(entities)} entities and {len(units)} knowledge units via Gemma 4.",
                    ),
                )

    entities = _heuristic_extract_entities(translated_text)
    units = _heuristic_extract_units(translated_text)
    mode_detail = (
        "Gemma 4 API unavailable/returned invalid JSON; used deterministic LightRAG fallback."
        if gemma.is_configured
        else "Used deterministic LightRAG extraction stub (configure GEMMA_API_URL/KEY for live Gemma 4)."
    )
    return (
        DualLevelExtractionResult(
            entities=entities,
            knowledge_units=units,
            analyzer_mode="stub",
        ),
        PipelineStepStatus(
            step="Gemma 4 + LightRAG",
            status="stubbed",
            detail=f"{mode_detail} Extracted {len(entities)} entities and {len(units)} candidate units.",
        ),
    )
