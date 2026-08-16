"""phase 5 eval runs

Revision ID: 0003_phase5_evals
Revises: 0002_phase4_tool_actions
Create Date: 2026-08-13 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "0003_phase5_evals"
down_revision = "0002_phase4_tool_actions"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "eval_runs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("eval_run_id", sa.String(), nullable=False, unique=True),
        sa.Column("status", sa.String(), nullable=False, server_default="completed"),
        sa.Column("parameters", sa.JSON(), nullable=True),
        sa.Column("summary", sa.JSON(), nullable=True),
        sa.Column("case_results", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.text("now()")),
    )


def downgrade():
    op.drop_table("eval_runs")
