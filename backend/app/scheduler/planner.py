"""Deterministic revision planner (no LLM): spreads topics over the days left before the exam."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta


@dataclass
class Topic:
    name: str
    chars: int
    refs: list[dict]


@dataclass
class Session:
    day: date
    topic: str
    activity: str  # study | review | practice
    minutes: int
    refs: list[dict] = field(default_factory=list)


class PlanError(Exception):
    pass


CHARS_PER_MIN = 200  # ~ reading + note-taking + understanding
MIN_TOPIC_MIN, MAX_TOPIC_MIN = 10, 90


def topic_minutes(chars: int) -> int:
    return int(min(MAX_TOPIC_MIN, max(MIN_TOPIC_MIN, round(chars / CHARS_PER_MIN))))


def build_plan(
    topics: list[Topic], start: date, exam: date, hours_per_day: float, days_off: set[date] | None = None
) -> tuple[list[Session], list[str]]:
    if exam <= start:
        raise PlanError("The exam date must be after today.")
    if not 0.25 <= hours_per_day <= 16:
        raise PlanError("Study hours per day must be between 0.25 and 16.")
    if not topics:
        raise PlanError("There is nothing to schedule — no readable topics in the selected material.")
    days_off = days_off or set()
    days = [start + timedelta(d) for d in range((exam - start).days) if start + timedelta(d) not in days_off]
    if not days:
        raise PlanError("Every day before the exam is marked as a day off.")
    cap = round(hours_per_day * 60)
    warnings: list[str] = []

    # Demand: pass 1 study, pass 2 review (40%), plus a practice block (25%) before the exam.
    tasks: list[tuple[str, str, int, list[dict]]] = [
        ("study", t.name, topic_minutes(t.chars), t.refs) for t in topics
    ]
    tasks += [("review", t.name, max(5, round(topic_minutes(t.chars) * 0.4)), t.refs) for t in topics]
    tasks += [("practice", t.name, max(5, round(topic_minutes(t.chars) * 0.25)), t.refs) for t in topics]
    demand = sum(m for _, _, m, _ in tasks)
    supply = cap * len(days)

    scale = 1.0
    if demand > supply:
        scale = supply / demand
        warnings.append(
            f"Time is tight: the material needs about {math.ceil(demand / 60)} h but only "
            f"{supply / 60:.1f} h are available, so every session was shortened to "
            f"{round(scale * 100)}%. Add study hours or days to cover it properly."
        )
        if scale < 0.5:
            warnings.append("Coverage will be shallow — consider narrowing the selected material.")
    target = min(cap, math.ceil(demand * scale / len(days)))  # spread evenly instead of cramming early

    sessions: list[Session] = []
    di, free = 0, target
    for act, name, mins, refs in tasks:
        left = max(1, math.floor(mins * scale)) if scale < 1 else mins
        while left > 0 and di < len(days):
            put = min(left, free)
            if put > 0:
                if sessions and sessions[-1].day == days[di] and sessions[-1].topic == name \
                        and sessions[-1].activity == act:
                    sessions[-1].minutes += put
                else:
                    sessions.append(Session(days[di], name, act, put, refs))
                left -= put
                free -= put
            if free <= 0:
                di += 1
                free = target if di >= len(days) else min(cap, target)
        if di >= len(days) and left > 0:  # rounding spill: add to the last day within hard cap
            last = sessions[-1]
            last.minutes += left
    return sessions, warnings
