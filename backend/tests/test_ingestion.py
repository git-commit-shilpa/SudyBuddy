import io
import zipfile

import pytest

from app.ingestion import parsers

from . import samples
from .conftest import upload


def test_pdf_pages_are_numbered_and_blank_pages_flagged():
    doc = parsers.parse_pdf(samples.sample_pdf(blank=(4,)))
    assert doc.unit_kind == "page"
    assert [u.unit_no for u in doc.units] == [1, 2, 3, 4]
    assert "chloroplasts" in doc.units[0].text
    assert "Calvin" in doc.units[2].text
    assert doc.units[3].text == ""
    assert any("page 4" in w for w in doc.warnings)


def test_pptx_slides_include_titles_and_speaker_notes():
    doc = parsers.parse_pptx(samples.sample_pptx(with_blank=True))
    assert doc.unit_kind == "slide"
    assert doc.units[1].title == "Light reactions"
    assert "examinable" in doc.units[1].text
    assert any("slide 4" in w for w in doc.warnings)


def test_docx_split_by_headings_with_tables():
    doc = parsers.parse_docx(samples.sample_docx())
    assert doc.unit_kind == "section"
    assert [u.title for u in doc.units][:3] == ["Photosynthesis overview", "Light reactions", "Calvin cycle"]
    assert "Energy currency" in doc.units[-1].text
    assert any("no fixed pages" in w for w in doc.warnings)


def test_docx_without_headings_warns_and_still_splits():
    doc = parsers.parse_docx(samples.sample_docx(headings=False))
    assert doc.units and any("No headings" in w for w in doc.warnings)


def test_detect_type_rejects_spoofed_and_unknown_files():
    with pytest.raises(parsers.IngestionError):
        parsers.detect_type("evil.pdf", b"MZ\x90\x00")
    with pytest.raises(parsers.IngestionError):
        parsers.detect_type("notes.txt", b"hello")
    with pytest.raises(parsers.IngestionError):
        parsers.detect_type("a.docx", b"%PDF-1.4")
    assert parsers.detect_type("A.PDF", b"%PDF-1.7") == "pdf"


def test_zip_safety_rejects_bombs_and_wrong_format():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "0" * 5_000_000)
    with pytest.raises(parsers.IngestionError, match="unsafe size"):
        parsers.check_zip_safety(buf.getvalue(), "docx", 1_000_000)
    with pytest.raises(parsers.IngestionError, match="not a valid PPTX"):
        parsers.check_zip_safety(buf.getvalue(), "pptx", 10**9)
    with pytest.raises(parsers.IngestionError):
        parsers.check_zip_safety(b"PK\x03\x04garbage", "docx", 10**9)


def test_upload_endpoint_accepts_all_three_formats(client, course):
    cid = course["id"]
    for name, data, kind in [
        ("a.pdf", samples.sample_pdf(), "page"),
        ("b.pptx", samples.sample_pptx(), "slide"),
        ("c.docx", samples.sample_docx(), "section"),
    ]:
        r = upload(client, cid, name, data)
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["status"] == "ready" and body["unit_kind"] == kind and body["usable_units"] >= 3
        assert body["warnings"], "limitations must be communicated"
    assert len(client.get(f"/api/v1/courses/{cid}/materials").json()) == 3


def test_upload_rejects_bad_files_with_clear_messages(client, course):
    cid = course["id"]
    assert upload(client, cid, "x.exe", b"MZ").status_code == 422
    assert upload(client, cid, "x.pdf", b"not a pdf").status_code == 422
    assert upload(client, cid, "empty.pdf", b"").status_code == 422
    r = upload(client, cid, "../../etc/passwd.pdf", b"%PDF-1.4 garbage")
    assert r.status_code == 422


def test_scanned_pdf_is_kept_but_marked_failed_with_explanation(client, course):
    data = parsers_blank = samples.make_pdf(["", ""], blank_pages=(1, 2))
    assert parsers_blank
    r = upload(client, course["id"], "scan.pdf", data)
    assert r.status_code == 201
    assert r.json()["status"] == "failed" and "No readable text" in r.json()["error"]


def test_stored_filename_is_server_chosen(client, course, tmp_path):
    from app.config import get_settings

    r = upload(client, course["id"], "..\\..\\evil.pdf", samples.sample_pdf())
    assert r.status_code == 201 and r.json()["filename"] == "evil.pdf"
    stored = list(get_settings().uploads_dir.rglob("*.pdf"))
    assert stored and all("evil" not in p.name for p in stored)


def test_units_endpoint_returns_text_for_references(client, pdf_material):
    r = client.get(f"/api/v1/materials/{pdf_material['id']}/units").json()
    assert [u["unit_no"] for u in r["units"]] == [1, 2, 3]
