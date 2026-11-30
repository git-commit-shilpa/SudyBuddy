"""Generation flows with a stub LLM: grounding, references, validation, persistence."""

from app.ai.client import LLMError, set_llm_override
from app.ai.fake import FakeLLM

from . import samples
from .conftest import upload

API = "/api/v1"


def run(client, cid, path, body):
    r = client.post(f"{API}/courses/{cid}/{path}/generate", json=body)
    assert r.status_code == 202, r.text
    job = client.get(f"{API}/jobs/{r.json()['id']}").json()
    return job


def test_notes_are_per_unit_with_exact_references_and_persist(client, course, pdf_material):
    job = run(client, course["id"], "notes", {"material_ids": [pdf_material["id"]]})
    assert job["status"] == "done", job
    n = client.get(f"{API}/notes/{job['result_id']}").json()
    assert [(e["unit_kind"], e["unit_no"]) for e in n["entries"]] == [("page", 1), ("page", 2), ("page", 3)]
    assert all(e["material_name"] == "plants.pdf" and e["body_md"] for e in n["entries"])
    assert "chloroplast" in n["entries"][0]["body_md"].lower()
    assert len(client.get(f"{API}/courses/{course['id']}/notes").json()) == 1  # revisit w/o regenerating


def test_notes_ignore_unreliable_enough_content_flag_but_drop_ungrounded_text(client, course, pdf_material):
    class Quirky(FakeLLM):
        def generate_json(self, *, task, user, **kw):
            data = super().generate_json(task=task, user=user, **kw)
            if task == "notes":
                data["enough_content"] = False  # what qwen2.5:3b actually does
                if "Calvin" in user:  # page 3: model answers with invented material only
                    data.update(summary="Mitochondria produce insulin.", key_points=["Napoleon lost at Waterloo."])
            return data

    set_llm_override(Quirky())
    job = run(client, course["id"], "notes", {"material_ids": [pdf_material["id"]]})
    assert job["status"] == "done"
    n = client.get(f"{API}/notes/{job['result_id']}").json()
    assert [e["unit_no"] for e in n["entries"]] == [1, 2]  # page 3 had nothing grounded -> skipped, not invented
    assert any("page 3" in w for w in n["warnings"])
    assert "Napoleon" not in str(n)


def test_notes_strip_model_supplied_bullet_markers(client, course, pdf_material):
    class Bulleted(FakeLLM):
        def generate_json(self, *, task, **kw):
            data = super().generate_json(task=task, **kw)
            if task == "notes":
                data["key_points"] = ["- " + k for k in data["key_points"]]
            return data

    set_llm_override(Bulleted())
    job = run(client, course["id"], "notes", {"material_ids": [pdf_material["id"]]})
    body = client.get(f"{API}/notes/{job['result_id']}").json()["entries"][0]["body_md"]
    assert "- - " not in body
    assert "\n- " in body


def test_notes_for_pptx_reference_slides(client, course):
    m = upload(client, course["id"], "deck.pptx", samples.sample_pptx()).json()
    job = run(client, course["id"], "notes", {"material_ids": [m["id"]], "unit_from": 2, "unit_to": 3})
    n = client.get(f"{API}/notes/{job['result_id']}").json()
    assert [(e["unit_kind"], e["unit_no"]) for e in n["entries"]] == [("slide", 2), ("slide", 3)]


def test_quiz_respects_count_types_difficulty_and_refs(client, course, pdf_material):
    body = {"material_ids": [pdf_material["id"]], "count": 6, "difficulty": "hard",
            "types": ["single", "multiple", "true_false"]}
    job = run(client, course["id"], "quizzes", body)
    assert job["status"] == "done", job
    quiz = client.get(f"{API}/quizzes/{job['result_id']}").json()
    assert quiz["difficulty"] == "hard" and len(quiz["questions"]) == 6
    assert {q["type"] for q in quiz["questions"]} == {"single", "multiple", "true_false"}
    assert "correct" not in quiz["questions"][0]  # answers hidden while taking
    full = client.get(f"{API}/quizzes/{job['result_id']}?answers=true").json()
    for q in full["questions"]:
        assert q["refs"][0]["unit_kind"] == "page" and q["refs"][0]["unit_no"] in (1, 2, 3)
        assert all(0 <= c < len(q["options"]) for c in q["correct"])
        if q["type"] == "true_false":
            assert q["options"] == ["True", "False"] and len(q["correct"]) == 1
        if q["type"] == "multiple":
            assert 2 <= len(q["correct"]) < len(q["options"])


def test_quiz_attempt_is_graded_and_saved(client, course, pdf_material):
    job = run(client, course["id"], "quizzes", {"material_ids": [pdf_material["id"]], "count": 3,
                                                 "types": ["single"]})
    qid = job["result_id"]
    full = client.get(f"{API}/quizzes/{qid}?answers=true").json()
    answers = {str(q["id"]): q["correct"] for q in full["questions"]}
    answers[str(full["questions"][0]["id"])] = [99]  # one wrong
    r = client.post(f"{API}/quizzes/{qid}/attempts", json={"answers": answers}).json()
    assert (r["score"], r["total"]) == (2, 3)
    assert r["results"][0]["correct"] is False and r["questions"][0]["explanation"]
    assert len(client.get(f"{API}/quizzes/{qid}/attempts").json()) == 1
    assert client.get(f"{API}/courses/{course['id']}/quizzes").json()[0]["best_score"] == 2


