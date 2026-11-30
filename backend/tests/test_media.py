"""Images and videos: extraction, background reading, attachment to the right page/slide, and notes coverage."""

from app.ai.client import LLMError, set_llm_override
from app.ai.fake import FAKE_IMAGE_TEXT, FakeLLM
from app.ai.speech import SpeechError, set_transcriber_override

from . import media_samples as ms
from . import samples
from .conftest import upload

API = "/api/v1"


def units(client, mid):
    return {u["unit_no"]: u for u in client.get(f"{API}/materials/{mid}/units").json()["units"]}


def labels(unit):
    return [m["label"] for m in unit["media_text"]]


def run(client, cid, path, body):
    r = client.post(f"{API}/courses/{cid}/{path}/generate", json=body)
    assert r.status_code == 202, r.text
    return client.get(f"{API}/jobs/{r.json()['id']}").json()


# ------------------------------------------------------------------ images
def test_pptx_picture_is_read_and_attached_to_its_slide(client, course):
    m = upload(client, course["id"], "deck.pptx", ms.pptx_with_media(picture_slide=1, video_slide=None)).json()
    assert m["media_total"] == 1
    done = client.get(f"{API}/courses/{course['id']}/materials").json()[0]
    assert done["status"] == "ready" and done["media_done"] == 1
    u = units(client, m["id"])
    assert labels(u[1]) == ["Image 1"] and u[1]["media_text"][0]["text"] == FAKE_IMAGE_TEXT
    assert u[2]["media_text"] == [] and u[3]["media_text"] == []
    assert any("read 1 image" in w.lower() for w in done["warnings"])


def test_scanned_pdf_is_now_readable_page_by_page(client, course):
    m = upload(client, course["id"], "scan.pdf", ms.image_only_pdf(["page one", "page two"])).json()
    assert m["status"] == "processing" and m["media_total"] == 2 and m["usable_units"] == 0
    done = client.get(f"{API}/courses/{course['id']}/materials").json()[0]
    assert done["status"] == "ready" and done["usable_units"] == 2 and done["error"] is None
    u = units(client, m["id"])
    assert labels(u[1]) == ["Image 1"] and labels(u[2]) == ["Image 1"]


def test_docx_inline_image_lands_in_the_right_section(client, course):
    m = upload(client, course["id"], "notes.docx", ms.docx_with_image()).json()
    u = units(client, m["id"])
    assert labels(u[1]) == ["Image 1"] and labels(u[2]) == []


def test_repeated_logo_tiny_icons_and_decorative_images_are_skipped(client, course):
    m = upload(client, course["id"], "d.pptx", ms.pptx_with_media(video_slide=None, repeated_logo=True,
                                                                   tiny_icon=True)).json()
    u = units(client, m["id"])
    # the logo is read once (first slide); its repeats on slides 2-3 are duplicates; the 16px icon is too small
    assert sum(len(x["media_text"]) for x in u.values()) == 2  # slide-1 picture + one logo
    done = client.get(f"{API}/courses/{course['id']}/materials").json()[0]
    assert any("skipped" in w.lower() for w in done["warnings"])

    class Decor(FakeLLM):
        def describe_image(self, **kw):
            return "NONE"

    set_llm_override(Decor())
    m2 = upload(client, course["id"], "d2.pptx", ms.pptx_with_media(video_slide=None)).json()
    assert all(x["media_text"] == [] for x in units(client, m2["id"]).values())


def test_missing_vision_model_keeps_text_and_explains(client, course):
    class NoVision(FakeLLM):
        def describe_image(self, **kw):
            raise LLMError("Vision model 'qwen2.5vl:3b' is not installed. Run `ollama pull qwen2.5vl:3b`.")

    set_llm_override(NoVision())
    m = upload(client, course["id"], "deck.pptx", ms.pptx_with_media(video_slide=None)).json()
    done = client.get(f"{API}/courses/{course['id']}/materials").json()[0]
    assert done["status"] == "ready" and done["usable_units"] == 3  # slide text still works
    assert any("not installed" in w for w in done["warnings"])
    assert all(x["media_text"] == [] for x in units(client, m["id"]).values())


