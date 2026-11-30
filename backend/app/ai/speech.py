"""Local speech-to-text with faster-whisper (runs on CPU, offline after a one-time model download)."""

from __future__ import annotations

import gc
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ..config import get_settings


class SpeechError(Exception):
    """Safe-to-display problem transcribing audio."""


@dataclass
class Segment:
    start: float
    end: float
    text: str


class Transcriber(Protocol):
    def transcribe(self, path: Path) -> list[Segment]: ...


class WhisperTranscriber:
    _model = None
    _lock = threading.Lock()

    def _load(self):
        s = get_settings()
        with self._lock:
            if WhisperTranscriber._model is None:
                try:
                    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
                    from faster_whisper import WhisperModel

                    s.models_dir.mkdir(parents=True, exist_ok=True)
                    WhisperTranscriber._model = WhisperModel(
                        s.whisper_model, device=s.whisper_device, compute_type="int8",
                        download_root=str(s.models_dir))
                except Exception as e:  # noqa: BLE001 - network, disk, unsupported CPU...
                    raise SpeechError(
                        f"The speech model '{s.whisper_model}' could not be loaded. The first use downloads it "
                        "once (about 150 MB) from huggingface.co, so you need to be online that one time."
                    ) from e
        return WhisperTranscriber._model

    def transcribe(self, path: Path) -> list[Segment]:
        model = self._load()
        try:
            segs, _info = model.transcribe(str(path), vad_filter=True, beam_size=1)
            return [Segment(x.start, x.end, x.text.strip()) for x in segs if x.text.strip()]
        except Exception as e:  # noqa: BLE001
            raise SpeechError("The audio in this video could not be transcribed.") from e


def release_speech_model() -> None:
    """Free the Whisper model's memory once a file has been processed."""
    with WhisperTranscriber._lock:
        WhisperTranscriber._model = None
    gc.collect()


class FakeTranscriber:
    def transcribe(self, path: Path) -> list[Segment]:
        return [Segment(0.0, 4.0, "Speaker says: ATP is produced in the thylakoid membrane."),
                Segment(4.0, 8.0, "Speaker says: the Calvin cycle fixes carbon dioxide.")]


_override: Transcriber | None = None


def set_transcriber_override(t: Transcriber | None) -> None:
    global _override
    _override = t


def get_transcriber() -> Transcriber:
    if _override is not None:
        return _override
    if get_settings().llm_provider == "fake":
        return FakeTranscriber()
    return WhisperTranscriber()
