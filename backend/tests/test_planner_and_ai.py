from datetime import date, timedelta

import httpx
import pytest
import respx

from app.ai.client import LLMError, OllamaClient
from app.ai.grounding import Src, allocate, batch_sources, is_grounded
from app.scheduler.planner import PlanError, Topic, build_plan

from . import samples
from .conftest import upload

API = "/api/v1"
T = [Topic("A: pages 1–3", 3000, []), Topic("B: pages 1–4", 6000, [])]


def test_plan_covers_all_topics_before_exam_and_respects_daily_cap():
    start = date(2030, 1, 1)
    sessions, warns = build_plan(T, start, start + timedelta(days=10), 2.0)
    assert not warns
    assert max(s.day for s in sessions) < start + timedelta(days=10)
    per_day: dict = {}
    for s in sessions:
        per_day[s.day] = per_day.get(s.day, 0) + s.minutes
    assert max(per_day.values()) <= 120
    for t in T:
        assert {"study", "review", "practice"} <= {s.activity for s in sessions if s.topic == t.name}
    first_review = min(s.day for s in sessions if s.activity == "review")
    last_study = max(s.day for s in sessions if s.activity == "study")
    assert first_review >= last_study  # revision comes after first pass


def test_plan_spreads_work_across_days_instead_of_cramming():
    start = date(2030, 1, 1)
    sessions, _ = build_plan(T, start, start + timedelta(days=20), 4.0)
    assert len({s.day for s in sessions}) >= 10


def test_plan_warns_and_scales_when_time_is_too_short():
    start = date(2030, 1, 1)
    sessions, warns = build_plan(T, start, start + timedelta(days=2), 0.5)
    assert warns and "Time is tight" in warns[0]
    assert sum(s.minutes for s in sessions) <= 2 * 30 + 3


def test_plan_honours_days_off_and_validates_input():
    start = date(2030, 1, 1)
    off = {start, start + timedelta(days=1)}
    sessions, _ = build_plan(T, start, start + timedelta(days=6), 3, off)
    assert not {s.day for s in sessions} & off
    with pytest.raises(PlanError):
        build_plan(T, start, start, 2)
    with pytest.raises(PlanError):
        build_plan(T, start, start + timedelta(days=2), 2, {start, start + timedelta(days=1)})
    with pytest.raises(PlanError):
        build_plan([], start, start + timedelta(days=3), 2)


def test_schedule_endpoint_persists_and_sessions_can_be_checked_off(client, course, pdf_material):
    exam = (date.today() + timedelta(days=7)).isoformat()
    r = client.post(f"{API}/courses/{course['id']}/schedules",
                    json={"material_ids": [pdf_material["id"]], "hours_per_day": 1.5, "exam_date": exam})
    assert r.status_code == 201, r.text
    plan = r.json()
    assert plan["sessions"] and plan["sessions"][0]["refs"][0]["unit_kind"] == "page"
    assert all(s["day"] < exam for s in plan["sessions"])
    sid = plan["sessions"][0]["id"]
    assert client.patch(f"{API}/plan-sessions/{sid}", json={"done": True}).json()["done"] is True
    got = client.get(f"{API}/schedules/{plan['id']}").json()
    assert got["sessions"][0]["done"] is True
    assert client.get(f"{API}/courses/{course['id']}/schedules").json()[0]["done_count"] == 1


def test_schedule_needs_a_future_exam_date(client, course, pdf_material):
    body = {"material_ids": [pdf_material["id"]], "hours_per_day": 1}
    assert client.post(f"{API}/courses/{course['id']}/schedules", json=body).status_code == 422
    body["exam_date"] = date.today().isoformat()
    assert client.post(f"{API}/courses/{course['id']}/schedules", json=body).status_code == 422
    client.patch(f"{API}/courses/{course['id']}", json={"exam_date": (date.today() + timedelta(days=3)).isoformat()})
    del body["exam_date"]
    assert client.post(f"{API}/courses/{course['id']}/schedules", json=body).status_code == 201


def test_grounding_helpers():
    src = samples.PAGES[2][1]
    assert is_grounded("Where does the Calvin cycle take place?", src)
    assert not is_grounded("Who painted the Mona Lisa?", src)
    assert allocate(10, [1, 1, 1]) == [4, 3, 3] or sum(allocate(10, [1, 1, 1])) == 10
    srcs = [Src(1, "a", "page", i, None, "x" * 2000) for i in range(1, 6)] + [Src(2, "b", "slide", 1, None, "y")]
    batches = batch_sources(srcs)
    assert all(len({s.material_id for s in b}) == 1 for b in batches)
    assert [s.unit_no for b in batches for s in b if s.material_id == 1] == [1, 2, 3, 4, 5]


