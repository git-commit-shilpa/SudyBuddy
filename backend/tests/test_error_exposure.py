"""Internal error details must never reach API clients (CodeQL py/stack-trace-exposure); they are logged instead."""
import logging

import pytest
from fastapi.testclient import TestClient

from app.ai.client import OLLAMA_UNREACHABLE, LLMError, set_llm_override
from app.main import app

API = "/api/v1"
LEAK = "Traceback (most recent call last): File '/srv/secret/app.py' http://10.9.8.7:11434 token=abc123"


class _Broken:
    """An LLM whose model listing fails with an exception message full of internals."""

    def __init__(self, exc: Exception):
        self.exc = exc

    def list_models(self):
        raise self.exc


@pytest.fixture
def broken_llm():
    def install(exc: Exception):
        set_llm_override(_Broken(exc))
    yield install
    set_llm_override(None)


def _assert_no_leak(text: str):
    for fragment in ("Traceback", "/srv/secret", "10.9.8.7", "abc123"):
        assert fragment not in text, f"leaked {fragment!r}: {text}"


def test_ai_status_returns_fixed_message_not_exception_text(client, broken_llm, caplog):
    broken_llm(LLMError(LEAK))
    with caplog.at_level(logging.WARNING, logger="studybuddy"):
        r = client.get(f"{API}/ai/status")
    assert r.status_code == 200
    body = r.json()
    assert body["available"] is False and body["message"] == OLLAMA_UNREACHABLE
    _assert_no_leak(r.text)
    assert "10.9.8.7" in caplog.text  # the detail is still available to the operator in the server log


@pytest.mark.parametrize("path", ["settings/model", "settings/vision-model"])
def test_saving_a_model_setting_hides_exception_text(client, broken_llm, caplog, path):
    broken_llm(LLMError(LEAK))
    with caplog.at_level(logging.WARNING, logger="studybuddy"):
        r = client.put(f"{API}/{path}", json={"model": "llama3.2:3b"})
    assert r.status_code == 503 and r.json()["detail"] == OLLAMA_UNREACHABLE
    _assert_no_leak(r.text)
    assert "10.9.8.7" in caplog.text


def test_unexpected_exception_gives_generic_500_without_internals(broken_llm, caplog):
    broken_llm(RuntimeError(LEAK))
    with TestClient(app, raise_server_exceptions=False) as c:
        with caplog.at_level(logging.ERROR, logger="studybuddy"):
            r = c.get(f"{API}/ai/status")
    assert r.status_code == 500 and r.json() == {"detail": "Something went wrong on the server."}
    _assert_no_leak(r.text)
    assert "abc123" in caplog.text  # full traceback goes to the log only
