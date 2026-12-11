"""Add conversation message metadata.

Revision ID: e25c7a19b042
Revises: c92a781e4b09
"""

from alembic import op
import sqlalchemy as sa


revision = "e25c7a19b042"
down_revision = "c92a781e4b09"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "conversation_messages",
        sa.Column("tool_steps", sa.JSON(), nullable=True),
    )

    op.add_column(
        "conversation_messages",
        sa.Column("sources", sa.JSON(), nullable=True),
    )


def downgrade():
    op.drop_column("conversation_messages", "sources")
    op.drop_column("conversation_messages", "tool_steps")
