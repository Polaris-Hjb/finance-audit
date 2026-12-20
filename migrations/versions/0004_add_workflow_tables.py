"""add workflow status, review tasks and workflow logs

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-21 03:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column("workflow_status", sa.String(length=32), nullable=False, server_default="uploaded"),
    )
    op.add_column("documents", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f("ix_documents_workflow_status"), "documents", ["workflow_status"], unique=False)

    # 按已有解析、抽取状态回填历史单据的工作流状态；历史审核记录不补建复核待办
    op.execute(sa.text("UPDATE documents SET workflow_status = 'parse_failed' WHERE status = 'parse_failed'"))
    op.execute(
        sa.text(
            "UPDATE documents SET workflow_status = 'extraction_failed' "
            "WHERE status != 'parse_failed' AND extraction_status = 'failed'"
        )
    )
    op.execute(
        sa.text(
            "UPDATE documents SET workflow_status = 'extracted' "
            "WHERE status != 'parse_failed' AND extraction_status = 'succeeded'"
        )
    )
    op.execute(
        sa.text(
            "UPDATE documents SET workflow_status = 'parsed' "
            "WHERE status = 'parsed' AND (extraction_status IS NULL OR extraction_status = '')"
        )
    )

    op.create_table(
        "manual_review_tasks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("audit_result_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("reviewer", sa.String(length=100), nullable=True),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["audit_result_id"], ["audit_results.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_manual_review_tasks_document_id"), "manual_review_tasks", ["document_id"], unique=False)
    op.create_index(op.f("ix_manual_review_tasks_status"), "manual_review_tasks", ["status"], unique=False)

    op.create_table(
        "workflow_logs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=True),
        sa.Column("to_status", sa.String(length=32), nullable=True),
        sa.Column("operator", sa.String(length=100), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_workflow_logs_document_id"), "workflow_logs", ["document_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_workflow_logs_document_id"), table_name="workflow_logs")
    op.drop_table("workflow_logs")
    op.drop_index(op.f("ix_manual_review_tasks_status"), table_name="manual_review_tasks")
    op.drop_index(op.f("ix_manual_review_tasks_document_id"), table_name="manual_review_tasks")
    op.drop_table("manual_review_tasks")
    op.drop_index(op.f("ix_documents_workflow_status"), table_name="documents")
    with op.batch_alter_table("documents") as batch_op:
        batch_op.drop_column("archived_at")
        batch_op.drop_column("workflow_status")
