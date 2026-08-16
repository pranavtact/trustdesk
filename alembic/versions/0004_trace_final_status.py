"""trace final_status and requested_actions

Revision ID: 0004_trace_final_status
Revises: 0003_phase5_evals
Create Date: 2026-08-16 00:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "0004_trace_final_status"
down_revision = "0003_phase5_evals"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("traces", sa.Column("requested_actions", sa.JSON(), nullable=True))
    op.add_column("traces", sa.Column("final_status", sa.String(), nullable=True))


def downgrade():
    op.drop_column("traces", "final_status")
    op.drop_column("traces", "requested_actions")
