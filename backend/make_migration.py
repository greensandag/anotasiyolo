"""Buat file migrasi dari perubahan di app/models.py.

Pakai: python make_migration.py "pesan singkat"
"""

import sys
import tempfile
from pathlib import Path

from alembic import command

from app.db import _alembic_config, make_engine, migrate

if len(sys.argv) != 2:
    sys.exit(__doc__)

with tempfile.TemporaryDirectory() as folder:
    db_path = Path(folder) / "schema.db"
    engine = make_engine(db_path)
    if any((Path(__file__).parent / "migrations" / "versions").glob("*.py")):
        migrate(engine, db_path)
    config = _alembic_config()
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.revision(config, message=sys.argv[1], autogenerate=True)
    engine.dispose()
