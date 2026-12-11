"""add is new file to code modifications

Revision ID: 6d3942e45369
Revises: 38e281dd583c
Create Date: 2026-11-22 14:09:00.905965

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "6d3942e45369"
down_revision: Union[str, Sequence[str], None] = "38e281dd583c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    op.add_column(
        "code_modifications",
        sa.Column(
            "is_new_file",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )

    op.alter_column(
        "code_modifications",
        "is_new_file",
        server_default=None,
    )


def downgrade() -> None:
    """Downgrade schema."""

    op.drop_column(
        "code_modifications",
        "is_new_file",
    )