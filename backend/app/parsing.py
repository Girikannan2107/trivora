"""Parsing and chunking.

Formats: PDF (pypdf, page numbers kept), DOCX (python-docx, headings and tables kept), PPTX
(python-pptx, one section per slide), Markdown, plain text, meeting transcripts, email exports
(.eml), CSV, pasted text. Scanned PDFs and images need the optional OCR extra.

Templates decide how a document is cut into chunks:

* ``meeting`` — speaker turns grouped into chunks, never splitting a turn.
* ``email``   — headers become the section; quoted replies are dropped.
* ``report`` / ``general`` — split at headings, then at paragraphs (~900 characters).
* ``table``   — rows kept whole with the header row repeated.
* ``presentation`` — one chunk per slide.
"""

from __future__ import annotations

import csv
import email
import email.policy
import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

ALLOWED_EXT = {".pdf", ".docx", ".pptx", ".md", ".markdown", ".txt", ".eml", ".csv", ".vtt"}
OCR_EXT = {".png", ".jpg", ".jpeg"}

TARGET = 900
MAX = 1400


class ParseError(ValueError):
    pass


@dataclass
class Parsed:
    text: str
    source_type: str
    pages: List[Tuple[int, str]] = field(default_factory=list)  # (page number, text) when the format has pages
    meta: dict = field(default_factory=dict)


@dataclass
class Chunk:
    ord: int
    section: str
    page: Optional[int]
    text: str


def safe_filename(name: str) -> str:
    name = Path(name or "upload").name
    name = re.sub(r"[^A-Za-z0-9._ -]+", "_", name).strip(" .") or "upload"
    return name[:120]


MAX_UNPACKED_MB = 200  # a Word or PowerPoint file is a zip; refuse one that expands past this
MAX_ARCHIVE_RATIO = 200  # or that is compressed more than 200:1 (a "zip bomb")
MAX_PDF_PAGES = 500  # a 4 MB upload with more pages than this is not a normal hub document


def _check_archive(data: bytes, ext: str) -> None:
    import zipfile

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            total = sum(i.file_size for i in z.infolist())
    except zipfile.BadZipFile:
        return  # not a zip at all: the parser reports it as damaged or mislabelled
    if total > MAX_UNPACKED_MB * 1024 * 1024 or total > MAX_ARCHIVE_RATIO * max(len(data), 1):
        raise ParseError(f"This {ext} file expands to {total // (1024 * 1024)} MB when unpacked, which is "
                         "more than Echo reads. Save it again without embedded media, or upload a PDF.")


def parse_file(filename: str, data: bytes) -> Parsed:
    ext = Path(filename).suffix.lower()
    if ext in OCR_EXT:
        raise ParseError(f"'{filename}' is an image and needs OCR, which this deployment does not run. "
                         "Upload a digital document instead.")
    if ext not in ALLOWED_EXT:
        raise ParseError(f"File type '{ext or 'unknown'}' is not accepted. Allowed: "
                         + ", ".join(sorted(ALLOWED_EXT)))
    binary = {".pdf": (_pdf, "PDF"), ".docx": (_docx, "Word document"), ".pptx": (_pptx, "PowerPoint file")}
    if ext in (".docx", ".pptx"):
        _check_archive(data, ext)
    if ext in binary:
        parser, label = binary[ext]
        try:
            return parser(data)
        except ParseError:
            raise
        except Exception as exc:  # damaged, truncated, password-protected or mislabelled file
            raise ParseError(f"This {label} could not be read: it may be damaged, password-protected or not "
                             f"really a {ext} file ({type(exc).__name__}).") from exc
    if ext == ".eml":
        return _eml(data)
    if ext == ".csv":
        return _csv(data)
    text = data.decode("utf-8", errors="replace").replace("\r\n", "\n").strip()
    if ext == ".vtt":
        text = re.sub(r"^\d\d:\d\d.*-->.*$\n?", "", text, flags=re.M).replace("WEBVTT", "").strip()
        return Parsed(text, "transcript")
    return Parsed(text, "md" if ext in (".md", ".markdown") else ("transcript" if _looks_meeting(text) else "txt"))


_COLS = re.compile(r"\S(?: ?\S)*")  # a cell: words separated by single spaces


