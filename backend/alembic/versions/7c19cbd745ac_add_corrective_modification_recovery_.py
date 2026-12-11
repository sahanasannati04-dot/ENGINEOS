
"""add corrective modification recovery linkage

Revision ID: 7c19cbd745ac
Revises: 29164695c14d
Create Date: 2026-11-27 00:55:55.240731
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7c19cbd745ac"

down_revision: Union[
    str, Sequence[str], None
] = "29164695c14d"

branch_labels: Union[
    str, Sequence[str], None
] = None

depends_on: Union[
    str, Sequence[str], None
] = None


def upgrade() -> None:

    op.add_column(
        "code_modifications",
        sa.Column(
            "parent_modification_id",
            sa.Integer(),
            nullable=True,
        ),
    )

    op.add_column(
        "code_modifications",
        sa.Column(
            "recovery_attempt",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )

    op.create_unique_constraint(
        "uq_code_modifications_parent_id",
        "code_modifications",
        ["parent_modification_id"],
    )

    op.create_foreign_key(
        "fk_code_modifications_parent_id",
        "code_modifications",
        "code_modifications",
        ["parent_modification_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:

    op.drop_constraint(
        "fk_code_modifications_parent_id",
        "code_modifications",
        type_="foreignkey",
    )

    op.drop_constraint(
        "uq_code_modifications_parent_id",
        "code_modifications",
        type_="unique",
    )

    op.drop_column(
        "code_modifications",
        "recovery_attempt",
    )

    op.drop_column(
        "code_modifications",
        "parent_modification_id",
    )
