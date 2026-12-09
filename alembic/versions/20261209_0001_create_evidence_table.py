"""Create evidence table for Phase 2 ingestion.

Revision ID: 20261209_0001
Revises:
Create Date: 2026-12-09
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261209_0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "evidence",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("evidence_id", sa.String(length=32), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("file_extension", sa.String(length=16), nullable=False),
        sa.Column("detected_mime_type", sa.String(length=128), nullable=False),
        sa.Column("evidence_category", sa.String(length=32), nullable=False),
        sa.Column("file_size", sa.BigInteger(), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("case_reference", sa.String(length=128), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("temporary_storage_ref", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.CheckConstraint(
            "evidence_category IN ('IMAGE', 'VIDEO', 'AUDIO', 'DOCUMENT')",
            name=op.f("ck_evidence_valid_evidence_category"),
        ),
        sa.CheckConstraint(
            "file_size > 0",
            name=op.f("ck_evidence_file_size_positive"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evidence")),
        sa.UniqueConstraint("evidence_id", name=op.f("uq_evidence_evidence_id")),
        sa.UniqueConstraint(
            "temporary_storage_ref", name=op.f("uq_evidence_temporary_storage_ref")
        ),
    )
    op.create_index(
        op.f("ix_evidence_case_reference"),
        "evidence",
        ["case_reference"],
        unique=False,
    )
    op.create_index(
        "ix_evidence_case_uploaded_at",
        "evidence",
        ["case_reference", "uploaded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evidence_evidence_category"),
        "evidence",
        ["evidence_category"],
        unique=False,
    )
    op.create_index(
        "ix_evidence_category_uploaded_at",
        "evidence",
        ["evidence_category", "uploaded_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evidence_evidence_id"),
        "evidence",
        ["evidence_id"],
        unique=True,
    )
    op.create_index(
        op.f("ix_evidence_status"),
        "evidence",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evidence_uploaded_at"),
        "evidence",
        ["uploaded_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_evidence_uploaded_at"), table_name="evidence")
    op.drop_index(op.f("ix_evidence_status"), table_name="evidence")
    op.drop_index(op.f("ix_evidence_evidence_id"), table_name="evidence")
    op.drop_index("ix_evidence_category_uploaded_at", table_name="evidence")
    op.drop_index(op.f("ix_evidence_evidence_category"), table_name="evidence")
    op.drop_index("ix_evidence_case_uploaded_at", table_name="evidence")
    op.drop_index(op.f("ix_evidence_case_reference"), table_name="evidence")
    op.drop_table("evidence")