def _pdf_structure(raw: str) -> str:
    """Give PDF text the structure a DOCX already has. pypdf's layout mode keeps table rows on one
    line and blank lines between blocks; from that: table rows become "| a | b |" lines, a short
    line alone at the top of a block becomes a "## heading", and lines that wrapped in the middle of
    a sentence are joined again (otherwise the sentence is cut in two and its second half is lost)."""
    blocks, cur = [], []
    for line in raw.splitlines():
        if line.strip():
            cur.append(line.rstrip())
        elif cur:
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)
    out: List[str] = []
    for block in blocks:
        rows = [ln for ln in block if re.search(r"\S {3,}\S.* {3,}\S|\S {3,}\S", ln.strip())]
        if len(rows) >= 2 and len(rows) == len(block):  # a table: every line has column gaps
            out.append("\n".join("| " + " | ".join(_COLS.findall(ln.strip())) + " |" for ln in block))
            continue
        lines = [re.sub(r"\s{2,}", " ", ln.strip()) for ln in block]
        first = lines[0]
        if (len(lines) > 1 and len(first.split()) <= 6 and len(first) <= 60 and not re.search(r"[.,:;!?]$", first)
                and first[:1].isupper() and len(lines[1].split()) >= 4):
            out.append("## " + first)
            lines = lines[1:]
        para: List[str] = []
        for ln in lines:
            new_item = re.match(r"^(?:[-*•]|\d+[.)])\s", ln) or re.match(r"^[A-Z][\w .'-]{0,40}:\s", ln)
            if para and not new_item and not re.search(r"[.!?:]$", para[-1]):
                para[-1] += " " + ln
            else:
                para.append(ln)
        out.append("\n".join(para))
    return "\n\n".join(out)


def _pdf_page(page) -> str:
    try:
        return _pdf_structure(page.extract_text(extraction_mode="layout") or "")
    except Exception:  # noqa: BLE001 — an unusual PDF: fall back to plain extraction
        return (page.extract_text() or "").strip()


def _pdf(data: bytes) -> Parsed:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if len(reader.pages) > MAX_PDF_PAGES:
        raise ParseError(f"This PDF has {len(reader.pages):,} pages; the limit is {MAX_PDF_PAGES}. Split it and upload the parts.")
    pages = [(i + 1, _pdf_page(p).strip()) for i, p in enumerate(reader.pages)]
    text = "\n\n".join(t for _, t in pages if t)
    if len(text) < 35 * max(len(pages), 1):
        raise ParseError("This PDF has almost no text layer (a scan). It needs OCR, which this deployment does not run.")
    return Parsed(text, "pdf", pages=[p for p in pages if p[1]])


def _docx(data: bytes) -> Parsed:
    import docx  # python-docx

    d = docx.Document(io.BytesIO(data))
    lines: List[str] = []
    for block in d.element.body.iterchildren():
        tag = block.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = docx.text.paragraph.Paragraph(block, d)
            t = para.text.strip()
            if not t:
                continue
            style = (para.style.name or "").lower() if para.style is not None else ""
            if style.startswith("heading") or style == "title":
                level = int(re.sub(r"\D", "", style) or 1)
                lines.append("#" * min(level, 4) + " " + t)
            elif style.startswith("list"):
                lines.append("- " + t)
            else:
                lines.append(t)
        elif tag == "tbl":
            table = docx.table.Table(block, d)
            for row in table.rows:
                lines.append("| " + " | ".join(c.text.strip() for c in row.cells) + " |")
    return Parsed("\n\n".join(lines).strip(), "docx")


def _pptx(data: bytes) -> Parsed:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    out = []
    for i, slide in enumerate(prs.slides, start=1):
        parts = []
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip():
                parts.append(shape.text_frame.text.strip())
            elif getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    parts.append(" | ".join(c.text.strip() for c in row.cells))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
            parts.append("Notes: " + slide.notes_slide.notes_text_frame.text.strip())
        if parts:
            out.append(f"## Slide {i}\n" + "\n".join(parts))
    return Parsed("\n\n".join(out), "pptx")


def _eml(data: bytes) -> Parsed:
    msg = email.message_from_bytes(data, policy=email.policy.default)
    body = msg.get_body(preferencelist=("plain", "html"))
    text = body.get_content() if body else ""
    if body is not None and body.get_content_type() == "text/html":
        text = re.sub(r"<[^>]+>", " ", text)
    text = "\n".join(line for line in text.splitlines() if not line.startswith(">")).strip()
    header = "\n".join(f"{h}: {msg[h]}" for h in ("From", "To", "Date", "Subject") if msg[h])
    return Parsed(f"{header}\n\n{text}", "email", meta={"subject": str(msg["Subject"] or ""), "date": str(msg["Date"] or "")})