def test_reprocess_reads_images_again_after_fixing_the_vision_model(client, course):
    class NoVision(FakeLLM):
        def describe_image(self, **kw):
            raise LLMError("Cannot reach Ollama. Start it and try again.")

    set_llm_override(NoVision())
    m = upload(client, course["id"], "deck.pptx", ms.pptx_with_media(video_slide=None)).json()
    assert units(client, m["id"])[1]["media_text"] == []
    set_llm_override(None)  # Ollama is back
    assert client.post(f"{API}/materials/{m['id']}/reprocess").status_code == 202
    assert labels(units(client, m["id"])[1]) == ["Image 1"]
    done = client.get(f"{API}/courses/{course['id']}/materials").json()[0]
    assert not any("Cannot reach" in w for w in done["warnings"])  # old media warnings are replaced, not piled up


# ------------------------------------------------------------------ video / audio
def test_embedded_video_is_transcribed_and_its_frames_read_on_the_right_slide(client, course):
    m = upload(client, course["id"], "deck.pptx", ms.pptx_with_media(picture_slide=1, video_slide=2)).json()
    u = units(client, m["id"])
    assert labels(u[1]) == ["Image 1"]
    got = labels(u[2])
    assert "Video 1 — on-screen at 00:00" in " ".join(got) or any(g.startswith("Video 1 — on-screen") for g in got)
    assert "Video 1 — speech" in got
    speech = next(x for x in u[2]["media_text"] if x["kind"] == "speech")["text"]
    assert "[00:00]" in speech and "ATP is produced in the thylakoid membrane" in speech
    # identical consecutive frames are not repeated, and the video's poster image is read as an image too
    assert sum(1 for x in u[2]["media_text"] if x["kind"] == "video_frame") == 1
    done = client.get(f"{API}/courses/{course['id']}/materials").json()[0]
    assert any("1 video" in w for w in done["warnings"])


def test_video_without_audio_still_reads_screen_text_and_says_so(client, course):
    m = upload(client, course["id"], "deck.pptx", ms.pptx_with_media(video_slide=2, with_audio=False)).json()
    got = labels(units(client, m["id"])[2])
    assert any("on-screen" in g for g in got) and not any("speech" in g for g in got)
    done = client.get(f"{API}/courses/{course['id']}/materials").json()[0]
    assert any("no audio track" in w for w in done["warnings"])


def test_speech_model_failure_is_reported_but_screen_text_is_kept(client, course):
    class Broken:
        def transcribe(self, path):
            raise SpeechError("The speech model 'base' could not be loaded. The first use downloads it once.")

    set_transcriber_override(Broken())
    try:
        m = upload(client, course["id"], "deck.pptx", ms.pptx_with_media(video_slide=2)).json()
    finally:
        set_transcriber_override(None)
    got = labels(units(client, m["id"])[2])
    assert any("on-screen" in g for g in got) and "Video 1 — speech" not in got
    done = client.get(f"{API}/courses/{course['id']}/materials").json()[0]
    assert done["status"] == "ready" and any("speech model" in w for w in done["warnings"])


def test_oversized_video_is_skipped_with_a_warning(client, course, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "max_video_minutes", 0)
    m = upload(client, course["id"], "deck.pptx", ms.pptx_with_media(picture_slide=1, video_slide=2)).json()
    assert not any(x["kind"] in ("speech", "video_frame") for x in units(client, m["id"])[2]["media_text"])
    done = client.get(f"{API}/courses/{course['id']}/materials").json()[0]
    assert any("longer than" in w for w in done["warnings"])


