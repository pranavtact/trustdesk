"""phase 4 tool actions

Revision ID: 0002_phase4_tool_actions
Revises: 0001_initial
Create Date: 2026-08-13 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "0002_phase4_tool_actions"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tool_actions", sa.Column("risk_level", sa.String(), nullable=True))
    op.add_column("tool_actions", sa.Column("requires_human_approval", sa.Boolean(), nullable=True))
    op.create_index(
        "ux_tool_actions_tool_name_idempotency_key",
        "tool_actions",
        ["tool_name", "idempotency_key"],
        unique=True,
    )

    op.create_table(
        "approvals",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("approval_id", sa.String(), nullable=False, unique=True),
        sa.Column("action_id", sa.String(), nullable=False, unique=True),
        sa.Column("reviewer_id", sa.String(), nullable=False),
        sa.Column("decision", sa.String(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()")),
    )


def downgrade():
    op.drop_table("approvals")
    op.drop_index("ux_tool_actions_tool_name_idempotency_key", table_name="tool_actions")
    op.drop_column("tool_actions", "requires_human_approval")
    op.drop_column("tool_actions", "risk_level")
