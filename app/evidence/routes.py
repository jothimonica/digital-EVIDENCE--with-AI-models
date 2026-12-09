"""FastAPI REST endpoints for Phase 2 evidence ingestion and retrieval."""

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.evidence.schemas import (
    EvidenceCategory,
    EvidenceDetailResponse,
    EvidenceListResponse,
    EvidenceUploadResponse,
    SortOrder,
)
from app.evidence.service import EvidenceService
from app.evidence.storage import StagingStorage

router = APIRouter(prefix="/evidence", tags=["Evidence"])


def get_evidence_service(
    settings: Settings = Depends(get_settings),
) -> EvidenceService:
    """Build EvidenceService backed by the configured private staging directory."""
    return EvidenceService(storage=StagingStorage(settings.evidence_staging_path))


@router.post(
    "/upload",
    response_model=EvidenceUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload digital evidence",
    description=(
        "Ingests an image, video, audio, or document file; validates filename safety, "
        "file size, extension, and python-magic content MIME type; assigns a unique "
        "server-side Evidence ID; registers metadata in PostgreSQL; and stages the file "
        "privately pending Phase 3 preservation. "
        "Note: JWT authentication will be enforced on this endpoint once the auth module "
        "is introduced."
    ),
    responses={
        status.HTTP_400_BAD_REQUEST: {"description": "Invalid or empty file."},
        status.HTTP_413_CONTENT_TOO_LARGE: {"description": "File size limit exceeded."},
        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: {
            "description": "Unsupported extension or MIME type mismatch."
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Invalid multipart request parameters."
        },
    },
)
async def upload_evidence(
    file: UploadFile = File(..., description="Digital evidence file to ingest."),
    case_reference: str | None = Form(
        default=None,
        max_length=128,
        description="Optional police case reference identifier.",
    ),
    description: str | None = Form(
        default=None,
        max_length=2000,
        description="Optional investigator notes describing the evidence.",
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    service: EvidenceService = Depends(get_evidence_service),
) -> EvidenceUploadResponse:
    """Validate and register an uploaded digital evidence file."""
    record = await service.ingest_evidence(
        db=db,
        upload_file=file,
        settings=settings,
        case_reference=case_reference,
        description=description,
    )
    return EvidenceUploadResponse(
        success=True,
        evidence_id=record.evidence_id,
        original_filename=record.original_filename,
        file_extension=record.file_extension,
        evidence_category=EvidenceCategory(record.evidence_category),
        detected_mime_type=record.detected_mime_type,
        file_size=record.file_size,
        uploaded_at=record.uploaded_at,
        case_reference=record.case_reference,
        description=record.description,
        status=record.status,
    )


@router.get(
    "/{evidence_id}",
    response_model=EvidenceDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve evidence details",
    description="Retrieves registered evidence metadata by its server-assigned Evidence ID.",
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Evidence record not found."},
    },
)
def get_evidence_details(
    evidence_id: str,
    db: Session = Depends(get_db),
    service: EvidenceService = Depends(get_evidence_service),
) -> EvidenceDetailResponse:
    """Return registered metadata for a single Evidence ID."""
    record = service.get_evidence_by_id(db=db, evidence_id=evidence_id)
    return EvidenceDetailResponse.model_validate(record)


@router.get(
    "",
    response_model=EvidenceListResponse,
    status_code=status.HTTP_200_OK,
    summary="List registered evidence",
    description=(
        "Returns paginated digital evidence records with optional filtering by "
        "category or case reference and configurable upload date ordering."
    ),
)
def list_evidence(
    limit: int = Query(default=20, ge=1, le=100, description="Page size (1-100)."),
    offset: int = Query(default=0, ge=0, description="Number of records to skip."),
    category: EvidenceCategory | None = Query(
        default=None, description="Filter by evidence category."
    ),
    case_reference: str | None = Query(
        default=None, max_length=128, description="Filter by case reference."
    ),
    sort_order: SortOrder = Query(
        default=SortOrder.DESC, description="Order by upload timestamp (asc or desc)."
    ),
    db: Session = Depends(get_db),
    service: EvidenceService = Depends(get_evidence_service),
) -> EvidenceListResponse:
    """List registered evidence records with pagination and filtering."""
    items, total = service.list_evidence(
        db=db,
        limit=limit,
        offset=offset,
        category=category,
        case_reference=case_reference,
        sort_order=sort_order,
    )
    return EvidenceListResponse(
        items=[EvidenceDetailResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
