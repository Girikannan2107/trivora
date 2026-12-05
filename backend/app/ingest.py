"""Multi-format ingestion & self-contained Local OCR engine (backend/app/ingest.py)."""

from __future__ import annotations


import csv
import io
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from pypdf import PdfReader
from pptx import Presentation

from .models import PipelineStepStatus, SourceType


@dataclass
class IngestedContent:
    raw_text: str
    source_type: SourceType
    ocr_step: PipelineStepStatus


class LocalOCREngine:
    """Self-contained ONNX OCR engine (RapidOCR + pypdfium2) for images & scanned PDFs."""

    _engine = None

    @staticmethod
    def available() -> bool:
        try:
            import rapidocr_onnxruntime  # noqa: F401
            import pypdfium2  # noqa: F401
            return True
        except Exception:
            return False

    @classmethod
    def _get_engine(cls):
        if cls._engine is None:
            from rapidocr_onnxruntime import RapidOCR

            cls._engine = RapidOCR()
        return cls._engine

    @classmethod
    def _ocr_pil_image(cls, pil_img) -> List[str]:
        rgb = pil_img.convert("RGB")
        import numpy as np

        arr = np.array(rgb)
        engine = cls._get_engine()
        result, _ = engine(arr)
        if not result:
            return []
        return [item[1].strip() for item in result if len(item) >= 2 and str(item[1]).strip()]

    @classmethod
    def _extract_image_sync(cls, file_bytes: bytes) -> str:
        from PIL import Image

        img = Image.open(io.BytesIO(file_bytes))
        lines = cls._ocr_pil_image(img)
        return "\n".join(lines).strip()

    @classmethod
    def _extract_scanned_pdf_sync(cls, file_bytes: bytes, max_pages: int = 12) -> tuple[str, int]:
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(file_bytes)
        total_pages = min(len(pdf), max_pages)
        page_texts: List[str] = []

        for idx in range(total_pages):
            page = pdf[idx]
            bitmap = page.render(scale=2.0)
            pil_img = bitmap.to_pil()
            lines = cls._ocr_pil_image(pil_img)
            if lines:
                page_texts.append(f"--- Page {idx + 1} ---\n" + "\n".join(lines))

        return "\n\n".join(page_texts).strip(), total_pages

    def extract_image_text(self, file_bytes: bytes, filename: str) -> tuple[str, PipelineStepStatus]:
        extracted = self._extract_image_sync(file_bytes)
        if not extracted:
            return "", PipelineStepStatus(
                step="OCR",
                status="completed",
                detail=f"Scanned image '{filename}' processed with Local OCR; no readable text detected.",
            )
        return extracted, PipelineStepStatus(
            step="OCR",
            status="completed",
            detail=f"Extracted {len(extracted)} chars from '{filename}' via Local OCR.",
        )

    def extract_scanned_pdf_text(
        self, file_bytes: bytes, filename: str
    ) -> tuple[str, PipelineStepStatus]:
        extracted, pages = self._extract_scanned_pdf_sync(file_bytes)
        return extracted, PipelineStepStatus(
            step="OCR",
            status="completed",
            detail=f"Rendered {pages} scanned PDF page(s) of '{filename}' and extracted {len(extracted)} chars via Local OCR.",
        )


def _ocr_unavailable(filename: str) -> PipelineStepStatus:
    return PipelineStepStatus(
        step="OCR",
        status="unavailable",
        detail=(f"'{filename}' needs OCR, but the OCR engine (rapidocr-onnxruntime) is not installed on this host. "
                "Upload a digital PDF, or run the backend with requirements-ocr.txt."),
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


def extract_document_content(
    filename: str,
    file_bytes: Optional[bytes] = None,
    raw_text_override: Optional[str] = None,
    explicit_source_type: Optional[SourceType] = None,
) -> IngestedContent:
    """Route uploaded files or raw text to the proper parser or Local OCR engine."""
    if raw_text_override is not None and file_bytes is None:
        stype: SourceType = explicit_source_type or "text"
        return IngestedContent(
            raw_text=raw_text_override.strip(),
            source_type=stype,
            ocr_step=PipelineStepStatus(
                step="OCR",
                status="skipped",
                detail="Text/transcript payload provided directly; OCR not required.",
            ),
        )

    assert file_bytes is not None
    ext = Path(filename).suffix.lower()
    ocr = LocalOCREngine()

    if ext in {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"}:
        if not LocalOCREngine.available():
            return IngestedContent(raw_text="", source_type="scan", ocr_step=_ocr_unavailable(filename))
        text, step = ocr.extract_image_text(file_bytes, filename)
        return IngestedContent(raw_text=text, source_type="scan", ocr_step=step)

    if ext == ".pdf":
        text, looks_scanned = _extract_pdf_text(file_bytes)
        if looks_scanned and not LocalOCREngine.available():
            return IngestedContent(raw_text=text, source_type="scan", ocr_step=_ocr_unavailable(filename))
        if looks_scanned:
            ocr_text, step = ocr.extract_scanned_pdf_text(file_bytes, filename)
            final_text = ocr_text if len(ocr_text) >= len(text) else text
            return IngestedContent(raw_text=final_text, source_type="scan", ocr_step=step)
        return IngestedContent(
            raw_text=text,
            source_type="pdf",
            ocr_step=PipelineStepStatus(
                step="OCR",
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
                step="OCR",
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
                step="OCR",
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
            step="OCR",
            status="skipped",
            detail=f"Plain text/markdown parsed ({len(text)} chars).",
        ),
    )