def test_multiple_select_requires_exact_set(client, course, pdf_material):
    qid = run(client, course["id"], "quizzes", {"material_ids": [pdf_material["id"]], "count": 1,
                                                 "types": ["multiple"]})["result_id"]
    q = client.get(f"{API}/quizzes/{qid}?answers=true").json()["questions"][0]
    partial = client.post(f"{API}/quizzes/{qid}/attempts", json={"answers": {str(q["id"]): q["correct"][:1]}})
    assert partial.json()["score"] == 0


def test_flashcards_generated_reviewed_and_persisted(client, course, pdf_material):
    job = run(client, course["id"], "flashcards", {"material_ids": [pdf_material["id"]], "count": 6})
    assert job["status"] == "done"
    deck = client.get(f"{API}/flashcard-decks/{job['result_id']}").json()
    assert len(deck["cards"]) == 6 and all(c["refs"][0]["unit_no"] in (1, 2, 3) for c in deck["cards"])
    cid = deck["cards"][0]["id"]
    ok = client.post(f"{API}/flashcards/{cid}/review", json={"known": True}).json()
    assert ok["box"] == 1 and ok["due_on"] > deck["cards"][0]["due_on"]
    again = client.post(f"{API}/flashcards/{cid}/review", json={"known": False}).json()
    assert again["box"] == 0
    listing = client.get(f"{API}/courses/{course['id']}/flashcard-decks").json()[0]
    assert listing["card_count"] == 6 and listing["due_count"] == 6


def test_insufficient_source_is_refused_not_invented(client, course):
    # Unreadable (no usable text at all): refused with the stored reason.
    m = upload(client, course["id"], "tiny.pdf", samples.make_pdf(["Cells are small."])).json()
    r = client.post(f"{API}/courses/{course['id']}/quizzes/generate", json={"material_ids": [m["id"]], "count": 5})
    assert r.status_code == 422 and "No readable text" in r.json()["detail"]
    # Readable but far too thin to quiz on: refused rather than padded with invented questions.
    thin = samples.make_pdf(["Cells are the basic unit of life and they are very small indeed."])
    m2 = upload(client, course["id"], "thin.pdf", thin).json()
    assert m2["status"] == "ready"
    r = client.post(f"{API}/courses/{course['id']}/quizzes/generate", json={"material_ids": [m2["id"]], "count": 5})
    assert r.status_code == 422 and "not enough" in r.json()["detail"].lower()


def test_fewer_items_than_requested_produces_warning(client, course, pdf_material):
    class Stingy(FakeLLM):
        def generate_json(self, **kw):
            data = super().generate_json(**kw)
            for k in ("questions", "cards"):
                if k in data:
                    data[k] = data[k][:1]
            return data

    set_llm_override(Stingy())
    job = run(client, course["id"], "quizzes", {"material_ids": [pdf_material["id"]], "count": 9})
    assert job["status"] == "done" and any("Only" in w for w in job["warnings"])
    quiz = client.get(f"{API}/quizzes/{job['result_id']}").json()
    assert 0 < len(quiz["questions"]) < 9 and quiz["warnings"]


def test_hallucinated_and_malformed_items_are_discarded(client, course, pdf_material):
    class Liar(FakeLLM):
        def generate_json(self, *, task, **kw):
            if task != "quiz":
                return super().generate_json(task=task, **kw)
            return {"questions": [
                {"type": "single", "question": "Who painted the Mona Lisa?", "options": ["Da Vinci", "Monet", "Goya", "Dali"],
                 "correct": [0], "explanation": "Art history.", "unit": 1},          # ungrounded
                {"type": "single", "question": "Where does the Calvin cycle occur in the chloroplast stroma?",
                 "options": ["stroma", "nucleus", "cell wall", "vacuole"], "correct": [0, 1],
                 "explanation": "x", "unit": 3},                                      # 2 correct for single
                {"type": "single", "question": "Where does the Calvin cycle occur in the chloroplast stroma?",
                 "options": ["stroma", "nucleus", "cell wall", "vacuole"], "correct": [0],
                 "explanation": "The Calvin cycle takes place in the stroma.", "unit": 9},   # unit not in source
                {"type": "single", "question": "Where does the Calvin cycle occur in the chloroplast stroma?",
                 "options": ["stroma", "nucleus", "cell wall", "vacuole"], "correct": [0],
                 "explanation": "The Calvin cycle takes place in the stroma.", "unit": 3},   # valid
            ]}

    set_llm_override(Liar())
    job = run(client, course["id"], "quizzes", {"material_ids": [pdf_material["id"]], "count": 3, "types": ["single"]})
    quiz = client.get(f"{API}/quizzes/{job['result_id']}?answers=true").json()
    assert len(quiz["questions"]) == 1
    q = quiz["questions"][0]
    assert q["options"][q["correct"][0]] == "stroma" and q["refs"][0]["unit_no"] == 3


def test_llm_failure_marks_job_failed_with_message(client, course, pdf_material):
    class Down(FakeLLM):
        def generate_json(self, **kw):
            raise LLMError("Cannot reach Ollama. Start it and try again.")

    set_llm_override(Down())
    job = run(client, course["id"], "notes", {"material_ids": [pdf_material["id"]]})
    assert job["status"] == "failed" and "Ollama" in job["error"]


def test_material_from_other_course_is_rejected(client, course, pdf_material):
    other = client.post(f"{API}/courses", json={"name": "Chem"}).json()
    r = client.post(f"{API}/courses/{other['id']}/notes/generate", json={"material_ids": [pdf_material["id"]]})
    assert r.status_code == 422


def test_deleting_course_removes_everything(client, course, pdf_material):
    run(client, course["id"], "flashcards", {"material_ids": [pdf_material["id"]], "count": 3})
    assert client.delete(f"{API}/courses/{course['id']}").status_code == 204
    assert client.get(f"{API}/courses/{course['id']}").status_code == 404
