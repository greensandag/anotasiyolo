"""Dijalankan oleh app.db.migrate(), yang memberikan koneksinya."""

from alembic import context
from sqlmodel import SQLModel
from sqlmodel.sql.sqltypes import AutoString, UTCDateTime

from app import models  # noqa: F401  (mendaftarkan tabel)



def render_item(kind, item, _autogen_context):
    """Tulis tipe SQLAlchemy biasa agar migrasi lama tidak bergantung pada versi SQLModel."""
    if kind == "type" and isinstance(item, AutoString):
        return "sa.String()"
    if kind == "type" and isinstance(item, UTCDateTime):
        return "sa.DateTime()"
    return False


connection = context.config.attributes["connection"]
context.configure(
    connection=connection,
    target_metadata=SQLModel.metadata,
    render_as_batch=True,
    render_item=render_item,
)
with context.begin_transaction():
    context.run_migrations()
