"""Pydantic schemas and domain enums for Phase 2 evidence ingestion."""

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class EvidenceCategory(str, Enum):
    """Supported forensic evidence categories."""

    IMAGE = "IMAGE"
    VIDEO = "VIDEO"
    AUDIO = "AUDIO"
    DOCUMENT = "DOCUMENT"


class EvidenceStatus(str, Enum):
    """Processing status values for ingested evidence."""

    UPLOADED_PENDING_PRESERVATION = "UPLOADED_PENDING_PRESERVATION"


class SortOrder(str, Enum):
    """Ordering direction for listing evidence records."""

    ASC = "asc"
    DESC = "desc"


class EvidenceUploadResponse(BaseModel):
    """Response payload returned after successful evidence ingestion."""

    success: bool = True
    evidence_id: str = Field(..., examples=["EVD-20261209-A1B2C3"])
    original_filename: str = Field(..., examples=["crime_scene_photo.jpg"])
    file_extension: str = Field(..., examples=["jpg"])
    evidence_category: EvidenceCategory
    detected_mime_type: str = Field(..., examples=["image/jpeg"])
    file_size: int = Field(..., gt=0, examples=[204800])
    uploaded_at: datetime
    case_reference: str | None = Field(default=None, examples=["CASE-2026-0412"])
    description: str | None = Field(
        default=None, examples=["Front entrance CCTV frame capture."]
    )
    status: str = Field(..., examples=["UPLOADED_PENDING_PRESERVATION"])


class EvidenceDetailResponse(BaseModel):
    """Public evidence metadata record (excludes internal server storage paths)."""

    model_config = ConfigDict(from_attributes=True)

    evidence_id: str
    original_filename: str
    file_extension: str
    evidence_category: EvidenceCategory
    detected_mime_type: str
    file_size: int
    uploaded_at: datetime
    case_reference: str | None = None
    description: str | None = None
    status: str


class EvidenceListResponse(BaseModel):
    """Paginated list of registered evidence records."""

    items: list[EvidenceDetailResponse]
    total: int = Field(..., ge=0)
    limit: int = Field(..., ge=1)
    offset: int = Field(..., ge=0)
