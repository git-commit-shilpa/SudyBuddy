import os
import tempfile

_TMP = tempfile.mkdtemp(prefix="studybuddy-test-")
os.environ["STUDYBUDDY_DATA_DIR"] = _TMP
os.environ["STUDYBUDDY_DATABASE_URL"] = "sqlite://"
os.environ["STUDYBUDDY_LLM_PROVIDER"] = "fake"
os.environ["STUDYBUDDY_ALLOWED_HOSTS"] = '["testserver","localhost"]'  # TestClient's default Host is "testserver"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.ai.client import set_llm_override  # noqa: E402
from app.main import app  # noqa: E402

from . import samples  # noqa: E402


@pytest.fixture
def client():
    set_llm_override(None)
    with TestClient(app) as c:  # lifespan creates a fresh in-memory DB
        yield c


@pytest.fixture
def course(client):
    return client.post("/api/v1/courses", json={"name": "Biology 101"}).json()


def upload(client, cid, name, data):
    return client.post(f"/api/v1/courses/{cid}/materials", files={"file": (name, data)})


@pytest.fixture
def pdf_material(client, course):
    r = upload(client, course["id"], "plants.pdf", samples.sample_pdf())
    assert r.status_code == 201, r.text
    return r.json()
