"""Application service orchestrating Phase 2 evidence ingestion and queries."""

from datetime import UTC, datetime
import logging
import secrets

from fastapi import UploadFile
from sqlalchemy import asc, desc, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.evidence.models import Evidence
from app.evidence.schemas import EvidenceCategory, EvidenceStatus, SortOrder
from app.evidence.storage import StagingStorage
from app.evidence.validators import (
    EvidenceNotFoundError,
    InternalProcessingError,
    detect_and_validate_mime,
    is_valid_evidence_id,
    sanitize_and_validate_filename,
    validate_extension,
)

logger = logging.getLogger(__name__)


def generate_evidence_id(now: datetime | None = None) -> str:
    """Generate a unique server-side Evidence ID (EVD-YYYYMMDD-XXXXXX)."""
    timestamp = now or datetime.now(UTC)
    date_part = timestamp.strftime("%Y%m%d")
    random_part = secrets.token_hex(3).upper()
    return f"EVD-{date_part}-{random_part}"


def _normalize_optional_text(value: str | None) -> str | None:
    """Strip whitespace and normalize blank optional strings to None."""
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class EvidenceService:
    """Coordinates validation, staging storage, and PostgreSQL registration."""

    def __init__(self, storage: StagingStorage) -> None:
        self.storage = storage

    def _allocate_unique_evidence_id(self, db: Session, uploaded_at: datetime) -> str:
        """Generate an Evidence ID verified not to collide in the database."""
        for _ in range(10):
            candidate = generate_evidence_id(uploaded_at)
            exists = db.execute(
                select(Evidence.id).where(Evidence.evidence_id == candidate)
            ).scalar_one_or_none()
            if exists is None:
                return candidate
        raise RuntimeError("Failed to allocate a unique Evidence ID.")

    async def ingest_evidence(
        self,
        db: Session,
        upload_file: UploadFile,
        settings: Settings,
        case_reference: str | None = None,
        description: str | None = None,
    ) -> Evidence:
        """Validate, stage, classify, and register an uploaded digital evidence file."""
        original_filename, extension = sanitize_and_validate_filename(
            upload_file.filename
        )
        category, expected_mimes = validate_extension(extension, settings)

        uploaded_at = datetime.now(UTC)
        evidence_id = self._allocate_unique_evidence_id(db, uploaded_at)
        internal_filename = f"{evidence_id}.{extension}"

        staged = await self.storage.save_upload_stream(
            upload_file=upload_file,
            internal_filename=internal_filename,
            max_size_bytes=settings.MAX_UPLOAD_SIZE_BYTES,
            chunk_size_bytes=settings.UPLOAD_CHUNK_SIZE_BYTES,
        )

        try:
            detected_mime = detect_and_validate_mime(
                file_path=staged.absolute_path,
                extension=extension,
                expected_mimes=expected_mimes,
            )

            record = Evidence(
                evidence_id=evidence_id,
                original_filename=original_filename,
                file_extension=extension,
                detected_mime_type=detected_mime,
                evidence_category=category.value,
                file_size=staged.file_size,
                uploaded_at=uploaded_at,
                case_reference=_normalize_optional_text(case_reference),
                description=_normalize_optional_text(description),
                temporary_storage_ref=staged.storage_ref,
                status=EvidenceStatus.UPLOADED_PENDING_PRESERVATION.value,
            )
            db.add(record)
            db.commit()
            db.refresh(record)
            logger.info(
                "Registered evidence %s (%s, %d bytes, mime=%s)",
                record.evidence_id,
                record.evidence_category,
                record.file_size,
                record.detected_mime_type,
            )
            return record
        except SQLAlchemyError as exc:
            db.rollback()
            self.storage.delete_staged_file(staged.storage_ref)
            logger.exception(
                "Database error while registering evidence %s; staged file removed.",
                evidence_id,
            )
            raise InternalProcessingError(
                "Failed to register evidence record in the database."
            ) from exc
        except Exception:
            db.rollback()
            self.storage.delete_staged_file(staged.storage_ref)
            raise

    def get_evidence_by_id(self, db: Session, evidence_id: str) -> Evidence:
        """Retrieve an Evidence record by its public Evidence ID."""
        cleaned_id = evidence_id.strip().upper()
        if not is_valid_evidence_id(cleaned_id):
            raise EvidenceNotFoundError(evidence_id)

        record = db.execute(
            select(Evidence).where(Evidence.evidence_id == cleaned_id)
        ).scalar_one_or_none()
        if record is None:
            raise EvidenceNotFoundError(cleaned_id)
        return record

    def list_evidence(
        self,
        db: Session,
        limit: int = 20,
        offset: int = 0,
        category: EvidenceCategory | None = None,
        case_reference: str | None = None,
        sort_order: SortOrder = SortOrder.DESC,
    ) -> tuple[list[Evidence], int]:
        """Return paginated, filtered, and date-ordered Evidence records."""
        filters = []
        if category is not None:
            filters.append(Evidence.evidence_category == category.value)
        cleaned_case = _normalize_optional_text(case_reference)
        if cleaned_case is not None:
            filters.append(Evidence.case_reference == cleaned_case)

        count_stmt = select(func.count(Evidence.id))
        query_stmt = select(Evidence)
        if filters:
            count_stmt = count_stmt.where(*filters)
            query_stmt = query_stmt.where(*filters)

        order_fn = desc if sort_order == SortOrder.DESC else asc
        query_stmt = (
            query_stmt.order_by(order_fn(Evidence.uploaded_at), order_fn(Evidence.id))
            .offset(offset)
            .limit(limit)
        )

        total = int(db.execute(count_stmt).scalar_one())
        items = list(db.execute(query_stmt).scalars().all())
        return items, total
