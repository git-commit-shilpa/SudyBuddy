"""LLM access. Ollama is the only real provider; FakeLLM exists for automated tests."""

from __future__ import annotations

import json
import re
from typing import Any, Protocol

import httpx

from ..config import Settings, get_settings


class LLMError(Exception):
    """Safe-to-display failure talking to the model."""


class LLM(Protocol):
    def list_models(self) -> list[dict]: ...

    def generate_json(
        self, *, task: str, system: str, user: str, schema: dict, model: str
    ) -> dict[str, Any]: ...


class OllamaClient:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()

    def _http(self, timeout: float) -> httpx.Client:
        return httpx.Client(base_url=self.s.ollama_url, timeout=timeout)

    def list_models(self) -> list[dict]:
        try:
            with self._http(5) as c:
                r = c.get("/api/tags")
                r.raise_for_status()
        except httpx.HTTPError as e:
            raise LLMError(
                "Cannot reach Ollama. Start it (open the Ollama app or run `ollama serve`)."
            ) from e
        return [
            {"name": m["name"], "size": m.get("size", 0), "parameter_size": m.get("details", {}).get("parameter_size")}
            for m in r.json().get("models", [])
        ]

    def generate_json(self, *, task, system, user, schema, model):  # noqa: ANN001
        payload = {
            "model": model,
            "stream": False,
            "format": schema,
            "options": {"temperature": 0.2, "num_ctx": self.s.num_ctx},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        last_err: Exception | None = None
        for _attempt in range(2):  # one retry for malformed JSON
            try:
                with self._http(self.s.llm_timeout_s) as c:
                    r = c.post("/api/chat", json=payload)
                if r.status_code == 404:
                    raise LLMError(
                        f"Model '{model}' is not installed. Run `ollama pull {model}` or pick another in Settings."
                    )
                r.raise_for_status()
                content = r.json()["message"]["content"]
                return _loads(content)
            except LLMError:
                raise
            except httpx.ConnectError as e:
                raise LLMError("Cannot reach Ollama. Start it and try again.") from e
            except httpx.TimeoutException as e:
                raise LLMError("The model took too long to respond. Try a smaller selection or a faster model.") from e
            except (httpx.HTTPError, KeyError, ValueError) as e:
                last_err = e
        raise LLMError("The model returned an unusable response. Try again or choose another model.") from last_err


def _loads(content: str) -> dict:
    content = content.strip()
    content = re.sub(r"^```(?:json)?|```$", "", content, flags=re.M).strip()
    data = json.loads(content)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


_llm_override: LLM | None = None


def set_llm_override(llm: LLM | None) -> None:
    """Tests inject a stub here."""
    global _llm_override
    _llm_override = llm


def get_llm() -> LLM:
    if _llm_override is not None:
        return _llm_override
    if get_settings().llm_provider == "fake":
        from .fake import FakeLLM

        return FakeLLM()
    return OllamaClient()
