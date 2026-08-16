import os
from pathlib import Path

from dotenv import load_dotenv
from databases import Database
from sqlalchemy import (
    MetaData,
    Table,
    Column,
    String,
    Integer,
    DateTime,
    JSON,
    Text,
    Boolean,
    Index,
)
from sqlalchemy import create_engine
from sqlalchemy.sql import func


# Load repo-local environment values for direct script execution and local dev.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

DATABASE_URL = os.environ.get("DATABASE_URL") or "sqlite:///./trustdesk.db"

# databases.Database for async queries
database = Database(DATABASE_URL)

# SQLAlchemy table metadata for schema creation
metadata = MetaData()

customers = Table(
    "customers",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("customer_id", String, unique=True, index=True),
    Column("name", String),
    Column("contact_info", JSON, nullable=True),
    Column("created_at", DateTime, server_default=func.now()),
)

orders = Table(
    "orders",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("order_id", String, unique=True, index=True),
    Column("customer_id", String, index=True),
    Column("items", JSON, nullable=True),
    Column("created_at", DateTime, server_default=func.now()),
    Column("status", String, nullable=True),
)

tickets = Table(
    "tickets",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ticket_id", String, unique=True, index=True),
    Column("customer_id", String, index=True),
    Column("order_id", String, index=True, nullable=True),
    Column("channel", String, nullable=True),
    Column("subject", String, nullable=True),
    Column("body", Text, nullable=True),
    Column("created_at", DateTime, nullable=True),
    Column("metadata", JSON, nullable=True),
)

documents = Table(
    "documents",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("doc_id", String, unique=True, index=True),
    Column("title", String, nullable=True),
    Column("content", Text, nullable=True),
    Column("source_path", String, nullable=True),
    Column("ingest_date", DateTime, server_default=func.now()),
    Column("metadata", JSON, nullable=True),
)

chunks = Table(
    "chunks",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("chunk_id", String, unique=True, index=True),
    Column("doc_id", String, index=True),
    Column("text", Text, nullable=False),
    Column("created_at", DateTime, server_default=func.now()),
)

drafts = Table(
    "drafts",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("draft_id", String, unique=True, index=True),
    Column("ticket_id", String, index=True),
    Column("body", Text, nullable=True),
    Column("citations", JSON, nullable=True),
    Column("recommended_actions", JSON, nullable=True),
    Column("run_id", String, nullable=True),
    Column("created_at", DateTime, server_default=func.now()),
)

tool_actions = Table(
    "tool_actions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("action_id", String, unique=True, index=True),
    Column("ticket_id", String, index=True),
    Column("tool_name", String),
    Column("payload", JSON),
    Column("idempotency_key", String, index=True),
    Column("risk_level", String, nullable=True),
    Column("requires_human_approval", Boolean, nullable=True),
    Column("status", String, default="pending"),
    Column("created_at", DateTime, server_default=func.now()),
    Column("executed_at", DateTime, nullable=True),
    Column("approver", String, nullable=True),
    Column("execution_result", JSON, nullable=True),
)

Index("ux_tool_actions_tool_name_idempotency_key", tool_actions.c.tool_name, tool_actions.c.idempotency_key, unique=True)

approvals = Table(
    "approvals",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("approval_id", String, unique=True, index=True),
    Column("action_id", String, unique=True, index=True),
    Column("reviewer_id", String, nullable=False),
    Column("decision", String, nullable=False),
    Column("reason", Text, nullable=True),
    Column("created_at", DateTime, server_default=func.now()),
)

traces = Table(
    "traces",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String, unique=True, index=True),
    Column("ticket_id", String, index=True),
    Column("run_type", String),
    Column("model", String, nullable=True),
    Column("retrieved_doc_ids", JSON, nullable=True),
    Column("guardrail_result", String, nullable=True),
    Column("recommended_actions", JSON, nullable=True),
    Column("requested_actions", JSON, nullable=True),
    Column("final_status", String, nullable=True),
    Column("timestamp", DateTime, server_default=func.now()),
    Column("notes", JSON, nullable=True),
)

eval_runs = Table(
    "eval_runs",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("eval_run_id", String, unique=True, index=True),
    Column("status", String, nullable=False, default="completed"),
    Column("parameters", JSON, nullable=True),
    Column("summary", JSON, nullable=True),
    Column("case_results", JSON, nullable=True),
    Column("created_at", DateTime, server_default=func.now()),
)


def _sync_database_url() -> str:
    sync_url = DATABASE_URL
    if sync_url.startswith("postgresql+asyncpg"):
        sync_url = sync_url.replace("postgresql+asyncpg", "postgresql+psycopg")
    return sync_url


def _ensure_tool_action_schema(engine) -> None:
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "tool_actions" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("tool_actions")}
    if "execution_result" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE tool_actions ADD COLUMN execution_result JSON"))


def _ensure_trace_schema(engine) -> None:
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "traces" not in inspector.get_table_names():
        return

    columns = {column["name"] for column in inspector.get_columns("traces")}
    with engine.begin() as connection:
        if "requested_actions" not in columns:
            connection.execute(text("ALTER TABLE traces ADD COLUMN requested_actions JSON"))
        if "final_status" not in columns:
            connection.execute(text("ALTER TABLE traces ADD COLUMN final_status VARCHAR"))


def create_tables():
    """Create tables using SQLAlchemy sync engine. This is a convenience for Phase 1.
    For production use Alembic migrations instead.
    """
    engine = create_engine(_sync_database_url(), echo=False)
    metadata.create_all(engine)
    _ensure_tool_action_schema(engine)
    _ensure_trace_schema(engine)
