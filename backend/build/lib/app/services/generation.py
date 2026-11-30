"""Background generation of notes, quizzes and flashcards, grounded in uploaded material units."""

from __future__ import annotations

import hashlib
import random
import re
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai import prompts
from ..ai.client import LLMError, get_llm
from ..ai.grounding import Src, allocate, batch_sources, is_grounded, norm
from ..config import get_settings
from ..db import session_factory
from ..models import (
    Card,
    Course,
    Deck,
    Job,
    Material,
    NoteEntry,
    NotesSet,
    Question,
    Quiz,
    Setting,
    Unit,
)

QUESTION_TYPES = {"single", "multiple", "true_false"}
MAX_PER_CALL = 5
MIN_SOURCE_CHARS = 150  # below this we refuse rather than invent content


class GenerationError(Exception):
    """User-facing reason why generation could not proceed."""


class Cancelled(Exception):
    pass


def get_model(db: Session) -> str:
    row = db.get(Setting, "model")
    return row.value if row else get_settings().default_model


# ---------------------------------------------------------------- sources
def load_sources(
    db: Session, course_id: int, material_ids: list[int], unit_from: int | None = None,
    unit_to: int | None = None,
) -> tuple[list[Src], list[str]]:
    if not material_ids:
        raise GenerationError("Select at least one material.")
    mats = db.scalars(
        select(Material).where(Material.course_id == course_id, Material.id.in_(material_ids))
    ).all()
    if len(mats) != len(set(material_ids)):
        raise GenerationError("One or more selected materials were not found in this course.")
    srcs: list[Src] = []
    warnings: list[str] = []
    for m in sorted(mats, key=lambda m: material_ids.index(m.id)):
        if m.status != "ready":
            raise GenerationError(f"'{m.filename}' can't be used: {m.error or 'it is still processing.'}")
        units = db.scalars(select(Unit).where(Unit.material_id == m.id).order_by(Unit.unit_no)).all()
        skipped = []
        for u in units:
            if unit_from and u.unit_no < unit_from or unit_to and u.unit_no > unit_to:
                continue
            if not u.usable:
                skipped.append(u.unit_no)
                continue
            srcs.append(Src(m.id, m.filename, m.unit_kind, u.unit_no, u.title, u.text))
        if skipped:
            warnings.append(
                f"{m.filename}: skipped {m.unit_kind}(s) {_ranges(skipped)} — no readable text."
            )
    total = sum(len(s.text) for s in srcs)
    if total < MIN_SOURCE_CHARS:
        raise GenerationError(
            "There is not enough readable text in the selected material to generate content "
            "without making things up. Upload text-based files (scanned/image-only pages can't be read)."
        )
    return srcs, warnings


def _strip_bullet(text: str) -> str:
    """Models often prefix their own bullet markers; we add ours when rendering."""
    return re.sub(r"^[\s\-*•·]+", "", text).strip()


def _ranges(nums: list[int]) -> str:
    nums = sorted(nums)
    out, start, prev = [], nums[0], nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
            continue
        out.append(f"{start}" if start == prev else f"{start}–{prev}")
        start = prev = n
    out.append(f"{start}" if start == prev else f"{start}–{prev}")
    return ", ".join(out)


def _label(batch: list[Src]) -> str:
    return f"{batch[0].material_name} — {batch[0].unit_kind}s"


def _tuples(batch: list[Src]):
    return [(s.unit_no, s.title, s.text) for s in batch]


# ---------------------------------------------------------------- job runner
class Ctx:
    def __init__(self, db: Session, job: Job):
        self.db, self.job = db, job
        self.llm = get_llm()

    def progress(self, frac: float, msg: str) -> None:
        self.db.refresh(self.job)
        if self.job.cancel_requested:
            raise Cancelled
        self.job.progress = round(min(max(frac, 0.0), 1.0), 3)
        self.job.message = msg[:250]
        self.db.commit()

    def ask(self, task: str, user: str, schema: dict) -> dict:
        return self.llm.generate_json(
            task=task, system=prompts.GROUNDING_RULES, user=user, schema=schema, model=self.job.model
        )


def create_job(db: Session, course_id: int, kind: str, params: dict) -> Job:
    course = db.get(Course, course_id)
    if course is None:
        raise GenerationError("Course not found.")
    mids = params.get("material_ids") or []
    load_sources(db, course_id, mids, params.get("unit_from"), params.get("unit_to"))  # fail fast
    job = Job(course_id=course_id, kind=kind, params=params, model=params.get("model") or get_model(db))
    db.add(job)
    db.commit()
    return job


