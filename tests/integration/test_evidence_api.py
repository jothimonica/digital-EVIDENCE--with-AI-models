"""Integration tests for Phase 2 Evidence Upload, Validation, and Retrieval APIs."""

import io
from pathlib import Path
import zipfile

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.evidence.models import Evidence
from app.evidence.validators import is_valid_evidence_id

# Minimal valid file content fixtures matching python-magic signatures
PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
)
JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
MP4_BYTES = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom\x00\x00\x00\x08free"
WAV_BYTES = (
    b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00"
    b"D\xac\x00\x00\x88X\x01\x00\x02\x00\x10\x00data\x00\x00\x00\x00"
)
PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
TXT_BYTES = b"Test forensic witness statement transcript.\n"


def _build_minimal_docx_bytes() -> bytes:
    """Create a minimal valid OOXML Word (.docx) payload in memory."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.'
            'wordprocessingml.document.main+xml"/>'
            "</Types>",
        )
        zf.writestr("word/document.xml", "<w:document/>")
    return buf.getvalue()


def test_successful_image_upload(client: TestClient, test_settings: Settings) -> None:
    """1. Successful image upload registers record and stages opaque file."""
    response = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("scene_photo.png", PNG_BYTES, "application/octet-stream")},
        data={"case_reference": "CASE-2026-101", "description": "Entrance photo"},
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["success"] is True
    assert is_valid_evidence_id(payload["evidence_id"])
    assert payload["original_filename"] == "scene_photo.png"
    assert payload["file_extension"] == "png"
    assert payload["evidence_category"] == "IMAGE"
    assert payload["detected_mime_type"] == "image/png"
    assert payload["file_size"] == len(PNG_BYTES)
    assert payload["case_reference"] == "CASE-2026-101"
    assert payload["description"] == "Entrance photo"
    assert payload["status"] == "UPLOADED_PENDING_PRESERVATION"
    assert "temporary_storage_ref" not in payload

    staged_files = list(test_settings.evidence_staging_path.iterdir())
    assert len(staged_files) == 1
    assert staged_files[0].name == f"{payload['evidence_id']}.png"
    assert staged_files[0].read_bytes() == PNG_BYTES


def test_successful_video_upload(client: TestClient) -> None:
    """2. Successful video upload classifies as VIDEO."""
    response = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("cctv_clip.mp4", MP4_BYTES, "video/mp4")},
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["evidence_category"] == "VIDEO"
    assert payload["detected_mime_type"] == "video/mp4"
    assert payload["file_size"] == len(MP4_BYTES)


def test_successful_audio_upload(client: TestClient) -> None:
    """3. Successful audio upload classifies as AUDIO."""
    response = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("voicemail.wav", WAV_BYTES, "audio/wav")},
    )
    assert response.status_code == 201
    payload = response.json()
    assert payload["evidence_category"] == "AUDIO"
    assert payload["detected_mime_type"] in {"audio/wav", "audio/x-wav"}
    assert payload["file_size"] == len(WAV_BYTES)


def test_successful_document_uploads(client: TestClient) -> None:
    """4. Successful PDF, DOCX, and TXT uploads classify as DOCUMENT."""
    pdf_resp = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("warrant.pdf", PDF_BYTES, "application/pdf")},
    )
    assert pdf_resp.status_code == 201
    assert pdf_resp.json()["evidence_category"] == "DOCUMENT"
    assert pdf_resp.json()["detected_mime_type"] == "application/pdf"

    docx_bytes = _build_minimal_docx_bytes()
    docx_resp = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("statement.docx", docx_bytes, "application/octet-stream")},
    )
    assert docx_resp.status_code == 201
    assert docx_resp.json()["evidence_category"] == "DOCUMENT"
    assert (
        docx_resp.json()["detected_mime_type"]
        == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )

    txt_resp = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("notes.txt", TXT_BYTES, "text/plain")},
    )
    assert txt_resp.status_code == 201
    assert txt_resp.json()["evidence_category"] == "DOCUMENT"
    assert txt_resp.json()["detected_mime_type"] == "text/plain"


def test_unsupported_extension_rejected(
    client: TestClient, test_settings: Settings
) -> None:
    """5. Unsupported file extensions return HTTP 415 and leave no staged files."""
    response = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
    )
    assert response.status_code == 415
    assert response.json()["error"] == "unsupported_media_type"
    assert list(test_settings.evidence_staging_path.iterdir()) == []


def test_mime_type_mismatch_rejected(
    client: TestClient, test_settings: Settings
) -> None:
    """6. Extension/MIME mismatch (even if client lies) returns HTTP 415 and cleans up."""
    response = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("spoofed.jpg", PDF_BYTES, "image/jpeg")},
    )
    assert response.status_code == 415
    assert response.json()["error"] == "unsupported_media_type"
    assert list(test_settings.evidence_staging_path.iterdir()) == []


def test_empty_file_rejected(client: TestClient, test_settings: Settings) -> None:
    """7. Zero-byte uploads return HTTP 400 and leave staging empty."""
    response = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("empty.png", b"", "image/png")},
    )
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_file"
    assert list(test_settings.evidence_staging_path.iterdir()) == []


def test_maximum_file_size_validation(
    client: TestClient, test_settings: Settings
) -> None:
    """8. Uploads exceeding MAX_UPLOAD_SIZE_BYTES return HTTP 413 and clean up."""
    oversize_bytes = b"A" * (test_settings.MAX_UPLOAD_SIZE_BYTES + 512)
    response = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("huge_log.txt", oversize_bytes, "text/plain")},
    )
    assert response.status_code == 413
    assert response.json()["error"] == "file_too_large"
    assert list(test_settings.evidence_staging_path.iterdir()) == []


def test_malicious_filename_rejected(
    client: TestClient, test_settings: Settings
) -> None:
    """9. Raw path traversal filenames sent by a client are rejected with HTTP 400."""
    boundary = "----ForensicTestBoundary7d9f"
    for bad_name in ("../../etc/passwd.txt", "..\\evil.png", "bad\x00name.png"):
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{bad_name}"\r\n'
            f"Content-Type: image/png\r\n\r\n"
        ).encode("utf-8") + PNG_BYTES + f"\r\n--{boundary}--\r\n".encode("utf-8")

        response = client.post(
            "/api/v1/evidence/upload",
            content=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        assert response.status_code == 400
        assert response.json()["error"] == "invalid_file"
    assert list(test_settings.evidence_staging_path.iterdir()) == []


def test_unique_evidence_id_generation_and_client_isolation(
    client: TestClient,
) -> None:
    """10. Uploading identical filenames produces distinct IDs; client cannot set ID."""
    r1 = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("duplicate.jpg", JPEG_BYTES, "image/jpeg")},
        data={"evidence_id": "EVD-20261209-CUSTOM"},
    )
    r2 = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("duplicate.jpg", JPEG_BYTES, "image/jpeg")},
    )
    assert r1.status_code == 201
    assert r2.status_code == 201
    id1 = r1.json()["evidence_id"]
    id2 = r2.json()["evidence_id"]
    assert id1 != "EVD-20261209-CUSTOM"
    assert id1 != id2


def test_evidence_database_registration(
    client: TestClient, test_settings: Settings
) -> None:
    """11. Valid upload persists complete metadata row in SQLAlchemy database."""
    resp = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("photo.jpg", JPEG_BYTES, "image/jpeg")},
        data={"case_reference": "CASE-DB-01", "description": "DB registration check"},
    )
    assert resp.status_code == 201
    evidence_id = resp.json()["evidence_id"]

    with Session(client.app.state.db_engine) as db:
        row = db.execute(
            select(Evidence).where(Evidence.evidence_id == evidence_id)
        ).scalar_one()
        assert row.id >= 1
        assert row.original_filename == "photo.jpg"
        assert row.file_extension == "jpg"
        assert row.detected_mime_type == "image/jpeg"
        assert row.evidence_category == "IMAGE"
        assert row.file_size == len(JPEG_BYTES)
        assert row.case_reference == "CASE-DB-01"
        assert row.description == "DB registration check"
        assert row.temporary_storage_ref == f"{evidence_id}.jpg"
        assert not Path(row.temporary_storage_ref).is_absolute()
        assert row.status == "UPLOADED_PENDING_PRESERVATION"


def test_evidence_retrieval_and_filtered_listing(client: TestClient) -> None:
    """12. Retrieve by Evidence ID and list with filters/pagination/ordering."""
    r1 = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("img.png", PNG_BYTES, "image/png")},
        data={"case_reference": "CASE-A"},
    )
    r2 = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("doc.pdf", PDF_BYTES, "application/pdf")},
        data={"case_reference": "CASE-B"},
    )
    r3 = client.post(
        "/api/v1/evidence/upload",
        files={"file": ("note.txt", TXT_BYTES, "text/plain")},
        data={"case_reference": "CASE-A"},
    )
    assert r1.status_code == r2.status_code == r3.status_code == 201

    id1 = r1.json()["evidence_id"]
    detail_resp = client.get(f"/api/v1/evidence/{id1}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["evidence_id"] == id1
    assert detail["evidence_category"] == "IMAGE"
    assert "temporary_storage_ref" not in detail

    # Filter by case_reference + sort_order=asc
    case_a_resp = client.get(
        "/api/v1/evidence",
        params={"case_reference": "CASE-A", "sort_order": "asc"},
    )
    assert case_a_resp.status_code == 200
    case_a_data = case_a_resp.json()
    assert case_a_data["total"] == 2
    assert [item["evidence_id"] for item in case_a_data["items"]] == [
        id1,
        r3.json()["evidence_id"],
    ]

    # Filter by category + pagination
    doc_resp = client.get(
        "/api/v1/evidence",
        params={"category": "DOCUMENT", "limit": 1, "offset": 1},
    )
    assert doc_resp.status_code == 200
    doc_data = doc_resp.json()
    assert doc_data["total"] == 2
    assert len(doc_data["items"]) == 1


def test_invalid_evidence_id_returns_404(client: TestClient) -> None:
    """13. Unknown or malformed Evidence IDs return HTTP 404."""
    assert client.get("/api/v1/evidence/EVD-20261209-FFFFFF").status_code == 404
    assert client.get("/api/v1/evidence/non-existent-id").status_code == 404


def test_database_failure_cleans_up_staged_file(
    client: TestClient,
    test_settings: Settings,
    monkeypatch,
) -> None:
    """14. Failed DB commit removes the staged file and leaves no orphaned artifact."""

    def broken_commit(self) -> None:
        raise SQLAlchemyError("Simulated database outage")

    monkeypatch.setattr(Session, "commit", broken_commit)

    with TestClient(client.app, raise_server_exceptions=False) as no_raise_client:
        response = no_raise_client.post(
            "/api/v1/evidence/upload",
            files={"file": ("evidence.png", PNG_BYTES, "image/png")},
        )
        assert response.status_code == 500
        assert response.json()["error"] == "internal_server_error"

    assert list(test_settings.evidence_staging_path.iterdir()) == []
