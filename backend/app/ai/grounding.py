"""Helpers that keep generated content tied to the source text."""

from __future__ import annotations

import re
from dataclasses import dataclass

STOP = set(
    "the a an and or of to in on for with by is are was were be been it its this that these those as at "
    "from which what who whom whose how why when where do does did not no can could should would will "
    "may might must than then so such into about over under between also true false following statement "
    "select all answer correct source says state states question".split()
)


def tokens(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in STOP or (len(w) < 3 and not w.isdigit()):  # numbers matter in study material, keep them
            continue
        out.add(w[:-1] if w.endswith("s") and len(w) > 4 else w)
    return out


def is_grounded(claim: str, source: str, min_shared: int = 2) -> bool:
    """True if the claim shares enough content words with the cited source text.

    This is a deliberately lenient guard against invented content: it cannot prove a statement is
    correct, but it rejects items that have (almost) nothing to do with the cited page/slide.
    """
    c = tokens(claim)
    if not c:
        return False
    need = min(min_shared, len(c))
    return len(c & tokens(source)) >= need


def norm(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


@dataclass
class Src:
    material_id: int
    material_name: str
    unit_kind: str
    unit_no: int
    title: str | None
    text: str

    def ref(self) -> dict:
        return {
            "material_id": self.material_id,
            "material_name": self.material_name,
            "unit_kind": self.unit_kind,
            "unit_no": self.unit_no,
        }


def batch_sources(srcs: list[Src], max_chars: int = 5000, max_units: int = 4) -> list[list[Src]]:
    """Group consecutive units of the same material so each LLM call has a bounded context."""
    batches: list[list[Src]] = []
    cur: list[Src] = []
    size = 0
    for s in srcs:
        if cur and (
            s.material_id != cur[0].material_id or size + len(s.text) > max_chars or len(cur) >= max_units
        ):
            batches.append(cur)
            cur, size = [], 0
        cur.append(s)
        size += len(s.text)
    if cur:
        batches.append(cur)
    return batches


def allocate(total: int, weights: list[int]) -> list[int]:
    """Split `total` across batches proportionally to weights (largest remainder)."""
    if not weights:
        return []
    s = sum(weights) or 1
    raw = [total * w / s for w in weights]
    out = [int(r) for r in raw]
    order = sorted(range(len(raw)), key=lambda i: raw[i] - out[i], reverse=True)
    for i in order[: total - sum(out)]:
        out[i] += 1
    return out