@respx.mock
def test_ollama_client_sends_schema_and_parses_json():
    route = respx.post("http://127.0.0.1:11434/api/chat").mock(
        return_value=httpx.Response(200, json={"message": {"content": '```json\n{"ok": true}\n```'}}))
    out = OllamaClient().generate_json(task="x", system="s", user="u", schema={"type": "object"}, model="qwen2.5:3b")
    assert out == {"ok": True}
    sent = route.calls[0].request.read().decode()
    assert '"format"' in sent and "qwen2.5:3b" in sent and '"stream":false' in sent.replace(" ", "")


@respx.mock
def test_ollama_client_friendly_errors():
    respx.post("http://127.0.0.1:11434/api/chat").mock(return_value=httpx.Response(404))
    with pytest.raises(LLMError, match="ollama pull"):
        OllamaClient().generate_json(task="x", system="s", user="u", schema={}, model="nope")
    respx.post("http://127.0.0.1:11434/api/chat").mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(LLMError, match="Cannot reach Ollama"):
        OllamaClient().generate_json(task="x", system="s", user="u", schema={}, model="m")


@respx.mock
def test_ollama_client_retries_once_on_bad_json():
    respx.post("http://127.0.0.1:11434/api/chat").mock(side_effect=[
        httpx.Response(200, json={"message": {"content": "not json"}}),
        httpx.Response(200, json={"message": {"content": '{"a": 1}'}})])
    assert OllamaClient().generate_json(task="x", system="s", user="u", schema={}, model="m") == {"a": 1}


@respx.mock
def test_ai_status_and_model_selection(client):
    respx.get("http://127.0.0.1:11434/api/tags").mock(return_value=httpx.Response(200, json={"models": [
        {"name": "qwen2.5:3b", "size": 1, "details": {"parameter_size": "3B"}},
        {"name": "llama3.2:3b", "size": 1, "details": {}}]}))
    from app.ai.client import set_llm_override

    set_llm_override(OllamaClient())
    try:
        st = client.get(f"{API}/ai/status").json()
        assert st["available"] and st["model"] == "qwen2.5:3b" and st["model_installed"]
        assert client.put(f"{API}/settings/model", json={"model": "llama3.2:3b"}).status_code == 200
        assert client.get(f"{API}/ai/status").json()["model"] == "llama3.2:3b"
        assert client.put(f"{API}/settings/model", json={"model": "not-installed"}).status_code == 422
        assert client.put(f"{API}/settings/model", json={"model": "bad name; rm -rf"}).status_code == 422
    finally:
        set_llm_override(None)


def test_ai_status_when_ollama_down(client):
    with respx.mock:
        respx.get("http://127.0.0.1:11434/api/tags").mock(side_effect=httpx.ConnectError("x"))
        from app.ai.client import set_llm_override

        set_llm_override(OllamaClient())
        try:
            st = client.get(f"{API}/ai/status").json()
        finally:
            set_llm_override(None)
    assert st["available"] is False and "Ollama" in st["message"]


def test_security_headers_and_error_shape(client):
    r = client.get(f"{API}/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    r = client.post(f"{API}/courses", json={"name": ""})
    assert r.status_code == 422 and "detail" in r.json()
    assert client.get(f"{API}/courses/9999").status_code == 404


def test_cors_is_limited_to_the_dev_origin(client):
    ok = client.get(f"{API}/health", headers={"Origin": "http://localhost:5173"})
    bad = client.get(f"{API}/health", headers={"Origin": "http://evil.example"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in bad.headers


def test_course_crud(client):
    c = client.post(f"{API}/courses", json={"name": "Maths", "color": "rose", "exam_date": "2030-05-01"}).json()
    assert c["counts"]["materials"] == 0
    p = client.patch(f"{API}/courses/{c['id']}", json={"name": "Maths II", "clear_exam_date": True}).json()
    assert p["name"] == "Maths II" and p["exam_date"] is None
    assert client.post(f"{API}/courses", json={"name": "x", "color": "<script>"}).status_code == 422


def test_pptx_upload_then_schedule_uses_slide_refs(client, course):
    m = upload(client, course["id"], "d.pptx", samples.sample_pptx()).json()
    exam = (date.today() + timedelta(days=5)).isoformat()
    plan = client.post(f"{API}/courses/{course['id']}/schedules",
                       json={"material_ids": [m["id"]], "hours_per_day": 1, "exam_date": exam}).json()
    assert "slides 1–3" in plan["sessions"][0]["topic"]


def test_spa_fallback_serves_index_and_never_escapes_dist(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<div id='root'></div>")
    (dist / "theme-init.js").write_text("// theme")
    (tmp_path / "secret.txt").write_text("TOP-SECRET")
    monkeypatch.setattr(main, "DIST", dist)
    with TestClient(main.create_app()) as c:
        assert "root" in c.get("/courses/1").text                    # client-side route -> index.html
        assert c.get("/theme-init.js").text == "// theme"            # real file served
        for evil in ("/../secret.txt", "/..%2fsecret.txt", "/%2e%2e/secret.txt"):
            assert "TOP-SECRET" not in c.get(evil).text
        assert c.get("/api/v1/health").json() == {"status": "ok"}      # API still wins over the fallback