def _csv(data: bytes) -> Parsed:
    rows = list(csv.reader(io.StringIO(data.decode("utf-8", errors="replace"))))
    lines = ["| " + " | ".join(c.strip() for c in r) + " |" for r in rows if any(c.strip() for c in r)]
    return Parsed("\n".join(lines), "csv")


# ---- templates -------------------------------------------------------------

_SPEAKER = re.compile(r"^\s*(?:\[\d{1,2}:\d{2}(?::\d{2})?\]\s*)?([A-Z][\w.' -]{1,40}):\s+\S")


def _looks_meeting(text: str) -> bool:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    return sum(1 for ln in lines if _SPEAKER.match(ln)) >= 3


def classify_template(text: str, source_type: str) -> str:
    head = "\n".join(text.splitlines()[:8])
    if source_type == "email" or (re.search(r"^From:", head, re.M) and re.search(r"^Subject:", head, re.M)):
        return "email"
    if source_type == "pptx":
        return "presentation"
    if source_type == "transcript" or _looks_meeting(text):
        return "meeting"
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if lines and sum(1 for ln in lines if ln.strip().startswith("|")) / len(lines) > 0.5:
        return "table"
    if len(re.findall(r"^#{1,4}\s", text, re.M)) >= 2:
        return "report"
    return "general"


# ---- chunking --------------------------------------------------------------

def _sections(text: str) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    current, buf = "", []
    for line in text.splitlines():
        m = re.match(r"^#{1,4}\s+(.+)$", line.strip())
        if m:
            if "\n".join(buf).strip():
                out.append((current, "\n".join(buf).strip()))
            current, buf = m.group(1).strip(), []
        else:
            buf.append(line)
    if "\n".join(buf).strip():
        out.append((current, "\n".join(buf).strip()))
    return out


def _pack(paragraphs: List[str], target: int = TARGET) -> List[str]:
    out, cur = [], ""
    for p in paragraphs:
        p = p.strip()
        if not p:
            continue
        if len(p) > MAX:  # split very long paragraphs at sentence ends
            for s in re.split(r"(?<=[.!?])\s+", p):
                if cur and len(cur) + len(s) > target:
                    out.append(cur.strip())
                    cur = ""
                cur += (" " if cur else "") + s
            continue
        if cur and len(cur) + len(p) > target:
            out.append(cur.strip())
            cur = ""
        cur += ("\n\n" if cur else "") + p
    if cur.strip():
        out.append(cur.strip())
    return out


def chunk_document(parsed: Parsed, template: str, title: str = "") -> List[Chunk]:
    text = parsed.text
    chunks: List[Chunk] = []

    def add(section: str, body: str, page: Optional[int] = None) -> None:
        if body.strip():
            chunks.append(Chunk(len(chunks), section[:300], page, body.strip()))

    if parsed.pages:
        for page_no, page_text in parsed.pages:
            for section, body in _sections(page_text) or [("", page_text)]:
                for piece in _pack(body.split("\n\n")):
                    add(section or f"Page {page_no}", piece, page_no)
        return chunks

    if template == "meeting":
        turns, cur = [], ""
        for line in text.splitlines():
            if _SPEAKER.match(line) and cur:
                turns.append(cur)
                cur = line
            else:
                cur += ("\n" if cur else "") + line
        if cur.strip():
            turns.append(cur)
        for piece in _pack(turns, target=TARGET):
            first = _SPEAKER.match(piece.splitlines()[0])
            add("Meeting" + (f" · {first.group(1)}" if first else ""), piece)
        return chunks

    if template == "email":
        head, _, body = text.partition("\n\n")
        subject = re.search(r"^Subject:\s*(.+)$", head, re.M)
        section = "Email · " + (subject.group(1).strip() if subject else title)
        for piece in _pack(body.split("\n\n")):
            add(section, head + "\n\n" + piece if len(chunks) == 0 else piece)
        return chunks

    if template == "table":
        lines = [ln for ln in text.splitlines() if ln.strip()]
        header = lines[0] if lines else ""
        rows = [ln for ln in lines[1:] if not re.match(r"^\|?\s*-{2,}", ln)]
        group: List[str] = []
        for row in rows:
            group.append(row)
            if sum(len(r) for r in group) > TARGET:
                add("Table", header + "\n" + "\n".join(group))
                group = []
        if group:
            add("Table", header + "\n" + "\n".join(group))
        return chunks

    for section, body in _sections(text) or [("", text)]:
        for piece in _pack(re.split(r"\n\s*\n", body)):
            add(section, piece)
    return chunks


def sha256(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()