# ------------------------------------------------------------------ generation uses everything
def test_notes_include_image_and_video_content_under_their_own_headings(client, course):
    m = upload(client, course["id"], "deck.pptx", ms.pptx_with_media(picture_slide=1, video_slide=2)).json()
    job = run(client, course["id"], "notes", {"material_ids": [m["id"]]})
    assert job["status"] == "done", job
    n = client.get(f"{API}/notes/{job['result_id']}").json()
    by = {e["unit_no"]: e["body_md"] for e in n["entries"]}
    assert "**From images and diagrams**" in by[1] and "chlorophyll absorbs sunlight" in by[1]
    assert "**From video and audio" in by[2] and "ATP is produced in the thylakoid membrane" in by[2]
    assert all(e["unit_kind"] == "slide" for e in n["entries"])


def test_notes_cover_every_sentence_even_when_the_first_answer_is_incomplete(client, course):
    sentences = [f"Fact number {i} about chloroplast stroma enzymes and glucose production." for i in range(1, 9)]
    pdf = samples.make_pdf([" ".join(sentences)])
    m = upload(client, course["id"], "long.pdf", pdf).json()
    job = run(client, course["id"], "notes", {"material_ids": [m["id"]]})
    body = client.get(f"{API}/notes/{job['result_id']}").json()["entries"][0]["body_md"]
    for i in range(1, 9):  # the fake model only answers 3 points first; the gap pass must recover the rest
        assert f"Fact number {i} " in body, f"fact {i} missing from notes"
    assert not client.get(f"{API}/notes/{job['result_id']}").json()["warnings"]


def test_notes_report_remaining_gaps_instead_of_claiming_completeness(client, course):
    class Lazy(FakeLLM):
        def generate_json(self, *, task, user, **kw):
            data = super().generate_json(task=task, user=user, **kw)
            if task == "notes" and "MISSING SENTENCES" in user:  # refuses to fill gaps
                data["key_points"] = []
            return data

    set_llm_override(Lazy())
    sentences = [f"Detail {i} concerning thylakoid membranes and photosystem proteins in plants." for i in range(1, 9)]
    m = upload(client, course["id"], "long.pdf", samples.make_pdf([" ".join(sentences)])).json()
    job = run(client, course["id"], "notes", {"material_ids": [m["id"]]})
    warns = client.get(f"{API}/notes/{job['result_id']}").json()["warnings"]
    assert any("left some details out" in w and "long.pdf page 1" in w for w in warns)


def test_long_page_is_written_in_chunks_so_nothing_is_cut(client, course):
    from app.services.generation import _chunks

    text = "\n\n".join(f"Paragraph {i}. " + "word " * 200 for i in range(10))
    chunks = _chunks(text, 3000)
    assert len(chunks) >= 3 and all(len(c) <= 3200 for c in chunks)
    assert "".join(c.replace("\n", "").replace(" ", "") for c in chunks) == text.replace("\n", "").replace(" ", "")


def test_quiz_and_flashcards_can_cite_content_that_came_from_an_image(client, course):
    m = upload(client, course["id"], "scan.pdf", ms.image_only_pdf(["x", "y", "z"])).json()
    cards = run(client, course["id"], "flashcards", {"material_ids": [m["id"]], "count": 3})
    assert cards["status"] == "done", cards
    deck = client.get(f"{API}/flashcard-decks/{cards['result_id']}").json()
    assert deck["cards"] and all(c["refs"][0]["unit_kind"] == "page" for c in deck["cards"])
    assert "chlorophyll" in " ".join(c["back"] for c in deck["cards"]).lower()


# ------------------------------------------------------------------ settings
def test_vision_model_can_be_chosen_and_is_reported(client):
    st = client.get(f"{API}/ai/status").json()
    assert st["vision_model"] == "qwen2.5vl:3b" and st["vision_installed"] is False  # fake provider lists only fake:1b
    assert client.put(f"{API}/settings/vision-model", json={"model": "fake:1b"}).json()["vision_model"] == "fake:1b"
    st = client.get(f"{API}/ai/status").json()
    assert st["vision_model"] == "fake:1b" and st["vision_installed"] is True
    assert client.put(f"{API}/settings/vision-model", json={"model": "nope"}).status_code == 422
    assert client.get(f"{API}/ai/status").json()["model"] == "qwen2.5:3b"  # the text model is untouched
