"""Read the images and videos in an uploaded file (background job) and attach what was read to the
page / slide / section it came from, so generated content and citations stay exact."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from sqlalchemy.orm import Session

from ..ai.client import LLMError, get_llm
from ..ai.speech import SpeechError, get_transcriber, release_speech_model
from ..config import get_settings
from ..db import session_factory
from ..ingestion import imaging
from ..ingestion.media import MediaItem, docx_unit_images, scan_media
from ..models import Material, Setting

log = logging.getLogger("studybuddy")
PREFIX = "Images & video: "  # marks warnings written here so a re-run can replace them
MAX_MEDIA_TEXT = 8000


def get_vision_model(db: Session) -> str:
    row = db.get(Setting, "vision_model")
    return row.value if row else get_settings().default_vision_model


def count_media(kind: str, data: bytes) -> int:
    """Cheap pre-scan used at upload time to decide whether background reading is needed."""
    return len(_scan(kind, data).items)


def _scan(kind: str, data: bytes):
    return scan_media(kind, data, docx_unit_images(data) if kind == "docx" else None)


def _is_none(text: str) -> bool:
    t = text.strip().strip(".!\"'`*").upper()
    return t in {"NONE", "N/A", ""} or (t.startswith("NONE") and len(t) < 12)


def process_material(material_id: int) -> None:
    s = get_settings()
    with session_factory()() as db:
        m = db.get(Material, material_id)
        if m is None:
            return
        try:
            _process(db, m, s)
        except Exception:  # noqa: BLE001 - never leave a file stuck in "processing"
            log.exception("media processing crashed for material %s", material_id)
            db.rollback()
            m = db.get(Material, material_id)
            m.warnings = [*[w for w in m.warnings if not w.startswith(PREFIX)],
                          PREFIX + "reading images/videos stopped unexpectedly; text from the rest was kept."]
            _finish(db, m, s)


def _process(db: Session, m: Material, s) -> None:
    data = (s.uploads_dir / m.stored_path).read_bytes()
    scan = _scan(m.file_type, data)
    units = {u.unit_no: u for u in m.units}
    for u in units.values():
        u.media_text = []

    items, seen, dups = [], set(), 0
    for it in scan.items:  # the same logo repeated on every slide carries no information
        if it.sha in seen:
            dups += 1
            continue
        seen.add(it.sha)
        items.append(it)
    notes = list(scan.notes)
    if len(items) > s.max_media_items:
        notes.append(f"Only the first {s.max_media_items} of {len(items)} images/videos were read.")
        items = items[: s.max_media_items]
    m.media_total, m.media_done, m.status = len(items), 0, "processing"
    db.commit()

    llm, vision = get_llm(), get_vision_model(db)
    llm.free_memory(keep=vision)  # make room: unload the text model while images are read
    stats = {"image": 0, "decor": 0, "small": 0, "video": 0, "audio": 0}
    problems: list[str] = []
    counters: dict[tuple[int, str], int] = {}
    vision_down = False

    def add(unit_no: int, kind: str, label: str, text: str) -> None:
        u = units.get(unit_no)
        if u is not None and text.strip():
            u.media_text = [*u.media_text, {"kind": kind, "label": label, "text": text.strip()[:MAX_MEDIA_TEXT]}]

    def read(jpeg: bytes, hint: str) -> str | None:
        nonlocal vision_down
        if vision_down:
            return None
        try:
            return llm.describe_image(image_jpeg=jpeg, model=vision, hint=hint)
        except LLMError as e:
            vision_down = True
            problems.append(f"images and video frames could not be read: {e}")
            return None

    for item in items:
        n = counters[(item.unit_no, item.kind)] = counters.get((item.unit_no, item.kind), 0) + 1
        try:
            if item.kind == "image":
                _do_image(item, n, s, read, add, stats)
            else:
                _do_av(item, n, s, read, add, stats, problems)
        except Exception:  # noqa: BLE001 - one bad item must not stop the rest
            log.exception("media item failed (unit %s, %s)", item.unit_no, item.kind)
            problems.append(f"one {item.kind} on {m.unit_kind} {item.unit_no} could not be read")
        m.media_done += 1
        db.commit()

    summary = []
    if stats["image"]:
        summary.append(f"read {stats['image']} image(s) with {vision}")
    if stats["video"]:
        summary.append(f"processed {stats['video']} video(s) (speech + on-screen text)")
    if stats["audio"]:
        summary.append(f"transcribed {stats['audio']} audio clip(s)")
    skipped = stats["decor"] + stats["small"] + dups
    if skipped:
        summary.append(f"skipped {skipped} decorative, tiny or repeated image(s)")
    m.warnings = [*[w for w in m.warnings if not w.startswith(PREFIX)],
                  *([PREFIX + "; ".join(summary).capitalize() + "."] if summary else []),
                  *[PREFIX + x for x in notes], *[PREFIX + x[0].upper() + x[1:] for x in dict.fromkeys(problems)]]
    llm.free_memory()  # done with the vision model: give the RAM back
    release_speech_model()
    _finish(db, m, s)


def _do_image(item: MediaItem, n: int, s, read, add, stats) -> None:
    jpeg = imaging.prepare_image(item.data, s.min_image_px, s.vision_max_px)
    if jpeg is None:
        stats["small"] += 1
        return
    text = read(jpeg, "")
    if text is None:
        return
    if _is_none(text):
        stats["decor"] += 1
        return
    stats["image"] += 1
    add(item.unit_no, "image", f"Image {n}", text)


def _do_av(item: MediaItem, n: int, s, read, add, stats, problems) -> None:
    name = "Video" if item.kind == "video" else "Audio"
    with tempfile.TemporaryDirectory(prefix="studybuddy-media-") as tmp:
        path = Path(tmp) / f"clip{item.ext or '.bin'}"
        path.write_bytes(item.data)
        try:
            info = imaging.probe(path)
        except Exception:  # noqa: BLE001
            problems.append(f"a {name.lower()} file has an unsupported format and was skipped")
            return
        if info.duration_s > s.max_video_minutes * 60:
            problems.append(f"a {name.lower()} longer than {s.max_video_minutes} minutes was skipped")
            return
        got = False
        if item.kind == "video" and info.has_video:
            last = ""
            for t, jpeg in imaging.sample_frames(path, s.video_frame_every_s, s.max_video_frames, s.min_image_px, s.vision_max_px):
                text = read(jpeg, f"a frame at {imaging.fmt_ts(t)} from a video")
                if text is None:
                    break
                key = "".join(ch for ch in text.lower() if ch.isalnum())
                if _is_none(text) or key == last:  # unchanged slide/scene: don't repeat it
                    continue
                last = key
                got = True
                add(item.unit_no, "video_frame", f"{name} {n} — on-screen at {imaging.fmt_ts(t)}", text)
        if info.has_audio:
            try:
                segs = get_transcriber().transcribe(path)
            except SpeechError as e:
                problems.append(str(e))
            else:
                if segs:
                    got = True
                    add(item.unit_no, "speech", f"{name} {n} — speech",
                        "\n".join(f"[{imaging.fmt_ts(x.start)}] {x.text}" for x in segs))
        elif item.kind == "video":
            problems.append("a video has no audio track, so only its on-screen text was read")
        stats["video" if item.kind == "video" else "audio"] += 1 if got else 0


def _finish(db: Session, m: Material, s) -> None:
    usable = 0
    for u in m.units:
        u.usable = len(u.full_text) >= s.min_unit_chars
        usable += u.usable
    m.usable_units = usable
    if usable:
        m.status, m.error = "ready", None
    else:
        m.status = "failed"
        m.error = ("No readable text, images or speech were found in this file. "
                   "If it contains images, check that a vision model is installed (Settings).")
    db.commit()
