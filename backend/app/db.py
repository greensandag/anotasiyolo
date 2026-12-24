"""Koneksi SQLite dan migrasi."""

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, event

from .config import BACKEND_DIR


def make_engine(db_path: Path) -> Engine:
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")

    @event.listens_for(engine, "connect")
    def _pragmas(connection, _record):
        # SQLite mengabaikan foreign key kecuali diaktifkan di setiap koneksi.
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=5000")

    return engine


def _alembic_config() -> Config:
    config = Config()
    # Alembic membaca '%' sebagai interpolasi; folder pengguna bisa saja memuatnya.
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations").replace("%", "%%"))
    return config


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def latest_revision() -> str | None:
    return ScriptDirectory.from_config(_alembic_config()).get_current_head()


def _backup(db_path: Path, revision: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = db_path.with_name(f"{db_path.stem}.{revision}.{stamp}.bak")
    # API backup SQLite ikut menyalin isi WAL; menyalin file .db saja tidak.
    with closing(sqlite3.connect(db_path)) as source, closing(sqlite3.connect(target)) as copy:
        source.backup(copy)
    return target


def migrate(engine: Engine, db_path: Path) -> None:
    """Perbarui skema ke revisi terbaru, dengan cadangan jika database sudah berisi."""
    current = current_revision(engine)
    if current == latest_revision():
        return
    if current is not None:
        _backup(db_path, current)
    config = _alembic_config()
    # Mengubah tabel di SQLite berarti membuat ulang tabelnya. Dengan foreign key aktif,
    # langkah hapus tabel lama akan ikut menghapus baris anaknya (CASCADE).
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.commit()
        try:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            connection.commit()
            broken = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
            if broken:
                raise RuntimeError(f"Migrasi merusak relasi data: {broken[:5]}")
        finally:
            connection.rollback()
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
