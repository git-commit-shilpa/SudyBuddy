"""A web page the user visits must not be able to drive or read the local API (CSRF / DNS rebinding)."""

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app

from . import samples

API = "/api/v1"
EVIL = {"Origin": "http://evil.example"}


def test_default_allowed_hosts_are_loopback_only():
    assert Settings.model_fields["allowed_hosts"].default ==["localhost", "127.0.0.1"]


def test_cross_site_upload_is_refused_and_stores_nothing(client, course):
    r = client.post(f"{API}/courses/{course['id']}/materials",
                    files={"file": ("a.pdf", samples.sample_pdf())}, headers=EVIL)
    assert r.status_code == 403
    assert client.get(f"{API}/courses/{course['id']}/materials").json() == []


def test_cross_site_json_writes_are_refused(client, course):
    assert client.post(f"{API}/courses", json={"name": "x"}, headers=EVIL).status_code == 403
    assert client.delete(f"{API}/courses/{course['id']}", headers=EVIL).status_code == 403
    assert client.get(f"{API}/courses/{course['id']}").status_code == 200  # course survived


def test_the_dev_frontend_and_same_origin_spa_and_non_browser_clients_still_work(client, course):
    dev = {"Origin": "http://localhost:5173"}
    assert client.post(f"{API}/courses", json={"name": "a"}, headers=dev).status_code == 201
    same = {"Origin": "http://testserver"}  # what a browser sends when the SPA is served by the API itself
    assert client.post(f"{API}/courses", json={"name": "b"}, headers=same).status_code == 201
    assert client.post(f"{API}/courses", json={"name": "c"}).status_code == 201  # curl / scripts: no Origin
    assert client.get(f"{API}/courses", headers=EVIL).status_code == 200  # reads are protected by CORS + Host check


def test_foreign_host_header_is_refused_dns_rebinding():
    with TestClient(app, base_url="http://evil.example") as c:
        r = c.get(f"{API}/courses")
        assert r.status_code == 400
        assert "name" not in r.text
    with TestClient(app, base_url="http://localhost:8000") as c:  # port is ignored
        assert c.get(f"{API}/health").status_code == 200
