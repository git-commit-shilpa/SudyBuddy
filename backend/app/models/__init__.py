from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db import Base


def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def fk(table: str):
    return mapped_column(ForeignKey(f"{table}.id", ondelete="CASCADE"), index=True)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255))


class Course(Base):
    __tablename__ = "courses"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    color: Mapped[str] = mapped_column(String(16), default="indigo")
    exam_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    materials: Mapped[list["Material"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )


class Material(Base):
    __tablename__ = "materials"
    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = fk("courses")
    filename: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(512))
    file_type: Mapped[str] = mapped_column(String(8))  # pdf | pptx | docx
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    unit_kind: Mapped[str] = mapped_column(String(8))  # page | slide | section
    unit_count: Mapped[int] = mapped_column(Integer, default=0)
    usable_units: Mapped[int] = mapped_column(Integer, default=0)
    media_total: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    media_done: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(12), default="processing")  # processing|ready|failed
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    units: Mapped[list["Unit"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="Unit.unit_no"
    )


class Unit(Base):
    """One page (PDF), slide (PPTX) or section (DOCX) of a material."""

    __tablename__ = "material_units"
    __table_args__ = (UniqueConstraint("material_id", "unit_no"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    material_id: Mapped[int] = fk("materials")
    unit_no: Mapped[int] = mapped_column(Integer)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    text: Mapped[str] = mapped_column(Text, default="")
    # Text read from images / video frames / speech on this page or slide:
    # [{"kind": "image"|"video_frame"|"speech", "label": "Image 2", "text": "..."}]
    media_text: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    usable: Mapped[bool] = mapped_column(Boolean, default=True)

    @property
    def full_text(self) -> str:
        """Native text plus everything read from images and videos, labelled."""
        parts = [self.text] if self.text else []
        for m in self.media_text or []:
            parts.append(f"[{m['label']}]\n{m['text']}")
        return "\n\n".join(parts)


class Job(Base):
    __tablename__ = "generation_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = fk("courses")
    kind: Mapped[str] = mapped_column(String(16))  # notes|quiz|flashcards|schedule
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(12), default="queued")
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    message: Mapped[str] = mapped_column(String(255), default="")
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    result_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model: Mapped[str] = mapped_column(String(80), default="")
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class NotesSet(Base):
    __tablename__ = "notes_sets"
    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = fk("courses")
    title: Mapped[str] = mapped_column(String(160))
    model: Mapped[str] = mapped_column(String(80))
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    entries: Mapped[list["NoteEntry"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="NoteEntry.position"
    )


class NoteEntry(Base):
    __tablename__ = "note_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    notes_set_id: Mapped[int] = fk("notes_sets")
    position: Mapped[int] = mapped_column(Integer)
    material_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    material_name: Mapped[str] = mapped_column(String(255))
    unit_kind: Mapped[str] = mapped_column(String(8))
    unit_no: Mapped[int] = mapped_column(Integer)
    heading: Mapped[str] = mapped_column(String(255))
    body_md: Mapped[str] = mapped_column(Text)


class Quiz(Base):
    __tablename__ = "quizzes"
    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = fk("courses")
    title: Mapped[str] = mapped_column(String(160))
    difficulty: Mapped[str] = mapped_column(String(8))
    requested_count: Mapped[int] = mapped_column(Integer)
    model: Mapped[str] = mapped_column(String(80))
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    questions: Mapped[list["Question"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="Question.position"
    )


class Question(Base):
    __tablename__ = "quiz_questions"
    id: Mapped[int] = mapped_column(primary_key=True)
    quiz_id: Mapped[int] = fk("quizzes")
    position: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(12))  # single|multiple|true_false
    prompt: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(JSON)
    correct: Mapped[list] = mapped_column(JSON)  # indexes into options
    explanation: Mapped[str] = mapped_column(Text, default="")
    refs: Mapped[list] = mapped_column(JSON, default=list)


class Attempt(Base):
    __tablename__ = "quiz_attempts"
    id: Mapped[int] = mapped_column(primary_key=True)
    quiz_id: Mapped[int] = fk("quizzes")
    score: Mapped[int] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)
    answers: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Deck(Base):
    __tablename__ = "flashcard_decks"
    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = fk("courses")
    title: Mapped[str] = mapped_column(String(160))
    model: Mapped[str] = mapped_column(String(80))
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    cards: Mapped[list["Card"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="Card.id"
    )


class Card(Base):
    __tablename__ = "flashcards"
    id: Mapped[int] = mapped_column(primary_key=True)
    deck_id: Mapped[int] = fk("flashcard_decks")
    front: Mapped[str] = mapped_column(Text)
    back: Mapped[str] = mapped_column(Text)
    refs: Mapped[list] = mapped_column(JSON, default=list)
    box: Mapped[int] = mapped_column(Integer, default=0)  # Leitner box 0..4
    due_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    reviews: Mapped[int] = mapped_column(Integer, default=0)


class Plan(Base):
    __tablename__ = "revision_plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = fk("courses")
    title: Mapped[str] = mapped_column(String(160))
    exam_date: Mapped[date] = mapped_column(Date)
    hours_per_day: Mapped[float] = mapped_column(Float)
    start_date: Mapped[date] = mapped_column(Date)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    sessions: Mapped[list["PlanSession"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="PlanSession.day, PlanSession.id"
    )


class PlanSession(Base):
    __tablename__ = "plan_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = fk("revision_plans")
    day: Mapped[date] = mapped_column(Date)
    topic: Mapped[str] = mapped_column(String(255))
    activity: Mapped[str] = mapped_column(String(16))  # study|practice|review
    minutes: Mapped[int] = mapped_column(Integer)
    refs: Mapped[list] = mapped_column(JSON, default=list)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