def run_job(job_id: int) -> None:
    with session_factory()() as db:
        job = db.get(Job, job_id)
        if job is None:
            return
        job.status, job.message = "running", "Starting…"
        db.commit()
        ctx = Ctx(db, job)
        try:
            fn = {"notes": gen_notes, "quiz": gen_quiz, "flashcards": gen_flashcards}[job.kind]
            job.result_id = fn(ctx)
            job.status, job.progress, job.message = "done", 1.0, "Done"
        except Cancelled:
            db.rollback()
            job = db.get(Job, job_id)
            job.status, job.message = "cancelled", "Cancelled"
        except (GenerationError, LLMError) as e:
            db.rollback()
            job = db.get(Job, job_id)
            job.status, job.error = "failed", str(e)
        except Exception:  # noqa: BLE001
            db.rollback()
            job = db.get(Job, job_id)
            job.status, job.error = "failed", "Unexpected error while generating. Check the server log."
            import logging

            logging.getLogger("studybuddy").exception("job %s crashed", job_id)
        job.finished_at = datetime.now(UTC).replace(tzinfo=None)
        db.commit()


# ---------------------------------------------------------------- notes
def gen_notes(ctx: Ctx) -> int:
    p, db = ctx.job.params, ctx.db
    srcs, warns = load_sources(db, ctx.job.course_id, p["material_ids"], p.get("unit_from"), p.get("unit_to"))
    course = db.get(Course, ctx.job.course_id)
    ns = NotesSet(course_id=course.id, title=p.get("title") or f"Notes — {course.name}", model=ctx.job.model)
    db.add(ns)
    thin: list[str] = []
    for i, s in enumerate(srcs):
        ctx.progress(i / len(srcs), f"Writing notes for {s.unit_kind} {s.unit_no} of {len(srcs)}…")
        if len(s.text) < get_settings().min_unit_chars:
            thin.append(f"{s.material_name} {s.unit_kind} {s.unit_no}")
            continue
        data = ctx.ask("notes", prompts.notes_prompt(_label([s]), (s.unit_no, s.title, s.text), s.unit_kind),
                       prompts.NOTES_SCHEMA)
        points = [_strip_bullet(k) for k in data.get("key_points", []) if isinstance(k, str) and _strip_bullet(k)
                  and is_grounded(k, s.text, 1)]
        terms = [t for t in data.get("terms", []) if isinstance(t, dict) and t.get("term") and t.get("definition")
                 and is_grounded(f"{t['term']} {t['definition']}", s.text, 1)]
        summary = data.get("summary", "").strip()
        # Small models set `enough_content` unreliably, so judge by what survived grounding instead.
        if not (points or summary):
            thin.append(f"{s.material_name} {s.unit_kind} {s.unit_no}")
            continue
        if summary and not is_grounded(summary, s.text, 1):
            summary = ""
        if not points and not summary:
            thin.append(f"{s.material_name} {s.unit_kind} {s.unit_no}")
            continue
        md = (summary + "\n\n" if summary else "") + "\n".join(f"- {k}" for k in points)
        if terms:
            md += "\n\n**Key terms**\n" + "\n".join(f"- **{t['term'].strip()}** — {t['definition'].strip()}" for t in terms)
        heading = (data.get("heading") or s.title or f"{s.unit_kind.title()} {s.unit_no}").strip()[:250]
        ns.entries.append(NoteEntry(
            position=len(ns.entries), material_id=s.material_id, material_name=s.material_name,
            unit_kind=s.unit_kind, unit_no=s.unit_no, heading=heading, body_md=md.strip()))
    if thin:
        warns.append(f"No notes were written for {len(thin)} unit(s) with too little content: {', '.join(thin[:8])}"
                     + ("…" if len(thin) > 8 else ""))
    if not ns.entries:
        raise GenerationError("The selected material did not contain enough content to write notes from.")
    ns.warnings = warns
    ctx.job.warnings = warns
    db.commit()
    return ns.id


# ---------------------------------------------------------------- quiz
def _validate_question(raw: dict, allowed: set[str], by_no: dict[int, Src]) -> dict | None:
    try:
        t = raw["type"]
        q = str(raw["question"]).strip()
        opts = [str(o).strip() for o in raw["options"]]
        corr = sorted({int(c) for c in raw["correct"]})
        src = by_no.get(int(raw["unit"]))
    except (KeyError, TypeError, ValueError):
        return None
    if t not in allowed or not q or src is None:
        return None
    if t == "true_false":
        if len(corr) != 1 or corr[0] not in (0, 1):
            return None
        opts = ["True", "False"]
    else:
        lo, hi = (3, 5) if t == "single" else (4, 6)
        if not lo <= len(opts) <= hi or any(not o for o in opts):
            return None
        if len({o.lower() for o in opts}) != len(opts):
            return None
        if not corr or any(c < 0 or c >= len(opts) for c in corr):
            return None
        if t == "single" and len(corr) != 1:
            return None
        if t == "multiple" and not 2 <= len(corr) < len(opts):
            return None
    claim = q + " " + " ".join(opts[c] for c in corr) + " " + str(raw.get("explanation", ""))
    if not is_grounded(claim, src.text, 2):
        return None
    if t != "true_false":  # models like putting the answer first — shuffle deterministically
        rng = random.Random(hashlib.sha256(q.encode()).hexdigest())  # noqa: S311  # nosec B311
        order = list(range(len(opts)))
        rng.shuffle(order)
        opts = [opts[i] for i in order]
        corr = sorted(order.index(c) for c in corr)
    return {"type": t, "prompt": q, "options": opts, "correct": corr,
            "explanation": str(raw.get("explanation", "")).strip(), "refs": [src.ref()]}


