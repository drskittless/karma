"""exam auto mark

Revision ID: 1419ea5596ec
Revises: 407a1f63ac24
Create Date: 2026-12-22 17:28:29.259986
"""
from alembic import op
import sqlalchemy as sa


revision = '1419ea5596ec'
down_revision = '407a1f63ac24'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("exams", sa.Column("auto_mark", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("exams") as batch_op:
        batch_op.drop_column("auto_mark")
