"""Add max_radius_km and max_buyers columns to sell_events.

Revision ID: 0003_add_discovery_radius_caps
Revises: 0002_add_notes_columns
Create Date: 2026-12-05
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_add_discovery_radius_caps"
down_revision: Union[str, None] = "0002_add_notes_columns"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("sell_events", sa.Column("max_radius_km", sa.Integer(), nullable=True))
    op.add_column("sell_events", sa.Column("max_buyers", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("sell_events", "max_buyers")
    op.drop_column("sell_events", "max_radius_km")
