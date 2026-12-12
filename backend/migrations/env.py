"""Migrations run only through an explicitly supplied, already-open connection."""
from alembic import context

from app.extensions import db
from app import models  # noqa: F401 - register metadata for revision generation

connection = context.config.attributes.get("connection")
if connection is None:
    raise RuntimeError("Use schema_tool.py; a checked database connection is required.")

context.configure(
    connection=connection,
    target_metadata=db.metadata,
    render_as_batch=True,
    transactional_ddl=True,
    compare_type=True,
    compare_server_default=True,
)
with context.begin_transaction():
    context.run_migrations()
