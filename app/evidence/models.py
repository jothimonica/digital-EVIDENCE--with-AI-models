"""SQLAlchemy ORM model for registered digital evidence records."""

from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Evidence(Base):
    """Represents a validated digital evidence item registered in PostgreSQL."""

    __tablename__ = "evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    evidence_id: Mapped[str] = mapped_column(
        String(32), unique=True, nullable=False, index=True
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_extension: Mapped[str] = mapped_column(String(16), nullable=False)
    detected_mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    evidence_category: Mapped[str] = mapped_column(
        String(32), nullable=False, index=True
    )
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
        default=lambda: datetime.now(UTC),
    )
    case_reference: Mapped[str | None] = mapped_column(
        String(128), nullable=True, index=True
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    temporary_storage_ref: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
        default="UPLOADED_PENDING_PRESERVATION",
    )

    __table_args__ = (
        CheckConstraint("file_size > 0", name="file_size_positive"),
        CheckConstraint(
            "evidence_category IN ('IMAGE', 'VIDEO', 'AUDIO', 'DOCUMENT')",
            name="valid_evidence_category",
        ),
        Index("ix_evidence_category_uploaded_at", "evidence_category", "uploaded_at"),
        Index("ix_evidence_case_uploaded_at", "case_reference", "uploaded_at"),
    )
