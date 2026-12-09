"""Unit tests for Phase 2 filename sanitization, MIME validation, and IDs."""

from pathlib import Path
import zipfile

import pytest

from app.core.config import Settings
from app.evidence.schemas import EvidenceCategory
from app.evidence.service import generate_evidence_id
from app.evidence.validators import (
    InvalidFileError,
    UnsupportedMediaError,
    detect_and_validate_mime,
    is_valid_evidence_id,
    sanitize_and_validate_filename,
    validate_extension,
)


@pytest.mark.parametrize(
    "bad_filename",
    [
        None,
        "",
        "   ",
        "../secret.png",
        "..\\secret.jpg",
        "/etc/passwd.txt",
        "C:\\Windows\\system32\\cmd.exe",
        "subdir/file.png",
        "bad\x00file.png",
        "bad\nfile.png",
        "noextension",
        ".png",
        "file.",
        "CON.txt",
        "nul.pdf",
        "a" * 252 + ".png",
    ],
)
def test_malicious_and_invalid_filenames_rejected(bad_filename: str | None) -> None:
    """Reject traversal sequences, separators, control chars, and invalid names."""
    with pytest.raises(InvalidFileError):
        sanitize_and_validate_filename(bad_filename)


def test_valid_filename_sanitization_and_extension_normalization() -> None:
    """Valid filenames return cleaned name and lowercase extension without dot."""
    name, ext = sanitize_and_validate_filename("  Crime_Scene_01.JPEG  ")
    assert name == "Crime_Scene_01.JPEG"
    assert ext == "jpeg"


def test_unsupported_extension_rejected() -> None:
    """Unsupported extensions raise UnsupportedMediaError (415)."""
    settings = Settings(_env_file=None)
    with pytest.raises(UnsupportedMediaError):
        validate_extension("exe", settings)
    with pytest.raises(UnsupportedMediaError):
        validate_extension("zip", settings)


def test_mime_mismatch_rejected(tmp_path: Path) -> None:
    """PNG bytes declared with .pdf or .jpg extension are rejected."""
    png_bytes = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    )
    fake_pdf = tmp_path / "fake.pdf"
    fake_pdf.write_bytes(png_bytes)

    settings = Settings(_env_file=None)
    _, expected_pdf_mimes = validate_extension("pdf", settings)
    with pytest.raises(UnsupportedMediaError):
        detect_and_validate_mime(fake_pdf, "pdf", expected_pdf_mimes)


def test_plain_zip_disguised_as_docx_rejected(tmp_path: Path) -> None:
    """A plain ZIP archive renamed to .docx must fail OOXML structural check."""
    fake_docx = tmp_path / "not_really.docx"
    with zipfile.ZipFile(fake_docx, "w") as zf:
        zf.writestr("readme.txt", "plain zip archive")

    settings = Settings(_env_file=None)
    category, expected_docx_mimes = validate_extension("docx", settings)
    assert category == EvidenceCategory.DOCUMENT
    with pytest.raises(UnsupportedMediaError):
        detect_and_validate_mime(fake_docx, "docx", expected_docx_mimes)


def test_evidence_id_generation_is_unique_and_valid() -> None:
    """Generated Evidence IDs follow EVD-YYYYMMDD-XXXXXX and are distinct."""
    ids = {generate_evidence_id() for _ in range(100)}
    assert len(ids) == 100
    assert all(is_valid_evidence_id(evd_id) for evd_id in ids)
