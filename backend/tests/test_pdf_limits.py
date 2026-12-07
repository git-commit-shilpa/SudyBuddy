"""A tiny PDF must not be able to expand into a huge amount of work (decompression bomb)."""

import asyncio
import io
import zlib

from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject, NumberObject

from app.config import get_settings
from app.ingestion import parsers
from tests import samples
from tests.conftest import upload

API = "/api/v1"
MB = 1024 * 1024


def _stream(w: PdfWriter, inflated_bytes: int, form: bool = False):
    """A Flate stream that is tiny on disk and `inflated_bytes` big once inflated."""
    s = DecodedStreamObject()
    s.set_data(b"")
    s._data = zlib.compress(b" " * inflated_bytes, 9)
    s[NameObject("/Filter")] = NameObject("/FlateDecode")
    if form:
        s[NameObject("/Type")] = NameObject("/XObject")
        s[NameObject("/Subtype")] = NameObject("/Form")
        s[NameObject("/BBox")] = ArrayObject([NumberObject(0), NumberObject(0), NumberObject(200), NumberObject(200)])
    return w._add_object(s)


def _pdf(w: PdfWriter) -> bytes:
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def _blank_pdf(pages: int) -> bytes:
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(200, 200)
    return _pdf(w)


def _content_bomb(inflated_bytes: int, pages: int = 1) -> bytes:
    """`pages` pages that all use ONE content stream."""
    w = PdfWriter()
    ref = _stream(w, inflated_bytes)
    for _ in range(pages):
        w.add_blank_page(200, 200)[NameObject("/Contents")] = ref
    return _pdf(w)


def _form_bomb(inflated_bytes: int) -> bytes:
    """The bomb hides in a Form XObject that the page draws, not in the page's own content."""
    w = PdfWriter()
    page = w.add_blank_page(200, 200)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/XObject"): DictionaryObject({NameObject("/Fm0"): _stream(w, inflated_bytes, form=True)})})
    return _pdf(w)


def _limit(monkeypatch, mb: int = 1, pages: int = 2000) -> None:
    s = get_settings()
    monkeypatch.setattr(s, "max_pdf_content_mb", mb)
    monkeypatch.setattr(s, "max_pdf_pages", pages)


def _put(client, course, data: bytes):
    return upload(client, course["id"], "x.pdf", data)


def test_pdf_content_bomb_is_refused_before_anything_is_parsed(client, course, monkeypatch):
    _limit(monkeypatch)

    def must_not_run(*_args):
        raise AssertionError("the parser ran on a bomb")

    monkeypatch.setattr(parsers, "parse_file", must_not_run)
    r = _put(client, course, _content_bomb(3 * MB))
    assert r.status_code == 422 and "unsafe" in r.json()["detail"]
    assert client.get(f"{API}/courses/{course['id']}/materials").json() == []  # nothing was stored


def test_a_stream_shared_by_many_pages_is_counted_for_each_page(client, course, monkeypatch):
    _limit(monkeypatch)  # 1 MB budget; the one shared stream is 600 KB inflated
    assert _put(client, course, _content_bomb(600_000, pages=1)).status_code == 201
    assert _put(client, course, _content_bomb(600_000, pages=2)).status_code == 422  # 1.2 MB of work


def test_a_bomb_hidden_in_a_form_xobject_is_refused(client, course, monkeypatch):
    _limit(monkeypatch)
    assert _put(client, course, _form_bomb(3 * MB)).status_code == 422
    assert _put(client, course, _form_bomb(10_000)).status_code == 201


def test_pdfs_with_too_many_pages_are_refused(client, course, monkeypatch):
    _limit(monkeypatch, pages=3)
    r = _put(client, course, _blank_pdf(5))
    assert r.status_code == 422 and "5 pages" in r.json()["detail"]
    assert _put(client, course, _blank_pdf(3)).status_code == 201


def test_normal_pdfs_are_unaffected_by_the_default_limits(client, course):
    assert upload(client, course["id"], "plants.pdf", samples.sample_pdf()).status_code == 201


def test_counting_stops_early_instead_of_inflating_the_whole_bomb():
    raw = zlib.compress(b" " * (200 * MB), 9)  # 200 MB once inflated
    counted = parsers._inflated_len(raw, MB)
    assert MB < counted <= 3 * MB  # past the budget, but nowhere near 200 MB


def test_a_corrupt_pdf_still_gets_the_usual_clean_error(client, course):
    r = upload(client, course["id"], "x.pdf", b"%PDF-1.4\nthis is not really a pdf")
    assert r.status_code == 422 and "could not be read" in r.json()["detail"]


def test_reading_a_pdf_happens_off_the_event_loop(client, course, monkeypatch):
    """A slow file must not stall every other request, so the parser runs in a worker thread."""
    where: list[str] = []
    real = parsers.parse_file

    def spy(kind, data):
        try:
            asyncio.get_running_loop()
            where.append("event loop")
        except RuntimeError:
            where.append("worker thread")
        return real(kind, data)

    monkeypatch.setattr(parsers, "parse_file", spy)
    assert upload(client, course["id"], "plants.pdf", samples.sample_pdf()).status_code == 201
    assert where == ["worker thread"]
