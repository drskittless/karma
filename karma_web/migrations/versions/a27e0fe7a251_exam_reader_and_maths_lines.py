"""exam reader and maths lines

Revision ID: a27e0fe7a251
Revises: 4395aaeaa186
Create Date: 2026-12-21 12:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = 'a27e0fe7a251'
down_revision = '4395aaeaa186'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # "" = reader chosen from the subject (Exam.reader_kind); "text" | "maths" = admin override (D41)
    with op.batch_alter_table('exams', schema=None) as batch_op:
        batch_op.add_column(sa.Column('reader', sa.String(length=16), nullable=False, server_default=''))

    # maths reader output per page revision; NULL = not yet read (existing pages are read on reprocessing)
    with op.batch_alter_table('document_pages', schema=None) as batch_op:
        batch_op.add_column(sa.Column('maths_lines', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('document_pages', schema=None) as batch_op:
        batch_op.drop_column('maths_lines')

    with op.batch_alter_table('exams', schema=None) as batch_op:
        batch_op.drop_column('reader')
