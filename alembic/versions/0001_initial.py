"""initial

Revision ID: 0001_initial
Revises: 
Create Date: 2026-08-09 00:00:00.000000
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '0001_initial'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'customers',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('customer_id', sa.String(), nullable=True, unique=True),
        sa.Column('name', sa.String(), nullable=True),
        sa.Column('contact_info', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()')),
    )

    op.create_table(
        'orders',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('order_id', sa.String(), nullable=True, unique=True),
        sa.Column('customer_id', sa.String(), nullable=True, index=True),
        sa.Column('items', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()')),
        sa.Column('status', sa.String(), nullable=True),
    )

    op.create_table(
        'tickets',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('ticket_id', sa.String(), nullable=True, unique=True),
        sa.Column('customer_id', sa.String(), nullable=True, index=True),
        sa.Column('order_id', sa.String(), nullable=True, index=True),
        sa.Column('channel', sa.String(), nullable=True),
        sa.Column('subject', sa.String(), nullable=True),
        sa.Column('body', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('metadata', sa.JSON(), nullable=True),
    )

    op.create_table(
        'documents',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('doc_id', sa.String(), nullable=True, unique=True),
        sa.Column('title', sa.String(), nullable=True),
        sa.Column('content', sa.Text(), nullable=True),
        sa.Column('source_path', sa.String(), nullable=True),
        sa.Column('ingest_date', sa.DateTime(), server_default=sa.text('now()')),
        sa.Column('metadata', sa.JSON(), nullable=True),
    )

    op.create_table(
        'chunks',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('chunk_id', sa.String(), nullable=True, unique=True),
        sa.Column('doc_id', sa.String(), nullable=True, index=True),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()')),
    )

    op.create_table(
        'drafts',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('draft_id', sa.String(), nullable=True, unique=True),
        sa.Column('ticket_id', sa.String(), nullable=True, index=True),
        sa.Column('body', sa.Text(), nullable=True),
        sa.Column('citations', sa.JSON(), nullable=True),
        sa.Column('recommended_actions', sa.JSON(), nullable=True),
        sa.Column('run_id', sa.String(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()')),
    )

    op.create_table(
        'tool_actions',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('action_id', sa.String(), nullable=True, unique=True),
        sa.Column('ticket_id', sa.String(), nullable=True, index=True),
        sa.Column('tool_name', sa.String(), nullable=True),
        sa.Column('payload', sa.JSON(), nullable=True),
        sa.Column('idempotency_key', sa.String(), nullable=True, index=True),
        sa.Column('status', sa.String(), nullable=True, server_default='pending'),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()')),
        sa.Column('executed_at', sa.DateTime(), nullable=True),
        sa.Column('approver', sa.String(), nullable=True),
    )

    op.create_table(
        'traces',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('run_id', sa.String(), nullable=True, unique=True),
        sa.Column('ticket_id', sa.String(), nullable=True, index=True),
        sa.Column('run_type', sa.String(), nullable=True),
        sa.Column('model', sa.String(), nullable=True),
        sa.Column('retrieved_doc_ids', sa.JSON(), nullable=True),
        sa.Column('guardrail_result', sa.String(), nullable=True),
        sa.Column('recommended_actions', sa.JSON(), nullable=True),
        sa.Column('timestamp', sa.DateTime(), server_default=sa.text('now()')),
        sa.Column('notes', sa.JSON(), nullable=True),
    )


def downgrade():
    op.drop_table('traces')
    op.drop_table('tool_actions')
    op.drop_table('drafts')
    op.drop_table('chunks')
    op.drop_table('documents')
    op.drop_table('tickets')
    op.drop_table('orders')
    op.drop_table('customers')
