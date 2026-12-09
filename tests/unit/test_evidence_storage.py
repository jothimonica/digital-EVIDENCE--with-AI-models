"""Unit tests for private chunked staging storage and failure cleanup."""

import io
from pathlib import Path

from fastapi import UploadFile
import pytest

from app.evidence.storage import StagingStorage
from app.evidence.validators import InvalidFileError, PayloadTooLargeError


@pytest.mark.anyio
async def test_staging_storage_streams_chunks_and_cleans_up_on_oversize(
    tmp_path: Path,
) -> None:
    """Oversized uploads abort mid-stream and leave zero partial files behind."""
    staging_dir = tmp_path / "staging"
    storage = StagingStorage(staging_dir)

    oversized_upload = UploadFile(
        filename="large.bin",
        file=io.BytesIO(b"A" * 5000),
    )

    with pytest.raises(PayloadTooLargeError):
        await storage.save_upload_stream(
            upload_file=oversized_upload,
            internal_filename="EVD-20261209-ABCDEF.png",
            max_size_bytes=2048,
            chunk_size_bytes=512,
        )

    assert list(staging_dir.iterdir()) == []


@pytest.mark.anyio
async def test_staging_storage_rejects_empty_file_and_cleans_up(
    tmp_path: Path,
) -> None:
    """Zero-byte uploads raise InvalidFileError and leave staging directory empty."""
    staging_dir = tmp_path / "staging"
    storage = StagingStorage(staging_dir)

    empty_upload = UploadFile(filename="empty.png", file=io.BytesIO(b""))

    with pytest.raises(InvalidFileError):
        await storage.save_upload_stream(
            upload_file=empty_upload,
            internal_filename="EVD-20261209-000001.png",
            max_size_bytes=10240,
            chunk_size_bytes=1024,
        )

    assert list(staging_dir.iterdir()) == []


@pytest.mark.anyio
async def test_staging_storage_rejects_traversal_storage_ref(tmp_path: Path) -> None:
    """Internal storage reference cannot escape the staging directory."""
    storage = StagingStorage(tmp_path / "staging")
    upload = UploadFile(filename="ok.png", file=io.BytesIO(b"1234"))

    with pytest.raises(InvalidFileError):
        await storage.save_upload_stream(
            upload_file=upload,
            internal_filename="../escape.png",
            max_size_bytes=10240,
            chunk_size_bytes=1024,
        )
