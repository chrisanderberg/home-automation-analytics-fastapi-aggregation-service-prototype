"""Create the canonical PostgreSQL aggregate schema."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260619_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create metadata, model partition, and packed aggregate tables."""

    op.create_table(
        "controls",
        sa.Column("control_id", sa.Text(), nullable=False),
        sa.Column("num_states", sa.Integer(), nullable=False),
        sa.Column("state_labels", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("control_id"),
    )
    op.create_table(
        "models",
        sa.Column("control_id", sa.Text(), nullable=False),
        sa.Column("model_id", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["control_id"], ["controls.control_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("control_id", "model_id"),
    )
    op.create_table(
        "aggregates",
        sa.Column("control_id", sa.Text(), nullable=False),
        sa.Column("model_id", sa.Text(), nullable=False),
        sa.Column("quarter_index", sa.Integer(), nullable=False),
        sa.Column("blob", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(["control_id"], ["controls.control_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["control_id", "model_id"],
            ["models.control_id", "models.model_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("control_id", "model_id", "quarter_index"),
    )


def downgrade() -> None:
    """Drop the canonical schema in reverse dependency order."""

    op.drop_table("aggregates")
    op.drop_table("models")
    op.drop_table("controls")
