"""persist maths attempts

Revision ID: 407a1f63ac24
Revises: b3c91d4e7a52
Create Date: 2026-12-22 17:12:13.911549
"""
from alembic import op
import sqlalchemy as sa


revision = '407a1f63ac24'
down_revision = 'b3c91d4e7a52'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('document_pages', schema=None) as batch_op:
        batch_op.add_column(sa.Column('maths_attempts', sa.Integer(), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('maths_incomplete', sa.Boolean(), server_default=sa.text('0'), nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('document_pages', schema=None) as batch_op:
        batch_op.drop_column('maths_incomplete')
        batch_op.drop_column('maths_attempts')
