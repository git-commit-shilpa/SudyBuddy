"""Health, AI status/settings, courses and materials."""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..ai.client import LLMError, get_llm
from ..config import get_settings
from ..db import get_db
from ..ingestion import parsers
from ..models import Course, Material, Setting, Unit
from ..services.generation import get_model

log = logging.getLogger("studybuddy")
router = APIRouter()


def or_404(obj, what: str = "Item"):
    if obj is None:
        raise HTTPException(404, f"{what} not found.")
    return obj


# ------------------------------------------------------------------ health / AI
@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"status": "ok"}


@router.get("/ai/status")
def ai_status(db: Session = Depends(get_db)):
    model = get_model(db)
    try:
        models = get_llm().list_models()
    except LLMError as e:
        return {"available": False, "message": str(e), "model": model, "model_installed": False, "models": []}
    names = [m["name"] for m in models]
    installed = model in names or f"{model}:latest" in names
    msg = "Ready" if installed else f"Model '{model}' is not installed. Run `ollama pull {model}` or choose another."
    return {"available": True, "message": msg, "model": model, "model_installed": installed, "models": models}


class ModelIn(BaseModel):
    model: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9._:/\-]+$")


@router.put("/settings/model")
def set_model(body: ModelIn, db: Session = Depends(get_db)):
    try:
        names = [m["name"] for m in get_llm().list_models()]
    except LLMError as e:
        raise HTTPException(503, str(e)) from e
    if body.model not in names:
        raise HTTPException(422, f"'{body.model}' is not installed locally. Installed: {', '.join(names) or 'none'}.")
    row = db.get(Setting, "model") or Setting(key="model", value=body.model)
    row.value = body.model
    db.add(row)
    db.commit()
    return {"model": body.model}


# ------------------------------------------------------------------ courses
class CourseIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    color: str = Field(default="indigo", pattern=r"^(indigo|violet|rose|amber|emerald|sky|teal|orange)$")
    exam_date: date | None = None


class CoursePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    color: str | None = Field(default=None, pattern=r"^(indigo|violet|rose|amber|emerald|sky|teal|orange)$")
    exam_date: date | None = None
    clear_exam_date: bool = False


def course_out(db: Session, c: Course) -> dict:
    from ..models import Deck, NotesSet, Plan, Quiz

    def n(model):
        return db.scalar(select(func.count()).select_from(model).where(model.course_id == c.id)) or 0

    return {
        "id": c.id, "name": c.name, "description": c.description, "color": c.color,
        "exam_date": c.exam_date, "created_at": c.created_at,
        "counts": {"materials": n(Material), "notes": n(NotesSet), "quizzes": n(Quiz),
                   "decks": n(Deck), "plans": n(Plan)},
    }


@router.get("/courses")
def list_courses(db: Session = Depends(get_db)):
    return [course_out(db, c) for c in db.scalars(select(Course).order_by(Course.created_at.desc()))]


@router.post("/courses", status_code=201)
def create_course(body: CourseIn, db: Session = Depends(get_db)):
    c = Course(**body.model_dump())
    db.add(c)
    db.commit()
    return course_out(db, c)


@router.get("/courses/{cid}")
def get_course(cid: int, db: Session = Depends(get_db)):
    return course_out(db, or_404(db.get(Course, cid), "Course"))


@router.patch("/courses/{cid}")
def patch_course(cid: int, body: CoursePatch, db: Session = Depends(get_db)):
    c = or_404(db.get(Course, cid), "Course")
    data = body.model_dump(exclude_unset=True, exclude={"clear_exam_date"})
    for k, v in data.items():
        if k != "exam_date" and v is not None:
            setattr(c, k, v)
    if body.clear_exam_date:
        c.exam_date = None
    elif "exam_date" in data:
        c.exam_date = body.exam_date
    db.commit()
    return course_out(db, c)


