"""Turn PDF / PPTX / DOCX files into numbered units (page, slide or section).

Limitations (surfaced to users as warnings):
* This module reads embedded *text* only. Pictures and video are found by `media.py` and read later
  by a local vision model and Whisper. Vector-drawn SmartArt/charts are not readable.
* DOCX files have no fixed pages, so they are split into sections at headings (or into
  roughly equal chunks when there are none) and referenced as "Section N".
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from pptx import Presentation
from pypdf import PdfReader

ALLOWED = {".pdf": "pdf", ".pptx": "pptx", ".docx": "docx"}
UNIT_KIND = {"pdf": "page", "pptx": "slide", "docx": "section"}
DOCX_CHUNK_CHARS = 3500


class IngestionError(Exception):
    """A user-facing, safe-to-display problem with an uploaded file."""


@dataclass
class ParsedUnit:
    unit_no: int
    title: str | None
    text: str


@dataclass
class ParsedDoc:
    file_type: str
    unit_kind: str
    units: list[ParsedUnit]
    warnings: list[str] = field(default_factory=list)


def _clean(text: str) -> str:
    text = text.replace("\x00", "")
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def detect_type(filename: str, head: bytes) -> str:
    """Validate extension AND magic bytes; return the canonical type."""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED:
        raise IngestionError("Unsupported file type. Please upload a PDF, PPTX or DOCX file.")
    kind = ALLOWED[ext]
    if kind == "pdf" and not head.lstrip()[:5] == b"%PDF-":
        raise IngestionError("This file has a .pdf extension but is not a valid PDF.")
    if kind in {"pptx", "docx"} and not head.startswith(b"PK\x03\x04"):
        raise IngestionError(f"This file has a .{kind} extension but is not a valid {kind.upper()} file.")
    return kind


def check_zip_safety(data: bytes, kind: str, max_uncompressed: int) -> None:
    """Reject zip bombs and files that are not really the claimed OOXML format."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
            if len(infos) > 5000:
                raise IngestionError("The file contains too many internal parts and was rejected.")
            if sum(i.file_size for i in infos) > max_uncompressed:
                raise IngestionError("The file expands to an unsafe size and was rejected.")
            names = {i.filename for i in infos}
    except (zipfile.BadZipFile, NotImplementedError) as e:
        # NotImplementedError: zipfile refuses an entry whose "version needed to extract" is newer than it understands.
        # It is a malformed or unsupported file like any other, so it gets the same clean rejection (found by fuzzing).
        raise IngestionError("The file is corrupted or not a valid Office document.") from e
    needed = "ppt/presentation.xml" if kind == "pptx" else "word/document.xml"
    if needed not in names:
        raise IngestionError(f"The file is not a valid {kind.upper()} document.")


def parse_pdf(data: bytes) -> ParsedDoc:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise IngestionError("This PDF is password-protected. Remove the password and re-upload.")
        units, blank = [], []
        for i, page in enumerate(reader.pages, start=1):
            try:
                text = _clean(page.extract_text() or "")
            except Exception:  # noqa: BLE001 - one bad page must not kill the document
                text = ""
            first = text.split("\n", 1)[0][:120] if text else None
            units.append(ParsedUnit(i, first, text))
            if len(text) < 20:
                blank.append(i)
    except IngestionError:
        raise
    except Exception as e:  # noqa: BLE001
        raise IngestionError("The PDF could not be read. It may be corrupted.") from e
    warnings = _limitations("pdf")
    if blank:
        shown = ", ".join(map(str, blank[:15])) + ("…" if len(blank) > 15 else "")
        warnings.append(
            f"{len(blank)} page(s) have no readable text (page {shown}); they look scanned or "
            "image-only and will be skipped."
        )
    return ParsedDoc("pdf", "page", units, warnings)


def _shape_texts(shapes) -> list[str]:
    out: list[str] = []
    for sh in shapes:
        if getattr(sh, "shape_type", None) == 6 and hasattr(sh, "shapes"):  # group
            out += _shape_texts(sh.shapes)
        elif getattr(sh, "has_table", False) and sh.has_table:
            for row in sh.table.rows:
                cells = [c.text_frame.text.strip() for c in row.cells if c.text_frame.text.strip()]
                if cells:
                    out.append(" | ".join(cells))
        elif getattr(sh, "has_text_frame", False) and sh.has_text_frame:
            t = sh.text_frame.text.strip()
            if t:
                out.append(t)
    return out


