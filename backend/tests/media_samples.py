"""Build real images, image-only PDFs, Word/PowerPoint files with pictures, and MP4 videos for tests."""

from __future__ import annotations

import io
import math
import struct
import tempfile
import wave
from pathlib import Path

import av
from docx import Document
from docx.shared import Inches
from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.util import Inches as PInches

from . import samples


def _font(size: int):
    from PIL import ImageFont

    for name in ("arial.ttf", "DejaVuSans.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def make_png(text: str = "ATP synthase", size: tuple[int, int] = (640, 360), color: str = "white",
             font_size: int | None = None) -> bytes:
    """A picture of `text`. With `font_size` the text is large, wrapped and legible to a real vision model."""
    im = Image.new("RGB", size, color)
    d = ImageDraw.Draw(im)
    if font_size is None:
        d.text((20, size[1] // 2 - 6), text, fill="black")
    else:
        font, y, line = _font(font_size), 20, ""
        for word in text.split():
            if d.textlength(f"{line} {word}".strip(), font=font) > size[0] - 40 and line:
                d.text((20, y), line, fill="black", font=font)
                y, line = y + font_size + 8, word
            else:
                line = f"{line} {word}".strip()
        d.text((20, y), line, fill="black", font=font)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def image_only_pdf(texts: list[str], font_size: int | None = None) -> bytes:
    """A 'scanned' PDF: every page is just a picture, with no text layer."""
    pages = [Image.open(io.BytesIO(make_png(t, (800, 400), font_size=font_size))).convert("RGB") for t in texts]
    buf = io.BytesIO()
    pages[0].save(buf, "PDF", save_all=True, append_images=pages[1:])
    return buf.getvalue()


def make_wav(path: Path, seconds: float = 2.0, rate: int = 16000) -> None:
    """A quiet 440 Hz tone (stands in for speech when the transcriber is faked)."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(3000 * math.sin(2 * math.pi * 440 * i / rate)))
                               for i in range(int(seconds * rate))))


def make_mp4(path: Path, frame_texts: list[str], secs_each: int = 2, fps: int = 4, wav: Path | None = None,
             size: tuple[int, int] = (640, 360), font_size: int | None = None) -> None:
    """Encode a small MP4 whose frames show `frame_texts`, optionally muxing in the audio from `wav`."""
    with av.open(str(path), "w") as out:
        try:
            vs = out.add_stream("libx264", rate=fps)
        except Exception:  # noqa: BLE001 - codec not in this PyAV build
            vs = out.add_stream("mpeg4", rate=fps)
        vs.width, vs.height, vs.pix_fmt = size[0], size[1], "yuv420p"
        a_stream = None
        if wav is not None:
            a_stream = out.add_stream("aac", rate=16000, layout="mono")
        for text in frame_texts:
            im = Image.open(io.BytesIO(make_png(text, size, font_size=font_size))).convert("RGB")
            for _ in range(secs_each * fps):
                for pkt in vs.encode(av.VideoFrame.from_image(im)):
                    out.mux(pkt)
        for pkt in vs.encode():
            out.mux(pkt)
        if a_stream is not None:
            resampler = av.AudioResampler(format="fltp", layout="mono", rate=16000)
            with av.open(str(wav)) as src:
                for frame in src.decode(audio=0):
                    for rf in resampler.resample(frame):
                        for pkt in a_stream.encode(rf):
                            out.mux(pkt)
            for pkt in a_stream.encode():
                out.mux(pkt)


def sample_mp4(frame_texts=("Calvin cycle diagram",), with_audio: bool = True) -> bytes:
    with tempfile.TemporaryDirectory() as d:
        wav = Path(d) / "a.wav"
        make_wav(wav, 2 * len(frame_texts))
        mp4 = Path(d) / "v.mp4"
        make_mp4(mp4, list(frame_texts), wav=wav if with_audio else None)
        return mp4.read_bytes()


def pptx_with_media(picture_slide: int = 1, video_slide: int | None = 2, repeated_logo: bool = False,
                    tiny_icon: bool = False, with_audio: bool = True, picture: bytes | None = None,
                    video: bytes | None = None) -> bytes:
    """Slides with text from `samples.PAGES`, a picture on `picture_slide`, an embedded video on `video_slide`."""
    prs = Presentation()
    logo = make_png("LOGO", (200, 100))
    with tempfile.TemporaryDirectory() as d:
        vid = Path(d) / "clip.mp4"
        if video_slide:
            vid.write_bytes(video or sample_mp4(("Light reactions diagram",), with_audio))
        poster = Path(d) / "poster.png"
        poster.write_bytes(make_png("poster", (320, 180)))
        for i, (title, body) in enumerate(samples.PAGES, start=1):
            s = prs.slides.add_slide(prs.slide_layouts[1])
            s.shapes.title.text, s.placeholders[1].text = title, body
            if i == picture_slide:
                s.shapes.add_picture(io.BytesIO(picture or make_png("Stroma 6CO2 + 6H2O")), PInches(1), PInches(4), PInches(3))
            if repeated_logo:
                s.shapes.add_picture(io.BytesIO(logo), PInches(8), PInches(0.2), PInches(1))
            if tiny_icon and i == 1:
                s.shapes.add_picture(io.BytesIO(make_png("x", (16, 16))), PInches(8), PInches(5), PInches(0.2))
            if video_slide and i == video_slide:
                s.shapes.add_movie(str(vid), PInches(5), PInches(4), PInches(3), PInches(2), poster_frame_image=str(poster),
                                   mime_type="video/mp4")
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def docx_with_image() -> bytes:
    d = Document()
    d.add_heading("Light reactions", level=1)
    d.add_paragraph(samples.PAGES[1][1])
    d.add_picture(io.BytesIO(make_png("Thylakoid membrane diagram")), width=Inches(3))
    d.add_heading("Calvin cycle", level=1)
    d.add_paragraph(samples.PAGES[2][1])
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def speak_wav(path: Path, text: str) -> bool:
    """Real speech from Windows' built-in text-to-speech (SAPI). Returns False where unavailable."""
    import os
    import shutil
    import subprocess

    ps = shutil.which("powershell")
    if not ps:
        fallback = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        ps = str(fallback) if fallback.exists() else None
    if not ps:
        return False
    script = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              f"$s.SetOutputToWaveFile('{path}'); $s.Speak('{text}'); $s.Dispose()")
    r = subprocess.run([ps, "-NoProfile", "-Command", script], capture_output=True, check=False, timeout=120)  # noqa: S603
    return r.returncode == 0 and path.exists() and path.stat().st_size > 1000


def real_video(frame_texts: list[str], speech: str, font_size: int = 40) -> bytes | None:
    """An MP4 with legible on-screen text and a spoken narration, or None if speech can't be synthesised."""
    with tempfile.TemporaryDirectory() as d:
        wav, mp4 = Path(d) / "s.wav", Path(d) / "v.mp4"
        if not speak_wav(wav, speech):
            return None
        with wave.open(str(wav)) as w:
            secs = max(2, math.ceil(w.getnframes() / w.getframerate()) + 1)
        per = max(2, math.ceil(secs / len(frame_texts)))
        make_mp4(mp4, frame_texts, secs_each=per, wav=wav, font_size=font_size)
        return mp4.read_bytes()