@router.delete("/courses/{cid}", status_code=204)
def delete_course(cid: int, db: Session = Depends(get_db)):
    c = or_404(db.get(Course, cid), "Course")
    paths = [m.stored_path for m in c.materials]
    db.delete(c)
    db.commit()
    for p in paths:
        _remove_file(p)


# ------------------------------------------------------------------ materials
def material_out(m: Material) -> dict:
    return {
        "id": m.id, "course_id": m.course_id, "filename": m.filename, "file_type": m.file_type,
        "size_bytes": m.size_bytes, "unit_kind": m.unit_kind, "unit_count": m.unit_count,
        "usable_units": m.usable_units, "status": m.status, "warnings": m.warnings, "error": m.error,
        "created_at": m.created_at,
    }


def _remove_file(rel: str) -> None:
    try:
        (get_settings().uploads_dir / rel).unlink(missing_ok=True)
    except OSError:  # pragma: no cover
        log.warning("could not delete %s", rel)


@router.get("/courses/{cid}/materials")
def list_materials(cid: int, db: Session = Depends(get_db)):
    or_404(db.get(Course, cid), "Course")
    return [material_out(m) for m in db.scalars(
        select(Material).where(Material.course_id == cid).order_by(Material.created_at))]


@router.post("/courses/{cid}/materials", status_code=201)
async def upload_material(cid: int, file: UploadFile, db: Session = Depends(get_db)):
    s = get_settings()
    or_404(db.get(Course, cid), "Course")
    limit = s.max_upload_mb * 1024 * 1024
    data = bytearray()
    while chunk := await file.read(1024 * 1024):
        data += chunk
        if len(data) > limit:
            raise HTTPException(413, f"File is larger than the {s.max_upload_mb} MB limit.")
    data = bytes(data)
    name = (file.filename or "upload").replace("\\", "/").rsplit("/", 1)[-1][:200] or "upload"
    if not data:
        raise HTTPException(422, "The file is empty.")
    try:
        kind = parsers.detect_type(name, data[:16])
        if kind in ("pptx", "docx"):
            parsers.check_zip_safety(data, kind, s.max_uncompressed_mb * 1024 * 1024)
        doc = parsers.parse_file(kind, data)
    except parsers.IngestionError as e:
        raise HTTPException(422, str(e)) from e

    rel = f"{cid}/{uuid.uuid4().hex}.{kind}"  # server-chosen name: no path traversal possible
    dest = s.uploads_dir / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)

    usable = [u for u in doc.units if len(u.text) >= s.min_unit_chars]
    m = Material(
        course_id=cid, filename=name, stored_path=rel, file_type=kind, size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(), unit_kind=doc.unit_kind, unit_count=len(doc.units),
        usable_units=len(usable), warnings=doc.warnings, status="ready",
    )
    if not usable:
        m.status = "failed"
        m.error = ("No readable text was found. The file may be scanned or made of images — "
                   "StudyBuddy cannot read images (no OCR). Upload a text-based version.")
    dup = db.scalar(select(Material).where(Material.course_id == cid, Material.sha256 == m.sha256))
    if dup:
        m.warnings = [*m.warnings, f"This file looks identical to '{dup.filename}' that you already uploaded."]
    for u in doc.units:
        m.units.append(Unit(unit_no=u.unit_no, title=u.title, text=u.text, usable=len(u.text) >= s.min_unit_chars))
    db.add(m)
    db.commit()
    return material_out(m)


@router.get("/materials/{mid}/units")
def material_units(mid: int, db: Session = Depends(get_db)):
    m = or_404(db.get(Material, mid), "Material")
    return {"material": material_out(m), "units": [
        {"unit_no": u.unit_no, "title": u.title, "usable": u.usable, "text": u.text} for u in m.units]}


@router.delete("/materials/{mid}", status_code=204)
def delete_material(mid: int, db: Session = Depends(get_db)):
    m = or_404(db.get(Material, mid), "Material")
    path = m.stored_path
    db.delete(m)
    db.commit()
    _remove_file(path)
