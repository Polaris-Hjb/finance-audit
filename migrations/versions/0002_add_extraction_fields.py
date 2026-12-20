"""add extraction fields to documents

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-21 01:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("extraction_status", sa.String(length=32), nullable=True))
    op.add_column("documents", sa.Column("extracted_fields", sa.JSON(), nullable=True))
    op.add_column("documents", sa.Column("extraction_confidence", sa.Float(), nullable=True))
    op.add_column("documents", sa.Column("extraction_error", sa.Text(), nullable=True))
    op.add_column("documents", sa.Column("extraction_meta", sa.JSON(), nullable=True))
    op.create_index(op.f("ix_documents_extraction_status"), "documents", ["extraction_status"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("documents") as batch_op:
        batch_op.drop_index(op.f("ix_documents_extraction_status"))
        batch_op.drop_column("extraction_meta")
        batch_op.drop_column("extraction_error")
        batch_op.drop_column("extraction_confidence")
        batch_op.drop_column("extracted_fields")
        batch_op.drop_column("extraction_status")
