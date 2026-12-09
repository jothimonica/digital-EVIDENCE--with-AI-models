"""File validation, filename sanitization, MIME inspection, and classification."""

from pathlib import Path
import re
import zipfile

import magic
from fastapi import status

from app.core.config import Settings
from app.evidence.schemas import EvidenceCategory

EVIDENCE_ID_PATTERN = re.compile(r"^EVD-\d{8}-[A-F0-9]{6}$")
WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)
OOXML_DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


class EvidenceError(Exception):
    """Base domain exception mapped to an explicit HTTP error response."""

    def __init__(
        self,
        message: str,
        status_code: int,
        error_code: str,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


class InvalidFileError(EvidenceError):
    """Raised when an uploaded file or filename is empty or malformed (HTTP 400)."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_400_BAD_REQUEST,
            error_code="invalid_file",
        )


class PayloadTooLargeError(EvidenceError):
    """Raised when an upload exceeds MAX_UPLOAD_SIZE_BYTES (HTTP 413)."""

    def __init__(self, max_size_bytes: int) -> None:
        super().__init__(
            message=(
                f"Uploaded file exceeds the maximum allowed size of "
                f"{max_size_bytes} bytes."
            ),
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            error_code="file_too_large",
        )


class UnsupportedMediaError(EvidenceError):
    """Raised on unsupported extensions or extension/MIME mismatches (HTTP 415)."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            error_code="unsupported_media_type",
        )


class EvidenceNotFoundError(EvidenceError):
    """Raised when an Evidence ID does not exist (HTTP 404)."""

    def __init__(self, evidence_id: str) -> None:
        super().__init__(
            message=f"Evidence record '{evidence_id}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="evidence_not_found",
        )


class InternalProcessingError(EvidenceError):
    """Raised when an internal storage or database operation fails (HTTP 500)."""

    def __init__(
        self, message: str = "An unexpected internal processing error occurred."
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code="internal_server_error",
        )


def sanitize_and_validate_filename(raw_filename: str | None) -> tuple[str, str]:
    """Validate an uploaded filename against path traversal and return (name, ext).

    Rejects path separators, parent directory traversal tokens, drive letters,
    control characters, reserved OS device names, and missing extensions.
    """
    if raw_filename is None:
        raise InvalidFileError("Uploaded file must include a filename.")

    cleaned = raw_filename.strip()
    if not cleaned:
        raise InvalidFileError("Uploaded filename cannot be empty.")

    if len(cleaned) > 255:
        raise InvalidFileError("Uploaded filename exceeds 255 characters.")

    if any(ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise InvalidFileError("Filename contains invalid control characters.")

    if any(token in cleaned for token in ("/", "\\", "..", ":")):
        raise InvalidFileError(
            "Invalid filename: path separators and traversal sequences are forbidden."
        )

    parsed = Path(cleaned)
    if parsed.name != cleaned:
        raise InvalidFileError("Invalid filename structure.")

    stem = parsed.stem
    suffix = parsed.suffix.lower()
    if not stem or not suffix or len(suffix) <= 1 or stem.startswith("."):
        raise InvalidFileError(
            "Filename must contain a valid base name and file extension."
        )

    if stem.upper() in WINDOWS_RESERVED_NAMES:
        raise InvalidFileError("Filename uses a reserved system name.")

    extension = suffix.lstrip(".")
    return cleaned, extension


def validate_extension(
    extension: str, settings: Settings
) -> tuple[EvidenceCategory, list[str]]:
    """Verify extension is configured and return its category and expected MIMEs."""
    normalized = extension.lower().lstrip(".")
    for category_name, extensions_map in settings.ALLOWED_EVIDENCE_FORMATS.items():
        if normalized in extensions_map:
            return EvidenceCategory(category_name), [
                mime.lower() for mime in extensions_map[normalized]
            ]

    raise UnsupportedMediaError(
        f"File extension '.{normalized}' is not supported for evidence ingestion."
    )


def _is_valid_docx_archive(file_path: Path) -> bool:
    """Verify a ZIP-detected .docx file contains OOXML Word package markers."""
    if not zipfile.is_zipfile(file_path):
        return False
    try:
        with zipfile.ZipFile(file_path, "r") as archive:
            names = set(archive.namelist())
        return "[Content_Types].xml" in names and "word/document.xml" in names
    except zipfile.BadZipFile:
        return False


def detect_and_validate_mime(
    file_path: Path,
    extension: str,
    expected_mimes: list[str],
) -> str:
    """Detect actual file MIME type via python-magic and verify extension consistency."""
    try:
        raw_mime = magic.from_file(str(file_path), mime=True)
    except Exception as exc:
        raise InvalidFileError("Unable to inspect uploaded file content.") from exc

    detected_mime = raw_mime.split(";")[0].strip().lower()
    if not detected_mime:
        raise UnsupportedMediaError("Could not determine file MIME type from content.")

    normalized_ext = extension.lower().lstrip(".")
    expected_set = {mime.lower() for mime in expected_mimes}

    if detected_mime not in expected_set:
        raise UnsupportedMediaError(
            f"Content MIME type '{detected_mime}' does not match "
            f"declared extension '.{normalized_ext}'."
        )

    # Disambiguate OOXML .docx containers when libmagic reports generic application/zip
    if normalized_ext == "docx" and detected_mime == "application/zip":
        if not _is_valid_docx_archive(file_path):
            raise UnsupportedMediaError(
                "Uploaded '.docx' file is not a valid OOXML Word document."
            )
        return OOXML_DOCX_MIME

    return detected_mime


def is_valid_evidence_id(evidence_id: str) -> bool:
    """Check whether an Evidence ID matches the server-generated format."""
    return bool(EVIDENCE_ID_PATTERN.match(evidence_id))
