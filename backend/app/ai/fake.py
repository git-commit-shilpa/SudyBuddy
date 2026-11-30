"""Deterministic stand-in for Ollama. Used only by automated tests / STUDYBUDDY_LLM_PROVIDER=fake."""

from __future__ import annotations

import re


def _units(user: str) -> list[tuple[int, str]]:
    out = []
    for m in re.finditer(r"### UNIT (\d+)[^\n]*\n(.*?)(?=\n### UNIT |\Z)", user, re.S):
        out.append((int(m.group(1)), m.group(2).strip()))
    return out


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if len(s.strip()) > 15]


FAKE_IMAGE_TEXT = "Chart label: chlorophyll absorbs sunlight in the chloroplast thylakoid membranes."


class FakeLLM:
    def describe_image(self, *, image_jpeg: bytes, model: str, hint: str = "") -> str:
        return FAKE_IMAGE_TEXT

    def free_memory(self, keep: str = "") -> None:
        pass

    def list_models(self) -> list[dict]:
        return [{"name": "fake:1b", "size": 1, "parameter_size": "1B"}]

    def generate_json(self, *, task, system, user, schema, model):  # noqa: ANN001
        units = _units(user)
        if task == "notes":
            no, text = units[0]
            gap = re.search(r"MISSING SENTENCES:\n(.*)", user, re.S)
            groups: dict[str, list[str]] = {"key_points": [], "image_points": [], "video_points": []}
            current = "key_points"
            for line in text.split("\n"):
                label = re.fullmatch(r"\[(Image|Video|Audio)[^\]]*\]", line.strip())
                if label:
                    current = "image_points" if label.group(1) == "Image" else "video_points"
                    continue
                groups[current] += _sentences(line)
            if gap:  # the completeness pass: just return what was reported missing
                missing = [m[2:].strip() for m in gap.group(1).split("\n") if m.startswith("- ")]
                return {"enough_content": True, "heading": "", "summary": "", "terms": [],
                        "key_points": missing, "image_points": [], "video_points": []}
            first = groups["key_points"][:3] or groups["image_points"][:1] or groups["video_points"][:1]
            return {  # deliberately incomplete: only the first few points, so tests exercise the gap pass
                "enough_content": True,
                "heading": f"Notes on unit {no}",
                "summary": first[0] if first else "",
                "key_points": groups["key_points"][:3],
                "image_points": groups["image_points"][:1],
                "video_points": groups["video_points"][:1],
                "terms": [],
            }
        n = int(re.search(r"COUNT: (\d+)", user).group(1))
        if task == "flashcards":
            pairs = [(no, s) for no, text in units for s in (_sentences(text) or [text])]
            return {"cards": [
                {"front": f"What does the source say about: {s[:60]}?", "back": s, "unit": no}
                for no, s in pairs[:n]]}
        types = re.search(r"TYPES: (.*)", user).group(1).split(", ")
        qs = []
        for i in range(n):
            no, text = units[i % len(units)]
            s = (_sentences(text) or [text])[i % max(1, len(_sentences(text)))]
            t = types[i].split(":")[1]
            if t == "true_false":
                qs.append({"type": t, "question": f"True or false: {s}", "options": ["True", "False"],
                           "correct": [0], "explanation": f"The source states: {s}", "unit": no})
            elif t == "single":
                qs.append({"type": t, "question": f"Which statement matches the source? ({i})",
                           "options": [s, "Something unrelated A", "Something unrelated B", "Something unrelated C"],
                           "correct": [0], "explanation": f"The source states: {s}", "unit": no})
            else:
                qs.append({"type": t, "question": f"Pick every statement from the source ({i})",
                           "options": [s, s[::-1][:30] or "x", "Unrelated B", "Unrelated C"],
                           "correct": [0, 1], "explanation": f"The source states: {s}", "unit": no})
        return {"questions": qs}
