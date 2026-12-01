"""A zip with an unsupported 'version needed to extract' must be a clean rejection, not a server error.

Found by the parser fuzzer (CI run on main, 180 s): zipfile.ZipFile raises NotImplementedError("zip file version 14.8") for such a
file, which escaped check_zip_safety and made POST /courses/{id}/materials return 500 instead of 422.
"""
import io
import struct
import zipfile

import pytest

from app.ingestion import parsers
from tests import samples

API = "/api/v1"
CENTRAL_DIRECTORY_SIGNATURE = b"PK\x01\x02"
LIMIT = 50 * 1024 * 1024


def with_extract_version(data: bytes, version: int) -> bytes:
    """Rewrite 'version needed to extract' (2 bytes at offset 6) in every central-directory entry."""
    out = bytearray(data)
    pos = out.find(CENTRAL_DIRECTORY_SIGNATURE)
    assert pos != -1
    while pos != -1:
        out[pos + 6:pos + 8] = struct.pack("<H", version)
        pos = out.find(CENTRAL_DIRECTORY_SIGNATURE, pos + 4)
    return bytes(out)


DOCS = {"docx": samples.sample_docx(), "pptx": samples.sample_pptx()}


@pytest.mark.parametrize("kind", sorted(DOCS))
@pytest.mark.parametrize("version", [64, 100, 148, 255, 65535])
def test_the_crafted_file_really_triggers_the_original_failure_mode(kind, version):
    """Precondition: without this, the tests below could pass for the wrong reason."""
    with pytest.raises(NotImplementedError, match="zip file version"):
        zipfile.ZipFile(io.BytesIO(with_extract_version(DOCS[kind], version)))


@pytest.mark.parametrize("kind", sorted(DOCS))
@pytest.mark.parametrize("version", [64, 100, 148, 255, 65535])
def test_unsupported_zip_version_is_an_ingestion_error(kind, version):
    with pytest.raises(parsers.IngestionError, match="corrupted or not a valid Office document"):
        parsers.check_zip_safety(with_extract_version(DOCS[kind], version), kind, LIMIT)


@pytest.mark.parametrize("kind", sorted(DOCS))
@pytest.mark.parametrize("version", [64, 148, 65535])
def test_upload_returns_422_not_500(client, course, kind, version):
    evil = with_extract_version(DOCS[kind], version)
    r = client.post(f"{API}/courses/{course['id']}/materials", files={"file": (f"evil.{kind}", evil)})
    assert r.status_code == 422, r.text
    assert "corrupted or not a valid Office document" in r.json()["detail"]
    assert "Traceback" not in r.text and "NotImplementedError" not in r.text
    assert client.get(f"{API}/courses/{course['id']}/materials").json() == []  # nothing was stored


@pytest.mark.parametrize("kind", sorted(DOCS))
@pytest.mark.parametrize("version", [10, 20, 45, 63])
def test_supported_versions_and_the_unmodified_file_still_pass(kind, version):
    """Unchanged behaviour: the zip spec's own versions (up to 6.3) are accepted, and valid files parse."""
    parsers.check_zip_safety(with_extract_version(DOCS[kind], version), kind, LIMIT)
    parsers.check_zip_safety(DOCS[kind], kind, LIMIT)
    assert parsers.parse_file(kind, DOCS[kind]).units
