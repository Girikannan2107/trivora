"""Multi-format ingestion & PaddleOCR API adapter (backend/app/ingest.py)."""

from __future__ import annotations

import base64
import csv
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import httpx
from pypdf import PdfReader
from pptx import Presentation

from .config import get_settings
from .models import PipelineStepStatus, SourceType


@dataclass
class IngestedContent:
    raw_text: str
    source_type: SourceType
    ocr_step: PipelineStepStatus


class PaddleOCRAdapter:
    """Adapter for external PaddleOCR HTTP API with intelligent stub fallback."""

    def __init__(self) -> None:
        self.settings = get_settings()

    async def extract_text(self, file_bytes: bytes, filename: str) -> tuple[str, PipelineStepStatus]:
        url = self.settings.PADDLEOCR_API_URL
        token = self.settings.PADDLEOCR_API_KEY

        if url:
            try:
                headers = {}
                if token:
                    headers["Authorization"] = f"Bearer {token}"

                async with httpx.AsyncClient(timeout=45.0) as client:
                    # Try multipart upload first; many PaddleOCR microservices accept either file or base64 JSON
                    files = {"file": (filename, file_bytes)}
                    resp = await client.post(url, headers=headers, files=files)
                    if resp.status_code == 415 or resp.status_code == 422:
                        b64 = base64.b64encode(file_bytes).decode("utf-8")
                        resp = await client.post(
                            url,
                            headers={**headers, "Content-Type": "application/json"},
                            json={"image": b64, "filename": filename},
                        )
                    resp.raise_for_status()
                    payload = resp.json()

                    # Normalize common PaddleOCR response formats
                    if isinstance(payload, dict):
                        if "text" in payload and isinstance(payload["text"], str):
                            extracted = payload["text"]
                        elif "results" in payload and isinstance(payload["results"], list):
                            lines = [
                                item.get("text", "") if isinstance(item, dict) else str(item)
                                for item in payload["results"]
                            ]
                            extracted = "\n".join(line for line in lines if line)
                        elif "data" in payload:
                            extracted = str(payload["data"])
                        else:
                            extracted = str(payload)
                    else:
                        extracted = str(payload)

                    return extracted.strip(), PipelineStepStatus(
                        step="PaddleOCR",
                        status="completed",
                        detail=f"Extracted {len(extracted)} chars from '{filename}' via live PaddleOCR API.",
                    )
            except Exception as exc:
                stub_text = self._stub_ocr(filename, reason=f"PaddleOCR API error ({exc}); used stub fallback")
                return stub_text, PipelineStepStatus(
                    step="PaddleOCR",
                    status="stubbed",
                    detail=f"Live PaddleOCR call failed ({exc}); fell back to OCR stub for '{filename}'.",
                )

        stub_text = self._stub_ocr(filename, reason="PADDLEOCR_API_URL not configured")
        return stub_text, PipelineStepStatus(
            step="PaddleOCR",
            status="stubbed",
            detail=f"PaddleOCR stub used for scanned artifact '{filename}' (configure PADDLEOCR_API_URL for live OCR).",
        )

    @staticmethod
    def _stub_ocr(filename: str, reason: str) -> str:
        return (
            f"[OCR Stub Output for {filename} — {reason}]\n"
            "Architecture Whiteboard Review (Platform & Infra Team):\n"
            "Decision: Adopted Redis Cluster + PgBouncer connection pooling to stabilize PostgreSQL p99 latency under 85ms.\n"
            "Constraint: Single primary Postgres instance could not sustain >400 concurrent analytics connections."
        )


def _extract_pdf_text(file_bytes: bytes) -> tuple[str, bool]:
    """Return (extracted_text, looks_scanned)."""
    reader = PdfReader(io.BytesIO(file_bytes))
    pages_text = []
    for page in reader.pages:
        txt = (page.extract_text() or "").strip()
        if txt:
            pages_text.append(txt)
    combined = "\n\n".join(pages_text).strip()
    page_count = max(len(reader.pages), 1)
    looks_scanned = len(combined) < (35 * page_count)
    return combined, looks_scanned


