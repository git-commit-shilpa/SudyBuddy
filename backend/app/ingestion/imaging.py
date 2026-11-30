"""Image and video helpers (Pillow + PyAV). No AI here."""

from __future__ import annotations

import io
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

MAX_SIDE = 1568  # larger images are downscaled before going to the vision model


def prepare_image(data: bytes, min_px: int, max_px: int = MAX_SIDE) -> bytes | None:
    """Return a JPEG suitable for the vision model, or None if the image is unreadable or too small to matter."""
    from PIL import Image, ImageFile, UnidentifiedImageError

    ImageFile.LOAD_TRUNCATED_IMAGES = False
    try:
        with Image.open(io.BytesIO(data)) as im:
            if min(im.size) < min_px:
                return None
            im.load()
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                bg = Image.new("RGB", im.size, "white")  # transparent PNGs: draw on white, not black
                bg.paste(im, mask=im.getchannel("A"))
                im = bg
            else:
                im = im.convert("RGB")
            im.thumbnail((max_px, max_px))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=88)
            return out.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return None


@dataclass
class VideoInfo:
    duration_s: float
    has_video: bool
    has_audio: bool


def probe(path: Path) -> VideoInfo:
    import av

    with av.open(str(path)) as c:
        dur = float(c.duration / av.time_base) if c.duration else 0.0
        if not dur:
            for s in c.streams:
                if s.duration and s.time_base:
                    dur = max(dur, float(s.duration * s.time_base))
        return VideoInfo(dur, bool(c.streams.video), bool(c.streams.audio))


def sample_frames(path: Path, every_s: int, max_frames: int, min_px: int, max_px: int = MAX_SIDE) -> Iterator[tuple[float, bytes]]:
    """Yield (timestamp_seconds, jpeg) roughly every `every_s` seconds, evenly thinned to `max_frames`."""
    import av

    with av.open(str(path)) as c:
        if not c.streams.video:
            return
        stream = c.streams.video[0]
        info = probe(path)
        dur = info.duration_s or 0.0
        n = max(1, min(max_frames, int(dur // every_s) + 1)) if dur else 1
        step = dur / n if dur and n > 1 else 0.0
        for i in range(n):
            t = (i * step) + min(1.0, step / 2 if step else 0.0)  # step slightly inside the clip
            try:
                if t:
                    c.seek(int(t / stream.time_base), stream=stream, backward=True)
                for frame in c.decode(stream):
                    if t and frame.time is not None and frame.time + 0.05 < t:
                        continue  # seeking lands on the previous keyframe; step forward to the wanted time
                    jpeg = prepare_image(_frame_png(frame), min_px, max_px)
                    if jpeg:
                        yield (float(frame.time or t), jpeg)
                    break
            except (av.error.FFmpegError, OSError, ValueError):
                continue


def _frame_png(frame) -> bytes:
    buf = io.BytesIO()
    frame.to_image().save(buf, "PNG")
    return buf.getvalue()


def fmt_ts(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600:d}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60:02d}:{s % 60:02d}"
