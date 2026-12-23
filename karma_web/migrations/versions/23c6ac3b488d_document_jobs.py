"""Persist document jobs and import queued or interrupted documents."""

import sqlalchemy as sa
from alembic import op

revision = "23c6ac3b488d"
down_revision = "1419ea5596ec"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_jobs",
        sa.Column("document_id", sa.Integer(), sa.ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("running", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("rerun", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute("INSERT INTO document_jobs (document_id) SELECT id FROM documents WHERE status IN ('queued', 'processing')")
    op.execute("UPDATE documents SET status = 'queued' WHERE status = 'processing'")


def downgrade() -> None:
    op.execute("UPDATE documents SET status = 'queued' WHERE id IN (SELECT document_id FROM document_jobs)")
    op.drop_table("document_jobs")
