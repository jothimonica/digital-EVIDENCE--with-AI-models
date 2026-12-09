"""Private temporary staging storage for validated evidence uploads."""

from dataclasses import dataclass
import logging
from pathlib import Path

from fastapi import UploadFile

from app.evidence.validators import InvalidFileError, PayloadTooLargeError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class StagedFileResult:
    """Metadata produced after streaming a file into private staging storage."""

    storage_ref: str
    absolute_path: Path
    file_size: int


class StagingStorage:
    """Manages private local staging storage for Phase 2 evidence ingestion."""

    def __init__(self, staging_dir: Path) -> None:
        self.staging_dir = staging_dir.resolve()
        self.staging_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, storage_ref: str) -> Path:
        """Resolve an internal filename strictly within staging_dir."""
        candidate = Path(storage_ref)
        if candidate.name != storage_ref or ".." in storage_ref:
            raise InvalidFileError("Invalid internal storage reference.")
        resolved = (self.staging_dir / candidate.name).resolve()
        if not resolved.is_relative_to(self.staging_dir):
            raise InvalidFileError("Storage path escaped staging boundary.")
        return resolved

    async def save_upload_stream(
        self,
        upload_file: UploadFile,
        internal_filename: str,
        max_size_bytes: int,
        chunk_size_bytes: int,
    ) -> StagedFileResult:
        """Stream an UploadFile in chunks to staging, enforcing size and empty checks.

        Deletes any partial file automatically if validation fails or an error occurs.
        """
        target_path = self._resolve_safe_path(internal_filename)
        total_bytes = 0

        try:
            await upload_file.seek(0)
            with target_path.open("xb") as destination:
                while True:
                    chunk = await upload_file.read(chunk_size_bytes)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > max_size_bytes:
                        raise PayloadTooLargeError(max_size_bytes)
                    destination.write(chunk)

            if total_bytes == 0:
                raise InvalidFileError("Uploaded file is empty (0 bytes).")

            return StagedFileResult(
                storage_ref=internal_filename,
                absolute_path=target_path,
                file_size=total_bytes,
            )
        except Exception:
            self._unlink_quietly(target_path)
            raise

    def delete_staged_file(self, storage_ref: str) -> None:
        """Delete a staged file by its relative internal storage reference."""
        try:
            target_path = self._resolve_safe_path(storage_ref)
        except InvalidFileError:
            logger.warning("Refused to delete invalid storage_ref '%s'", storage_ref)
            return
        self._unlink_quietly(target_path)

    @staticmethod
    def _unlink_quietly(file_path: Path) -> None:
        """Remove a temporary file if it exists without masking upstream errors."""
        try:
            file_path.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("Failed to remove staged file '%s': %s", file_path.name, exc)
