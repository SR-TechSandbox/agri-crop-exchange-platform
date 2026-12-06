"""Add optional notes columns to sell_events and orders.

Revision ID: 0002_add_notes_columns
Revises: 0001_initial_schema
Create Date: 2026-12-05
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_add_notes_columns"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("sell_events", sa.Column("notes", sa.Text(), nullable=True))
    op.add_column("orders", sa.Column("notes", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("orders", "notes")
    op.drop_column("sell_events", "notes")
