"""Audio decoding smoke tests: real PyAV + real faster-whisper decoder, no mocked decoding.

Why this exists: faster-whisper decodes audio with PyAV, and PyAV 19 removed an argument that faster-whisper 1.2.1
still passes (`av.open(..., metadata_errors=...)`). Transcription then fails at run time with a TypeError, yet every
test that fakes the transcriber stays green. These tests run the *real* decode path on small committed fixtures so an
incompatible PyAV / faster-whisper pair fails CI (including Dependabot's PRs) instead of failing for users.

Fixtures (backend/tests/fixtures, synthetic and non-sensitive, ~137 KB together):
  speech.wav  16 kHz mono, a synthetic voice saying "ATP is made in the thylakoid membrane." (Windows SAPI voice)
  speech.mp4  160x90 H.264 video with the same speech as AAC audio (built with tests/media_samples.make_mp4)

Only the neural network weights are stubbed in the app-level test; the optional live test below runs the real model.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from faster_whisper.audio import decode_audio

from app.ai.speech import SpeechError, WhisperTranscriber

FIX = Path(__file__).parent / "fixtures"
SR = 16000
FIXTURES = ["speech.wav", "speech.mp4"]


@pytest.mark.parametrize("name", FIXTURES)
def test_faster_whisper_decodes_real_audio(name):
    """faster-whisper's own decoder (PyAV underneath) turns WAV and MP4/AAC into a real 16 kHz waveform."""
    audio = decode_audio(str(FIX / name), sampling_rate=SR)
    seconds = len(audio) / SR
    assert audio.dtype == np.float32
    assert 3.0 < seconds < 4.6, f"unexpected duration {seconds:.2f}s"
    rms = float(np.sqrt(np.mean(np.square(audio))))
    assert rms > 0.005, "decoded audio is silent - decoding did not produce the recorded speech"
    assert float(np.max(np.abs(audio))) <= 1.0


def test_wav_and_mp4_decode_to_comparable_audio():
    """The AAC track in the MP4 carries the same speech as the WAV (guards against a silently broken codec path)."""
    wav = decode_audio(str(FIX / "speech.wav"), sampling_rate=SR)
    mp4 = decode_audio(str(FIX / "speech.mp4"), sampling_rate=SR)
    n = min(len(wav), len(mp4))
    # loudness envelope in 100 ms windows; AAC is lossy, so compare shape not samples
    win = SR // 10
    env = lambda a: np.array([np.sqrt(np.mean(np.square(a[i:i + win]))) for i in range(0, n - win, win)])  # noqa: E731
    corr = float(np.corrcoef(env(wav), env(mp4))[0, 1])
    assert corr > 0.8, f"MP4 audio does not match the WAV speech (envelope correlation {corr:.2f})"


class _DecodingModel:
    """Stands in for the neural network only: it decodes with the real faster-whisper/PyAV path like WhisperModel does."""

    def transcribe(self, path, **kwargs):
        audio = decode_audio(path, sampling_rate=SR)
        seg = SimpleNamespace(start=0.0, end=len(audio) / SR, text=" decoded ")
        return [seg], SimpleNamespace(duration=len(audio) / SR)


@pytest.mark.parametrize("name", FIXTURES)
def test_app_transcriber_runs_real_decode_path(name, monkeypatch):
    monkeypatch.setattr(WhisperTranscriber, "_model", _DecodingModel())
    segs = WhisperTranscriber().transcribe(FIX / name)
    assert len(segs) == 1 and segs[0].text == "decoded"
    assert 3.0 < segs[0].end < 4.6


def test_app_transcriber_reports_undecodable_audio(monkeypatch, tmp_path):
    """A corrupt file must surface as the app's friendly SpeechError, not crash the background job."""
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"not really audio" * 100)
    monkeypatch.setattr(WhisperTranscriber, "_model", _DecodingModel())
    with pytest.raises(SpeechError):
        WhisperTranscriber().transcribe(bad)


@pytest.mark.live
@pytest.mark.skipif(
    not os.environ.get("STUDYBUDDY_LIVE_WHISPER"),
    reason="needs a Whisper model (one-time download from huggingface.co). Run with STUDYBUDDY_LIVE_WHISPER=1 "
    "(optionally STUDYBUDDY_LIVE_WHISPER_MODEL=tiny|base).",
)
@pytest.mark.parametrize("name", FIXTURES)
def test_real_whisper_transcribes_speech(name, monkeypatch):
    """End to end with the real model: the synthetic sentence is transcribed through WhisperTranscriber."""
    from faster_whisper import WhisperModel

    model = WhisperModel(os.environ.get("STUDYBUDDY_LIVE_WHISPER_MODEL", "base"), device="cpu", compute_type="int8")
    monkeypatch.setattr(WhisperTranscriber, "_model", model)
    text = " ".join(s.text for s in WhisperTranscriber().transcribe(FIX / name)).lower()
    assert "thylakoid" in text or "membrane" in text, f"unexpected transcript: {text!r}"
