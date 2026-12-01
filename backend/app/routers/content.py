"""Generation jobs and the saved notes / quizzes / flashcards / schedules."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..ids import MAX_ID, BodyId, Id
from ..models import Attempt, Card, Course, Deck, Job, NotesSet, Plan, PlanSession, Question, Quiz
from ..scheduler.planner import PlanError, Topic, build_plan
from ..services import generation as gen
from .core import or_404

router = APIRouter()


# ------------------------------------------------------------------ jobs
class Selection(BaseModel):
    material_ids: list[BodyId] = Field(min_length=1, max_length=50)
    unit_from: int | None = Field(default=None, ge=1, le=MAX_ID)
    unit_to: int | None = Field(default=None, ge=1, le=MAX_ID)
    title: str | None = Field(default=None, max_length=160)
    model: str | None = Field(default=None, max_length=80)


class QuizIn(Selection):
    count: int = Field(default=10, ge=1, le=50)
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    types: list[str] = Field(default_factory=lambda: ["single", "multiple", "true_false"], min_length=1)


class CardsIn(Selection):
    count: int = Field(default=15, ge=1, le=100)


def job_out(j: Job) -> dict:
    return {
        "id": j.id, "course_id": j.course_id, "kind": j.kind, "status": j.status, "progress": j.progress,
        "message": j.message, "warnings": j.warnings, "error": j.error, "result_id": j.result_id,
        "model": j.model, "created_at": j.created_at, "finished_at": j.finished_at,
    }


def _start(kind: str, cid: int, body: BaseModel, bg: BackgroundTasks, db: Session):
    try:
        job = gen.create_job(db, cid, kind, body.model_dump())
    except gen.GenerationError as e:
        raise HTTPException(422, str(e)) from e
    bg.add_task(gen.run_job, job.id)
    return job_out(job)


@router.post("/courses/{cid}/notes/generate", status_code=202)
def gen_notes(cid: Id, body: Selection, bg: BackgroundTasks, db: Session = Depends(get_db)):
    return _start("notes", cid, body, bg, db)


@router.post("/courses/{cid}/quizzes/generate", status_code=202)
def gen_quiz(cid: Id, body: QuizIn, bg: BackgroundTasks, db: Session = Depends(get_db)):
    if any(t not in gen.QUESTION_TYPES for t in body.types):
        raise HTTPException(422, "Unknown question type.")
    return _start("quiz", cid, body, bg, db)


@router.post("/courses/{cid}/flashcards/generate", status_code=202)
def gen_cards(cid: Id, body: CardsIn, bg: BackgroundTasks, db: Session = Depends(get_db)):
    return _start("flashcards", cid, body, bg, db)


@router.get("/jobs/{jid}")
def get_job(jid: Id, db: Session = Depends(get_db)):
    return job_out(or_404(db.get(Job, jid), "Job"))


@router.post("/jobs/{jid}/cancel")
def cancel_job(jid: Id, db: Session = Depends(get_db)):
    j = or_404(db.get(Job, jid), "Job")
    if j.status in ("queued", "running"):
        j.cancel_requested = True
        db.commit()
    return job_out(j)


# ------------------------------------------------------------------ notes
def _delete(db: Session, model, oid: int, what: str):
    db.delete(or_404(db.get(model, oid), what))
    db.commit()


@router.get("/courses/{cid}/notes")
def list_notes(cid: Id, db: Session = Depends(get_db)):
    return [{"id": n.id, "title": n.title, "model": n.model, "created_at": n.created_at,
             "entry_count": len(n.entries), "warnings": n.warnings}
            for n in db.scalars(select(NotesSet).where(NotesSet.course_id == cid).order_by(NotesSet.created_at.desc()))]


@router.get("/notes/{nid}")
def get_notes(nid: Id, db: Session = Depends(get_db)):
    n = or_404(db.get(NotesSet, nid), "Notes")
    return {"id": n.id, "course_id": n.course_id, "title": n.title, "model": n.model, "warnings": n.warnings,
            "created_at": n.created_at,
            "entries": [{"id": e.id, "material_id": e.material_id, "material_name": e.material_name,
                         "unit_kind": e.unit_kind, "unit_no": e.unit_no, "heading": e.heading,
                         "body_md": e.body_md} for e in n.entries]}


@router.delete("/notes/{nid}", status_code=204)
def delete_notes(nid: Id, db: Session = Depends(get_db)):
    _delete(db, NotesSet, nid, "Notes")


# ------------------------------------------------------------------ quizzes
@router.get("/courses/{cid}/quizzes")
def list_quizzes(cid: Id, db: Session = Depends(get_db)):
    out = []
    for q in db.scalars(select(Quiz).where(Quiz.course_id == cid).order_by(Quiz.created_at.desc())):
        best = db.scalars(select(Attempt).where(Attempt.quiz_id == q.id).order_by(Attempt.score.desc())).first()
        n = db.scalar(select(func.count()).select_from(Attempt).where(Attempt.quiz_id == q.id))
        out.append({"id": q.id, "title": q.title, "difficulty": q.difficulty, "question_count": len(q.questions),
                    "requested_count": q.requested_count, "model": q.model, "created_at": q.created_at,
                    "warnings": q.warnings, "attempts": n, "best_score": best.score if best else None})
    return out


def _question(q: Question, answers: bool) -> dict:
    d = {"id": q.id, "type": q.type, "prompt": q.prompt, "options": q.options, "refs": q.refs}
    if answers:
        d |= {"correct": q.correct, "explanation": q.explanation}
    return d


@router.get("/quizzes/{qid}")
def get_quiz(qid: Id, answers: bool = False, db: Session = Depends(get_db)):
    q = or_404(db.get(Quiz, qid), "Quiz")
    return {"id": q.id, "course_id": q.course_id, "title": q.title, "difficulty": q.difficulty,
            "requested_count": q.requested_count, "warnings": q.warnings, "model": q.model,
            "questions": [_question(x, answers) for x in q.questions]}


class AttemptIn(BaseModel):
    answers: dict[int, list[int]] = Field(default_factory=dict)  # question id -> chosen option indexes


@router.post("/quizzes/{qid}/attempts", status_code=201)
def submit_attempt(qid: Id, body: AttemptIn, db: Session = Depends(get_db)):
    q = or_404(db.get(Quiz, qid), "Quiz")
    results, score = [], 0
    for x in q.questions:
        chosen = sorted(set(body.answers.get(x.id, [])))
        ok = chosen == sorted(x.correct)
        score += ok
        results.append({"question_id": x.id, "chosen": chosen, "correct": ok})
    a = Attempt(quiz_id=q.id, score=score, total=len(q.questions), answers=results)
    db.add(a)
    db.commit()
    return {"id": a.id, "score": score, "total": a.total, "created_at": a.created_at, "results": results,
            "questions": [_question(x, True) for x in q.questions]}


@router.get("/quizzes/{qid}/attempts")
def list_attempts(qid: Id, db: Session = Depends(get_db)):
    return [{"id": a.id, "score": a.score, "total": a.total, "created_at": a.created_at}
            for a in db.scalars(select(Attempt).where(Attempt.quiz_id == qid).order_by(Attempt.created_at.desc()))]


@router.delete("/quizzes/{qid}", status_code=204)
def delete_quiz(qid: Id, db: Session = Depends(get_db)):
    _delete(db, Quiz, qid, "Quiz")


# ------------------------------------------------------------------ flashcards
BOX_DAYS = [1, 2, 4, 7, 14]


def _card(c: Card) -> dict:
    return {"id": c.id, "front": c.front, "back": c.back, "refs": c.refs, "box": c.box,
            "due_on": c.due_on, "reviews": c.reviews}


@router.get("/courses/{cid}/flashcard-decks")
def list_decks(cid: Id, db: Session = Depends(get_db)):
    today = date.today()
    return [{"id": d.id, "title": d.title, "model": d.model, "created_at": d.created_at, "warnings": d.warnings,
             "card_count": len(d.cards), "due_count": sum(1 for c in d.cards if c.due_on is None or c.due_on <= today),
             "mastered": sum(1 for c in d.cards if c.box >= 3)}
            for d in db.scalars(select(Deck).where(Deck.course_id == cid).order_by(Deck.created_at.desc()))]


@router.get("/flashcard-decks/{did}")
def get_deck(did: Id, db: Session = Depends(get_db)):
    d = or_404(db.get(Deck, did), "Deck")
    return {"id": d.id, "course_id": d.course_id, "title": d.title, "model": d.model, "warnings": d.warnings,
            "cards": [_card(c) for c in d.cards]}


class ReviewIn(BaseModel):
    known: bool


@router.post("/flashcards/{fid}/review")
def review_card(fid: Id, body: ReviewIn, db: Session = Depends(get_db)):
    c = or_404(db.get(Card, fid), "Card")
    c.box = min(c.box + 1, 4) if body.known else 0
    c.due_on = date.today() + timedelta(days=BOX_DAYS[c.box] if body.known else 0)
    c.reviews += 1
    db.commit()
    return _card(c)


@router.post("/flashcard-decks/{did}/reset")
def reset_deck(did: Id, db: Session = Depends(get_db)):
    d = or_404(db.get(Deck, did), "Deck")
    for c in d.cards:
        c.box, c.due_on, c.reviews = 0, date.today(), 0
    db.commit()
    return {"ok": True}


@router.delete("/flashcard-decks/{did}", status_code=204)
def delete_deck(did: Id, db: Session = Depends(get_db)):
    _delete(db, Deck, did, "Deck")


# ------------------------------------------------------------------ schedules
class PlanIn(BaseModel):
    material_ids: list[BodyId] = Field(min_length=1)
    hours_per_day: float = Field(ge=0.25, le=16)
    exam_date: date | None = None
    days_off: list[date] = Field(default_factory=list, max_length=366)
    title: str | None = Field(default=None, max_length=160)


def _topics(db: Session, cid: int, material_ids: list[int]) -> list[Topic]:
    srcs, _ = gen.load_sources(db, cid, material_ids)
    topics: list[Topic] = []
    for _mid, group in _group_by_material(srcs):
        i = 0
        while i < len(group):
            chunk, chars = [], 0
            while i < len(group) and len(chunk) < 6 and (not chunk or chars + len(group[i].text) <= 6000):
                chunk.append(group[i])
                chars += len(group[i].text)
                i += 1
            a, b = chunk[0], chunk[-1]
            span = f"{a.unit_kind} {a.unit_no}" if a is b else f"{a.unit_kind}s {a.unit_no}–{b.unit_no}"
            hint = f" — {a.title}" if a.title else ""
            topics.append(Topic(f"{a.material_name}: {span}{hint}"[:250], chars, [
                {"material_id": a.material_id, "material_name": a.material_name, "unit_kind": a.unit_kind,
                 "unit_no": a.unit_no, "unit_to": b.unit_no}]))
    return topics


def _group_by_material(srcs):
    groups: dict[int, list] = {}
    for s in srcs:
        groups.setdefault(s.material_id, []).append(s)
    return groups.items()


def _plan_out(p: Plan) -> dict:
    return {"id": p.id, "course_id": p.course_id, "title": p.title, "exam_date": p.exam_date,
            "hours_per_day": p.hours_per_day, "start_date": p.start_date, "warnings": p.warnings,
            "created_at": p.created_at,
            "sessions": [{"id": s.id, "day": s.day, "topic": s.topic, "activity": s.activity,
                          "minutes": s.minutes, "refs": s.refs, "done": s.done} for s in p.sessions]}


@router.post("/courses/{cid}/schedules", status_code=201)
def create_plan(cid: Id, body: PlanIn, db: Session = Depends(get_db)):
    course = or_404(db.get(Course, cid), "Course")
    exam = body.exam_date or course.exam_date
    if exam is None:
        raise HTTPException(422, "Set an exam date (on the course or in this request).")
    try:
        topics = _topics(db, cid, body.material_ids)
        sessions, warns = build_plan(topics, date.today(), exam, body.hours_per_day, set(body.days_off))
    except (gen.GenerationError, PlanError) as e:
        raise HTTPException(422, str(e)) from e
    plan = Plan(course_id=cid, title=body.title or f"Revision plan — {course.name}", exam_date=exam,
                hours_per_day=body.hours_per_day, start_date=date.today(), warnings=warns)
    for s in sessions:
        plan.sessions.append(PlanSession(day=s.day, topic=s.topic, activity=s.activity, minutes=s.minutes,
                                         refs=s.refs))
    db.add(plan)
    db.commit()
    return _plan_out(plan)


@router.get("/courses/{cid}/schedules")
def list_plans(cid: Id, db: Session = Depends(get_db)):
    return [{"id": p.id, "title": p.title, "exam_date": p.exam_date, "hours_per_day": p.hours_per_day,
             "created_at": p.created_at, "warnings": p.warnings, "session_count": len(p.sessions),
             "done_count": sum(s.done for s in p.sessions)}
            for p in db.scalars(select(Plan).where(Plan.course_id == cid).order_by(Plan.created_at.desc()))]


@router.get("/schedules/{pid}")
def get_plan(pid: Id, db: Session = Depends(get_db)):
    return _plan_out(or_404(db.get(Plan, pid), "Plan"))


class SessionPatch(BaseModel):
    done: bool


@router.patch("/plan-sessions/{sid}")
def patch_session(sid: Id, body: SessionPatch, db: Session = Depends(get_db)):
    s = or_404(db.get(PlanSession, sid), "Session")
    s.done = body.done
    db.commit()
    return {"id": s.id, "done": s.done}


@router.delete("/schedules/{pid}", status_code=204)
def delete_plan(pid: Id, db: Session = Depends(get_db)):
    _delete(db, Plan, pid, "Plan")

