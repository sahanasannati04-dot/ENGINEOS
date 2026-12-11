"""Add repository embedding checkpoints."""

from alembic import op
import sqlalchemy as sa


revision = "c92a781e4b09"
down_revision = "b41f28cd9e25"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "embedding_checkpoints",
        sa.Column(
            "repository_id",
            sa.Integer(),
            sa.ForeignKey(
                "repositories.id",
                ondelete="CASCADE",
            ),
            primary_key=True,
        ),
        sa.Column(
            "namespace",
            sa.String(255),
            primary_key=True,
        ),
        sa.Column(
            "content_hash",
            sa.String(64),
            primary_key=True,
        ),
        sa.Column(
            "embedding",
            sa.Text(),
            nullable=False,
        ),
    )


def downgrade():
    op.drop_table("embedding_checkpoints")
