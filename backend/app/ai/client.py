"""LLM access. Ollama is the only real provider; FakeLLM exists for automated tests."""

from __future__ import annotations

import json
import re
from typing import Any, Protocol

import httpx

from ..config import Settings, get_settings


class LLMError(Exception):
    """Safe-to-display failure talking to the model."""


# Fixed text shown to API clients when the model server can't be listed. The underlying error is logged, never returned.
OLLAMA_UNREACHABLE = "Cannot reach Ollama. Start it (open the Ollama app or run `ollama serve`)."


class LLM(Protocol):
    def list_models(self) -> list[dict]: ...

    def generate_json(
        self, *, task: str, system: str, user: str, schema: dict, model: str
    ) -> dict[str, Any]: ...

    def describe_image(self, *, image_jpeg: bytes, model: str, hint: str = "") -> str: ...

    def free_memory(self, keep: str = "") -> None: ...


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
            raise LLMError(OLLAMA_UNREACHABLE) from e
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

    def free_memory(self, keep: str = "") -> None:
        """Unload every Ollama model except `keep`. On small machines two models in RAM at once
        (e.g. text + vision) exhaust memory, so we only ever hold the one we're about to use."""
        try:
            with self._http(5) as c:
                loaded = [m["name"] for m in c.get("/api/ps").json().get("models", [])]
                for name in loaded:
                    if keep and (name == keep or name == f"{keep}:latest"):
                        continue
                    c.post("/api/generate", json={"model": name, "keep_alive": 0})
        except (httpx.HTTPError, ValueError, KeyError):
            pass  # best effort: never fail a job because memory couldn't be freed

    def describe_image(self, *, image_jpeg: bytes, model: str, hint: str = "") -> str:
        """Read one image with a local Ollama vision model (text, tables, charts, diagrams)."""
        import base64

        prompt = VISION_PROMPT + (f"\nContext: {hint}" if hint else "")
        payload = {
            "model": model, "stream": False, "keep_alive": "2m",
            "options": {"temperature": 0, "num_ctx": min(self.s.num_ctx, 4096)},  # small context = far less RAM
            "messages": [{"role": "user", "content": prompt, "images": [base64.b64encode(image_jpeg).decode()]}],
        }
        try:
            with self._http(self.s.vision_timeout_s) as c:
                r = c.post("/api/chat", json=payload)
            if r.status_code == 404:
                raise LLMError(
                    f"Vision model '{model}' is not installed. Run `ollama pull {model}` or pick another in Settings.")
            r.raise_for_status()
            return r.json()["message"]["content"].strip()
        except LLMError:
            raise
        except httpx.ConnectError as e:
            raise LLMError("Cannot reach Ollama. Start it and try again.") from e
        except httpx.TimeoutException as e:
            raise LLMError("The vision model took too long to read an image.") from e
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise LLMError("The vision model returned an unusable response.") from e


VISION_PROMPT = """You are reading one image taken from a student's study material.
1. Transcribe ALL visible text exactly as written, keeping the reading order (titles, labels, captions, bullet points, table cells, equations).
2. If the image is a chart, graph, table, diagram, flowchart or map, then describe its structure and every value, label, axis, arrow and relationship you can see.
3. Do NOT guess, interpret beyond what is visible, or add outside knowledge.
4. If the image is purely decorative (a logo, background, stock photo or icon with no information), answer with exactly: NONE
Write plain text only."""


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
