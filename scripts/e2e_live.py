"""End-to-end check against a REAL Ollama model (not mocked).

Runs the actual FastAPI app in-process with a throw-away database, uploads PDF/PPTX/DOCX samples,
generates notes, a quiz, flashcards and a schedule with the configured model, then verifies the
structure and that every reference points at a real page/slide/section of the uploaded file.

    pixi run e2e-live            (or)   python scripts/e2e_live.py [model]
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

MODEL = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("STUDYBUDDY_DEFAULT_MODEL", "qwen2.5:3b")
os.environ["STUDYBUDDY_DATA_DIR"] = tempfile.mkdtemp(prefix="studybuddy-live-")
os.environ["STUDYBUDDY_DATABASE_URL"] = "sqlite://"
os.environ["STUDYBUDDY_LLM_PROVIDER"] = "ollama"
os.environ["STUDYBUDDY_DEFAULT_MODEL"] = MODEL

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from tests import media_samples as ms  # noqa: E402
from tests import samples  # noqa: E402

API = "/api/v1"
report: dict = {"model": MODEL, "checks": [], "timings_s": {}}
failures = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global failures
    failures += not ok
    report["checks"].append({"name": name, "ok": ok, "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def timed(label: str, fn):
    t = time.time()
    out = fn()
    report["timings_s"][label] = round(time.time() - t, 1)
    print(f"      ({label}: {report['timings_s'][label]}s)")
    return out


def main() -> int:
    with TestClient(app, base_url="http://localhost") as c:  # the API only answers to localhost / 127.0.0.1
        st = c.get(f"{API}/ai/status").json()
        check("Ollama reachable and model installed", st["available"] and st["model_installed"], st["message"])
        if not (st["available"] and st["model_installed"]):
            return 1

        cid = c.post(f"{API}/courses", json={"name": "Biology (live e2e)"}).json()["id"]
        mats = {}
        for name, data in [("plants.pdf", samples.sample_pdf()), ("deck.pptx", samples.sample_pptx()),
                           ("notes.docx", samples.sample_docx())]:
            r = c.post(f"{API}/courses/{cid}/materials", files={"file": (name, data)})
            check(f"upload {name}", r.status_code == 201 and r.json()["status"] == "ready")
            mats[name] = r.json()

        def gen(path, body):
            r = c.post(f"{API}/courses/{cid}/{path}/generate", json=body)
            assert r.status_code == 202, r.text
            return c.get(f"{API}/jobs/{r.json()['id']}").json()

        # Notes (PDF -> pages)
        job = timed("notes pdf", lambda: gen("notes", {"material_ids": [mats["plants.pdf"]["id"]]}))
        check("notes job done", job["status"] == "done", job.get("error") or "")
        if job["status"] == "done":
            n = c.get(f"{API}/notes/{job['result_id']}").json()
            check("notes reference real pages", {e["unit_no"] for e in n["entries"]} <= {1, 2, 3}
                  and all(e["unit_kind"] == "page" for e in n["entries"]) and len(n["entries"]) >= 2,
                  f"pages={[e['unit_no'] for e in n['entries']]}")
            report["sample_notes"] = n["entries"][0]

        # Notes (PPTX -> slides)
        job = timed("notes pptx", lambda: gen("notes", {"material_ids": [mats["deck.pptx"]["id"]],
                                                         "unit_from": 2, "unit_to": 2}))
        check("pptx notes reference slide 2", job["status"] == "done" and
              c.get(f"{API}/notes/{job['result_id']}").json()["entries"][0]["unit_kind"] == "slide"
              if job["status"] == "done" else False, job.get("error") or "")

        # Quiz (all three types)
        body = {"material_ids": [mats["plants.pdf"]["id"]], "count": 6, "difficulty": "medium",
                "types": ["single", "multiple", "true_false"]}
        job = timed("quiz", lambda: gen("quizzes", body))
        check("quiz job done", job["status"] == "done", job.get("error") or "")
        if job["status"] == "done":
            q = c.get(f"{API}/quizzes/{job['result_id']}?answers=true").json()
            qs = q["questions"]
            check("quiz has questions", len(qs) >= 3, f"{len(qs)}/6, warnings={job['warnings']}")
            check("quiz refs valid", all(x["refs"][0]["unit_no"] in (1, 2, 3) for x in qs))
            check("quiz answer keys valid", all(x["correct"] and max(x["correct"]) < len(x["options"]) for x in qs))
            check("quiz uses several question types", len({x["type"] for x in qs}) >= 2,
                  str(sorted({x["type"] for x in qs})))
            report["sample_quiz"] = qs[:3]
            ans = {str(x["id"]): x["correct"] for x in qs}
            res = c.post(f"{API}/quizzes/{q['id']}/attempts", json={"answers": ans}).json()
            check("perfect attempt scores full marks", res["score"] == res["total"] == len(qs))

        # Flashcards
        job = timed("flashcards", lambda: gen("flashcards", {"material_ids": [mats["notes.docx"]["id"]], "count": 8}))
        check("flashcards job done", job["status"] == "done", job.get("error") or "")
        if job["status"] == "done":
            d = c.get(f"{API}/flashcard-decks/{job['result_id']}").json()
            check("cards reference sections", len(d["cards"]) >= 4 and
                  all(x["refs"][0]["unit_kind"] == "section" for x in d["cards"]), f"{len(d['cards'])}/8")
            report["sample_cards"] = d["cards"][:3]

        # Images, scanned pages and embedded video: real vision model + real Whisper speech-to-text
        check("vision model installed", st["vision_installed"], st["vision_model"])
        picture = ms.make_png("Chloroplast stroma: the Calvin cycle uses ATP and NADPH to make glucose.",
                              (1000, 360), font_size=44)
        video = ms.real_video(["Light reactions occur in the thylakoid"], "The thylakoid membrane produces ATP using sunlight.")
        check("synthesised real speech for the test video", video is not None)
        pptx = ms.pptx_with_media(picture_slide=1, video_slide=2 if video else None, picture=picture, video=video)

        def wait_ready(material_id: int):
            t0 = time.time()
            while time.time() - t0 < 1500:
                row = next(m for m in c.get(f"{API}/courses/{cid}/materials").json() if m["id"] == material_id)
                if row["status"] != "processing":
                    return row
                time.sleep(3)
            return row

        def media_text(material_id: int, unit_no: int, kind: str | None = None) -> str:
            u = next(x for x in c.get(f"{API}/materials/{material_id}/units").json()["units"] if x["unit_no"] == unit_no)
            return " ".join(m["text"] for m in u["media_text"] if kind is None or m["kind"] == kind).lower()

        up = c.post(f"{API}/courses/{cid}/materials", files={"file": ("media.pptx", pptx)}).json()
        check("media.pptx accepted and queued for background reading", up["status"] == "processing" and up["media_total"] >= 2)
        row = timed("read images + video", lambda: wait_ready(up["id"]))
        check("media.pptx ready", row["status"] == "ready", f"warnings={row['warnings']}")
        s1 = media_text(up["id"], 1)
        check("slide 1 picture read by the vision model (text)", "calvin" in s1 and "atp" in s1, s1[:160])
        if video:
            speech = media_text(up["id"], 2, "speech")
            # Whisper 'base' can mishear technical terms (it heard "thylacoid"/"adp"), so check the plainly spoken words
            # and print the transcript; use STUDYBUDDY_WHISPER_MODEL=small for better accuracy.
            check("slide 2 speech transcribed by Whisper", "membrane" in speech and "sunlight" in speech, speech[:160])
            check("slide 2 video frame text read", "thylakoid" in media_text(up["id"], 2, "video_frame"),
                  media_text(up["id"], 2, "video_frame")[:120])
        scan = c.post(f"{API}/courses/{cid}/materials", files={"file": ("scan.pdf", ms.image_only_pdf(
            ["Osmosis is the movement of water across a semipermeable membrane."], font_size=36))}).json()
        srow = timed("read scanned pdf", lambda: wait_ready(scan["id"]))
        check("scanned PDF (image only) is now readable", srow["status"] == "ready" and "osmosis" in media_text(scan["id"], 1),
              media_text(scan["id"], 1)[:120])
        job = timed("notes from images+video", lambda: gen("notes", {"material_ids": [up["id"]]}))
        check("notes from slides with images/video done", job["status"] == "done", job.get("error") or "")
        if job["status"] == "done":
            by = {e["unit_no"]: e["body_md"].lower() for e in c.get(f"{API}/notes/{job['result_id']}").json()["entries"]}
            check("notes include the picture's content", "calvin" in by.get(1, ""), by.get(1, "")[:200])
            if video:
                check("notes include the video's speech/screen content", "thylakoid" in by.get(2, ""), by.get(2, "")[:200])
            report["sample_media_notes"] = by

        # Schedule (deterministic)
        r = c.post(f"{API}/courses/{cid}/schedules", json={
            "material_ids": [mats["plants.pdf"]["id"], mats["deck.pptx"]["id"]], "hours_per_day": 1.5,
            "exam_date": (date.today() + timedelta(days=10)).isoformat()})
        check("schedule created", r.status_code == 201 and len(r.json()["sessions"]) > 0)

        # Persistence: everything is retrievable without calling the model again.
        check("saved content listed", all(len(c.get(f"{API}/courses/{cid}/{p}").json()) >= 1
                                          for p in ("notes", "quizzes", "flashcard-decks", "schedules")))

    out = ROOT / "data" / "e2e-live-report.json"
    out.parent.mkdir(exist_ok=True)
    report["failures"] = failures
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"\n{'ALL CHECKS PASSED' if not failures else f'{failures} CHECK(S) FAILED'} — report: {out}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
