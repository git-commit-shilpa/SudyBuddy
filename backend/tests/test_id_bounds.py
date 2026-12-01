"""Client-supplied database ids outside SQLite's 64-bit range must be a clean 422, never a server error.

Found by fuzzing: GET /flashcard-decks/999999999999999999999999999999 raised OverflowError ("Python int too large to convert to
SQLite INTEGER") inside the app. Ids inside the range keep their old behaviour (a missing row is still a 404).
"""
import re

import pytest

from app.ids import MAX_ID, MIN_ID
from app.main import app

API = "/api/v1"
SPEC = app.openapi()
ID_ROUTES = sorted(
    (method.upper(), path)
    for path, ops in SPEC["paths"].items()
    for method in ops
    if re.search(r"\{(cid|did|fid|mid|nid|qid|pid|sid|jid)\}", path)
)
BODYLESS = [(m, p) for m, p in ID_ROUTES if m in ("GET", "DELETE") or p.endswith(("/reset", "/cancel", "/reprocess"))]


def url(path: str, value) -> str:
    return re.sub(r"\{[^}]+\}", str(value), path)


def test_every_id_route_is_covered():
    assert len(ID_ROUTES) >= 30  # fails loudly if the route discovery above ever stops finding the id routes


@pytest.mark.parametrize("value", [MAX_ID + 1, MIN_ID - 1, 10**30, -(10**30)])
@pytest.mark.parametrize(("method", "path"), ID_ROUTES)
def test_out_of_range_path_id_is_422_not_500(client, method, path, value):
    r = client.request(method, url(path, value), json={} if method in ("POST", "PUT", "PATCH") else None)
    assert r.status_code == 422, f"{method} {path} with {value}: {r.status_code} {r.text[:200]}"
    assert "Traceback" not in r.text


@pytest.mark.parametrize(("method", "path"), BODYLESS)
@pytest.mark.parametrize("value", [MAX_ID, MIN_ID, 0, -1, 123456789])
def test_in_range_id_behaves_as_before(client, method, path, value):
    """Unchanged by the bound (verified against the previous code over 210 requests): a list of a missing parent is 200 [],
    a missing single resource is 404, a successful delete is 204. Never a validation error and never a server error."""
    r = client.request(method, url(path, value))
    assert r.status_code in (200, 204, 404), f"{method} {path} with {value}: {r.status_code} {r.text[:200]}"
    single = re.fullmatch(r"/[a-z-]+/\{[a-z]+\}(/units)?", path.removeprefix(API))
    if single and method == "GET":
        assert r.status_code == 404


def test_the_original_finding_is_a_422(client):
    r = client.get(f"{API}/flashcard-decks/999999999999999999999999999999")
    assert r.status_code == 422


@pytest.mark.parametrize("kind", ["notes", "quizzes", "flashcards"])
def test_out_of_range_material_ids_in_a_body_are_422(client, course, kind):
    for bad in (MAX_ID + 1, MIN_ID - 1, 10**30):
        r = client.post(f"{API}/courses/{course['id']}/{kind}/generate", json={"material_ids": [bad]})
        assert r.status_code == 422, r.text[:200]


def test_out_of_range_unit_range_is_422(client, course):
    r = client.post(f"{API}/courses/{course['id']}/notes/generate", json={"material_ids": [1], "unit_from": MAX_ID + 1})
    assert r.status_code == 422
    r = client.post(f"{API}/courses/{course['id']}/notes/generate", json={"material_ids": [1], "unit_to": 10**30})
    assert r.status_code == 422


def test_out_of_range_material_ids_in_a_plan_are_422(client, course):
    r = client.post(f"{API}/courses/{course['id']}/schedules", json={"material_ids": [10**30], "hours_per_day": 2, "exam_date": "2999-01-01"})
    assert r.status_code == 422