def gen_quiz(ctx: Ctx) -> int:
    p, db = ctx.job.params, ctx.db
    count = int(p.get("count", 10))
    difficulty = p.get("difficulty", "medium")
    types = [t for t in p.get("types") or ["single", "multiple", "true_false"] if t in QUESTION_TYPES]
    if not types or difficulty not in prompts.DIFFICULTY_HINT or not 1 <= count <= 50:
        raise GenerationError("Invalid quiz options.")
    srcs, warns = load_sources(db, ctx.job.course_id, p["material_ids"], p.get("unit_from"), p.get("unit_to"))
    batches = batch_sources(srcs)
    quotas = allocate(count, [sum(len(s.text) for s in b) for b in batches])
    course = db.get(Course, ctx.job.course_id)
    quiz = Quiz(course_id=course.id, difficulty=difficulty, requested_count=count, model=ctx.job.model,
                title=p.get("title") or f"{difficulty.title()} quiz — {course.name}")
    db.add(quiz)
    seen: set[str] = set()
    made: list[dict] = []
    for bi, (batch, quota) in enumerate(zip(batches, quotas, strict=True)):
        by_no = {s.unit_no: s for s in batch}
        got = 0
        for _attempt in range(3):
            need = min(quota - got, MAX_PER_CALL)
            if need <= 0:
                break
            ctx.progress((bi + got / max(quota, 1)) / len(batches), f"Writing questions ({len(made)}/{count})…")
            plan = [types[(len(made) + i) % len(types)] for i in range(need)]
            data = ctx.ask("quiz", prompts.quiz_prompt(_label(batch), _tuples(batch), need, plan, difficulty),
                           prompts.QUIZ_SCHEMA)
            for raw in data.get("questions", []):
                v = _validate_question(raw, set(types), by_no) if isinstance(raw, dict) else None
                if v and norm(v["prompt"]) not in seen and got < quota:
                    seen.add(norm(v["prompt"]))
                    made.append(v)
                    got += 1
    for pos, v in enumerate(made[:count]):
        quiz.questions.append(Question(position=pos, **v))
    if not made:
        raise GenerationError("The model could not produce valid questions from this material. Try fewer "
                              "question types, other pages, or another model in Settings.")
    if len(made) < count:
        warns.append(f"Only {len(made)} of {count} requested questions could be created from the material "
                     "without inventing content (invalid or ungrounded questions were discarded).")
    quiz.warnings = warns
    ctx.job.warnings = warns
    db.commit()
    return quiz.id


# ---------------------------------------------------------------- flashcards
def gen_flashcards(ctx: Ctx) -> int:
    p, db = ctx.job.params, ctx.db
    count = int(p.get("count", 15))
    if not 1 <= count <= 100:
        raise GenerationError("Card count must be between 1 and 100.")
    srcs, warns = load_sources(db, ctx.job.course_id, p["material_ids"], p.get("unit_from"), p.get("unit_to"))
    batches = batch_sources(srcs)
    quotas = allocate(count, [sum(len(s.text) for s in b) for b in batches])
    course = db.get(Course, ctx.job.course_id)
    deck = Deck(course_id=course.id, model=ctx.job.model, title=p.get("title") or f"Flashcards — {course.name}")
    db.add(deck)
    seen: set[str] = set()
    n_made = 0
    for bi, (batch, quota) in enumerate(zip(batches, quotas, strict=True)):
        by_no = {s.unit_no: s for s in batch}
        got = 0
        for _attempt in range(3):
            need = min(quota - got, 8)
            if need <= 0:
                break
            ctx.progress((bi + got / max(quota, 1)) / len(batches), f"Writing flashcards ({n_made}/{count})…")
            data = ctx.ask("flashcards", prompts.cards_prompt(_label(batch), _tuples(batch), need),
                           prompts.CARDS_SCHEMA)
            for raw in data.get("cards", []):
                try:
                    front, back = str(raw["front"]).strip(), str(raw["back"]).strip()
                    src = by_no.get(int(raw["unit"]))
                except (KeyError, TypeError, ValueError):
                    continue
                if not front or not back or src is None or norm(front) in seen or got >= quota:
                    continue
                if not is_grounded(f"{front} {back}", src.text, 2):
                    continue
                seen.add(norm(front))
                deck.cards.append(Card(front=front, back=back, refs=[src.ref()], due_on=date.today()))
                got += 1
                n_made += 1
    if not deck.cards:
        raise GenerationError("The model could not produce valid flashcards from this material.")
    if n_made < count:
        warns.append(f"Only {n_made} of {count} requested cards could be created from the material "
                     "without inventing content.")
    deck.warnings = warns
    ctx.job.warnings = warns
    db.commit()
    return deck.id
