"""drop legacy gate4 table

Revision ID: b3c91d4e7a52
Revises: a27e0fe7a251
Create Date: 2026-12-21 18:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = 'b3c91d4e7a52'
down_revision = 'a27e0fe7a251'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The global Gate 4 switch was removed in D27; AI suggestions are per exam (exams.ai_suggestions).
    op.drop_table('gate4')


def downgrade() -> None:
    op.create_table('gate4',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('written_authorisation_ref', sa.String(length=256), nullable=False),
    sa.Column('authorised_by', sa.String(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_by', sa.String(length=64), nullable=True),
    sa.Column('revoked_reason', sa.String(length=500), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
