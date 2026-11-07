"""product weight, manufactured date

Revision ID: 9f2c1a4b7d03
Revises: 27488c976d58
Create Date: 2026-11-07
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = '9f2c1a4b7d03'
down_revision = '27488c976d58'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('products', schema=None) as batch_op:
        batch_op.add_column(sa.Column('weight_g', sa.Integer(), nullable=False, server_default='0'))

    with op.batch_alter_table('branch_products', schema=None) as batch_op:
        batch_op.add_column(sa.Column('manufactured_date', sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('branch_products', schema=None) as batch_op:
        batch_op.drop_column('manufactured_date')

    with op.batch_alter_table('products', schema=None) as batch_op:
        batch_op.drop_column('weight_g')