def _extract_pptx_text(file_bytes: bytes) -> str:
    prs = Presentation(io.BytesIO(file_bytes))
    slides_out = []
    for idx, slide in enumerate(prs.slides, start=1):
        chunks = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                txt = shape.text_frame.text.strip()
                if txt:
                    chunks.append(txt)
            elif shape.has_table:
                for row in shape.table.rows:
                    row_vals = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                    if row_vals:
                        chunks.append(" | ".join(row_vals))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                chunks.append(f"[Speaker Notes]: {notes}")
        if chunks:
            slides_out.append(f"--- Slide {idx} ---\n" + "\n".join(chunks))
    return "\n\n".join(slides_out).strip()


def _extract_csv_text(file_bytes: bytes) -> str:
    decoded = file_bytes.decode("utf-8", errors="replace")
    reader = csv.reader(io.StringIO(decoded))
    rows = [" | ".join(cell.strip() for cell in row) for row in reader if any(c.strip() for c in row)]
    return "\n".join(rows)


async def extract_document_content(
    filename: str,
    file_bytes: Optional[bytes] = None,
    raw_text_override: Optional[str] = None,
    explicit_source_type: Optional[SourceType] = None,
) -> IngestedContent:
    """Route uploaded files or raw text to the proper parser or PaddleOCR."""
    if raw_text_override is not None and file_bytes is None:
        stype: SourceType = explicit_source_type or "text"
        return IngestedContent(
            raw_text=raw_text_override.strip(),
            source_type=stype,
            ocr_step=PipelineStepStatus(
                step="PaddleOCR",
                status="skipped",
                detail="Text/transcript payload provided directly; OCR not required.",
            ),
        )

    assert file_bytes is not None
    ext = Path(filename).suffix.lower()
    ocr = PaddleOCRAdapter()

    if ext in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"}:
        text, step = await ocr.extract_text(file_bytes, filename)
        return IngestedContent(raw_text=text, source_type="scan", ocr_step=step)

    if ext == ".pdf":
        text, looks_scanned = _extract_pdf_text(file_bytes)
        if looks_scanned:
            ocr_text, step = await ocr.extract_text(file_bytes, filename)
            final_text = ocr_text if len(ocr_text) >= len(text) else text
            return IngestedContent(raw_text=final_text, source_type="scan", ocr_step=step)
        return IngestedContent(
            raw_text=text,
            source_type="pdf",
            ocr_step=PipelineStepStatus(
                step="PaddleOCR",
                status="skipped",
                detail=f"Digital PDF parsed with pypdf ({len(text)} chars).",
            ),
        )

    if ext == ".pptx":
        text = _extract_pptx_text(file_bytes)
        return IngestedContent(
            raw_text=text,
            source_type="pptx",
            ocr_step=PipelineStepStatus(
                step="PaddleOCR",
                status="skipped",
                detail=f"PowerPoint parsed with python-pptx ({len(text)} chars).",
            ),
        )

    if ext == ".csv":
        text = _extract_csv_text(file_bytes)
        return IngestedContent(
            raw_text=text,
            source_type="text",
            ocr_step=PipelineStepStatus(
                step="PaddleOCR",
                status="skipped",
                detail=f"CSV parsed ({len(text)} chars).",
            ),
        )

    # .txt, .md, transcripts
    text = file_bytes.decode("utf-8", errors="replace").strip()
    inferred_type: SourceType = explicit_source_type or ("transcript" if "transcript" in filename.lower() else "text")
    return IngestedContent(
        raw_text=text,
        source_type=inferred_type,
        ocr_step=PipelineStepStatus(
            step="PaddleOCR",
            status="skipped",
            detail=f"Plain text/markdown parsed ({len(text)} chars).",
        ),
    )
