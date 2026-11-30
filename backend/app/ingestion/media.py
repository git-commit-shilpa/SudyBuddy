"""Find the images and videos/audio embedded in a file and say which page / slide / section they sit on.

Only *extraction* happens here (fast, no AI). Reading the pixels / speech is done later, in the
background, by `app.services.media_processing`.

Supported
  PPTX  images + embedded videos/audio on each slide        (linked, non-embedded media is reported)
  PDF   images on each page                                  (videos inside PDFs are not supported)
  DOCX  inline images in each section                        (videos inside Word files are not supported)
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from docx import Document
from docx.oxml.ns import qn
from pptx import Presentation
from pypdf import PdfReader

VIDEO_EXT = {".mp4", ".m4v", ".mov", ".wmv", ".avi", ".mkv", ".webm", ".mpg", ".mpeg", ".asf"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".wma", ".ogg", ".aac", ".flac"}


@dataclass
class MediaItem:
    unit_no: int
    kind: str  # image | video | audio
    data: bytes
    ext: str = ""
    sha: str = field(init=False)

    def __post_init__(self) -> None:
        self.sha = hashlib.sha256(self.data).hexdigest()


@dataclass
class MediaScan:
    items: list[MediaItem] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # limitations discovered while scanning


def _pptx_media(data: bytes) -> MediaScan:
    scan = MediaScan()
    prs = Presentation(io.BytesIO(data))
    linked = 0
    for i, slide in enumerate(prs.slides, start=1):
        seen_parts: set[str] = set()
        for rel in slide.part.rels.values():
            rt = rel.reltype.lower()
            is_media = rt.endswith("/image") or rt.endswith("/video") or rt.endswith("/audio") or rt.endswith("/media")
            if not is_media:
                continue
            if rel.is_external:
                linked += 1
                continue
            part = rel.target_part
            name = str(part.partname)
            if name in seen_parts:
                continue
            seen_parts.add(name)
            ext = PurePosixPath(name).suffix.lower()
            if rt.endswith("/image") or part.content_type.startswith("image/"):
                kind = "image"
            elif ext in VIDEO_EXT or part.content_type.startswith("video/"):
                kind = "video"
            elif ext in AUDIO_EXT or part.content_type.startswith("audio/"):
                kind = "audio"
            else:
                continue
            scan.items.append(MediaItem(i, kind, part.blob, ext))
    if linked:
        scan.notes.append(f"{linked} linked (not embedded) media file(s) can't be read — embed them in the PowerPoint.")
    return scan


def _pdf_media(data: bytes) -> MediaScan:
    scan = MediaScan()
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        reader.decrypt("")
    failed = 0
    for i, page in enumerate(reader.pages, start=1):
        try:
            images = list(page.images)
        except Exception:  # noqa: BLE001 - unusual filters / corrupt image streams
            failed += 1
            continue
        for img in images:
            scan.items.append(MediaItem(i, "image", img.data, PurePosixPath(img.name).suffix.lower()))
    if failed:
        scan.notes.append(f"Images on {failed} page(s) use an unsupported format and can't be read.")
    scan.notes.append("Videos inside PDF files are not supported.")
    return scan


def docx_images_by_block(doc) -> dict[int, list[bytes]]:
    """Map block index (paragraph/table order in the body) -> image blobs in that block."""
    out: dict[int, list[bytes]] = {}
    for idx, child in enumerate(doc.element.body.iterchildren()):
        for blip in child.iter(qn("a:blip")):
            rid = blip.get(qn("r:embed"))
            if rid and rid in doc.part.related_parts:
                out.setdefault(idx, []).append(doc.part.related_parts[rid].blob)
    return out


def scan_media(kind: str, data: bytes, docx_unit_images: dict[int, list[bytes]] | None = None) -> MediaScan:
    """`docx_unit_images` maps unit_no -> image blobs (the DOCX parser knows the section split)."""
    if kind == "pptx":
        return _pptx_media(data)
    if kind == "pdf":
        return _pdf_media(data)
    scan = MediaScan()
    for unit_no, blobs in (docx_unit_images or {}).items():
        for b in blobs:
            scan.items.append(MediaItem(unit_no, "image", b))
    scan.notes.append("Videos inside Word files are not supported.")
    return scan


def docx_unit_images(data: bytes) -> dict[int, list[bytes]]:
    """Re-run the DOCX section split and return unit_no -> images. Kept next to the parser's logic."""
    from .parsers import docx_blocks_and_units

    doc = Document(io.BytesIO(data))
    return docx_blocks_and_units(doc)[1]