def parse_pptx(data: bytes) -> ParsedDoc:
    try:
        prs = Presentation(io.BytesIO(data))
        units, blank = [], []
        for i, slide in enumerate(prs.slides, start=1):
            title = None
            if slide.shapes.title is not None and slide.shapes.title.has_text_frame:
                title = slide.shapes.title.text_frame.text.strip() or None
            parts = _shape_texts(slide.shapes)
            if slide.has_notes_slide:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                if notes:
                    parts.append(f"Speaker notes: {notes}")
            text = _clean("\n".join(parts))
            units.append(ParsedUnit(i, title or (text.split("\n", 1)[0][:120] if text else None), text))
            if len(text) < 20:
                blank.append(i)
    except Exception as e:  # noqa: BLE001
        raise IngestionError("The PPTX could not be read. It may be corrupted.") from e
    warnings = _limitations("pptx")
    if blank:
        warnings.append(
            f"{len(blank)} slide(s) have little or no text (slide "
            f"{', '.join(map(str, blank[:15]))}{'…' if len(blank) > 15 else ''}); "
            "they may contain only images and will be skipped."
        )
    return ParsedDoc("pptx", "slide", units, warnings)


def _iter_docx_blocks(doc):
    for child in doc.element.body.iterchildren():
        if child.tag.endswith("}p"):
            yield Paragraph(child, doc)
        elif child.tag.endswith("}tbl"):
            yield Table(child, doc)


def _heading_level(p: Paragraph) -> int | None:
    name = (p.style.name if p.style is not None else "") or ""
    m = re.match(r"(?:Heading|Title)\s*(\d)?", name, re.I)
    if m:
        return int(m.group(1)) if m.group(1) else 1
    return None


def docx_blocks_and_units(doc) -> tuple[list[ParsedUnit], dict[int, list[bytes]]]:
    """Split a Word document into sections and say which images belong to which section."""
    from .media import docx_images_by_block

    blocks: list[tuple[int | None, str, int]] = []  # (heading level, text, body block index)
    for idx, b in enumerate(_iter_docx_blocks(doc)):
        if isinstance(b, Paragraph):
            t = b.text.strip()
            if t:
                blocks.append((_heading_level(b), t, idx))
        else:
            for row in b.rows:
                cells = []
                for c in row.cells:
                    ct = c.text.strip()
                    if ct and ct not in cells:
                        cells.append(ct)
                if cells:
                    blocks.append((None, " | ".join(cells), idx))

    levels = [lv for lv, _, _ in blocks if lv]
    split_at = min(levels) if levels else None
    sections: list[tuple[str | None, list[tuple[str, int]]]] = []
    for lv, t, idx in blocks:
        if split_at is not None and lv == split_at:
            sections.append((t[:120], [(t, idx)]))
        elif sections:
            sections[-1][1].append((t, idx))
        else:
            sections.append((None, [(t, idx)]))

    units: list[ParsedUnit] = []
    first_idx: list[int] = []  # body index where each unit starts
    for title, lines in sections:
        chunk, size, part = [], 0, 1
        for line, idx in lines:
            if size + len(line) > DOCX_CHUNK_CHARS and chunk:
                units.append(_docx_unit(len(units) + 1, title, part, [c for c, _ in chunk]))
                first_idx.append(chunk[0][1])
                chunk, size, part = [], 0, part + 1
            chunk.append((line, idx))
            size += len(line) + 1
        if chunk:
            units.append(_docx_unit(len(units) + 1, title, part, [c for c, _ in chunk]))
            first_idx.append(chunk[0][1])

    images: dict[int, list[bytes]] = {}
    for idx, blobs in docx_images_by_block(doc).items():
        owner = 1
        for n, start in enumerate(first_idx, start=1):
            if start <= idx:
                owner = n
        images.setdefault(owner, []).extend(blobs)
    if images and not units:  # a document that is only pictures
        units.append(ParsedUnit(1, None, ""))
    return units, images


def parse_docx(data: bytes) -> ParsedDoc:
    try:
        doc = Document(io.BytesIO(data))
        units, _images = docx_blocks_and_units(doc)
        has_headings = any(_heading_level(p) for p in doc.paragraphs if p.text.strip())
    except Exception as e:  # noqa: BLE001
        raise IngestionError("The DOCX could not be read. It may be corrupted.") from e
    warnings = _limitations("docx")
    if units and not has_headings:
        warnings.append(
            "No headings were found, so the document was split into equal-sized sections "
            "(Section 1, 2, …) instead of by topic."
        )
    return ParsedDoc("docx", "section", units, warnings)


def _docx_unit(no: int, title: str | None, part: int, lines: list[str]) -> ParsedUnit:
    label = title if (title and part == 1) else (f"{title} (cont.)" if title else None)
    return ParsedUnit(no, label, _clean("\n".join(lines)))


def _limitations(kind: str) -> list[str]:
    base = ("Images are read with a local vision model, so handwriting, tiny text and complex diagrams "
            "may be read imperfectly.")
    if kind == "docx":
        return [base, "Word files have no fixed pages, so references point to numbered sections. "
                      "Videos inside Word files are not supported."]
    if kind == "pdf":
        return [base, "Videos inside PDF files are not supported."]
    return [base, "Videos and audio embedded in slides are transcribed (speech) and their frames read; "
                  "linked (not embedded) media can't be."]


def parse_file(kind: str, data: bytes) -> ParsedDoc:
    return {"pdf": parse_pdf, "pptx": parse_pptx, "docx": parse_docx}[kind](data)
