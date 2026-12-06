"""add allow_split to sell_events

Revision ID: 0004_add_allow_split
Revises: 0003_add_discovery_radius_caps
Create Date: 2026-12-06
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0004_add_allow_split"
down_revision: Union[str, Sequence[str], None] = "0003_add_discovery_radius_caps"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "sell_events",
        sa.Column(
            "allow_split",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )


def downgrade() -> None:
    op.drop_column("sell_events", "allow_split")
