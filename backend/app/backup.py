"""Cadangan dan pemulihan.

Isi paket: keterangan.json, anotasiyolo.db, dan projects/. Video asli hanya ikut jika diminta,
karena ukurannya jauh lebih besar dari semua yang lain; frame yang sudah diekstrak selalu ikut.
"""

import json
import logging
import shutil
import sqlite3
import zipfile
from contextlib import closing
from datetime import datetime
from pathlib import Path, PurePosixPath
from tempfile import mkdtemp

from alembic.script import ScriptDirectory
from sqlalchemy import Engine

from . import __version__
from .config import Settings
from .db import _alembic_config, latest_revision, make_engine, migrate
from .jobs import Job, JobError

logger = logging.getLogger(__name__)
NOTE = "keterangan.json"
DB = "anotasiyolo.db"
KEEP_AUTOMATIC = 7


class BackupError(Exception):
    """Pesannya ditampilkan ke pengguna."""


def folder(settings: Settings) -> Path:
    return settings.data_dir / "cadangan"


def _copy_database(source: Path, target: Path) -> None:
    with closing(sqlite3.connect(source)) as old, closing(sqlite3.connect(target)) as new:
        old.backup(new)


def daily_copy(settings: Settings) -> None:
    """Salinan database sekali sehari. Ukurannya kecil dan melindungi dari salah hapus."""
    target_dir = folder(settings) / "otomatis"
    target = target_dir / f"{datetime.now():%Y-%m-%d}.db"
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            temporary = target.with_suffix(".tmp")
            temporary.unlink(missing_ok=True)
            _copy_database(settings.db_path, temporary)
            temporary.replace(target)
        for old in sorted(target_dir.glob("*.db"))[:-KEEP_AUTOMATIC]:
            old.unlink(missing_ok=True)
    except (OSError, sqlite3.Error):
        # Aplikasi tetap harus terbuka walau disk penuh.
        logger.exception("Salinan harian gagal")


def _files(settings: Settings, full: bool) -> list[Path]:
    root = settings.data_dir / "projects"
    chosen = []
    for path in sorted(root.rglob("*")):
        parts = path.relative_to(root).parts
        if not path.is_file() or path.suffix == ".tmp" or path.name == "export.zip":
            continue
        if any(part.startswith(("frames-", ".anotasiyolo-")) for part in parts):
            continue
        # Video yang belum diekstrak tetap ikut, karena belum ada frame penggantinya.
        if not full and path.stem == "video" and (path.parent / "frames").is_dir():
            continue
        chosen.append(path)
    return chosen


def sizes(settings: Settings) -> tuple[int, int]:
    database = settings.db_path.stat().st_size
    return tuple(
        database + sum(path.stat().st_size for path in _files(settings, full)) for full in (False, True))


def read_note(settings: Settings) -> dict:
    try:
        return json.loads((folder(settings) / "terakhir.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_note(settings: Settings, **changes) -> None:
    text = json.dumps({**read_note(settings), **changes})
    (folder(settings) / "terakhir.json").write_text(text, encoding="utf-8")


def make_backup(settings: Settings, full: bool, job: Job) -> str:
    target_dir = folder(settings)
    target_dir.mkdir(parents=True, exist_ok=True)
    paths = _files(settings, full)
    total = sum(path.stat().st_size for path in paths) or 1
    if total * 1.05 + 50_000_000 > shutil.disk_usage(target_dir).free:
        raise JobError("Ruang disk tidak cukup untuk membuat cadangan")
    now = datetime.now()
    name = f"anotasiyolo-cadangan-{now:%Y%m%d-%H%M%S}.zip"
    temporary, copy = target_dir / f"{name}.tmp", target_dir / "salinan.tmp"
    try:
        copy.unlink(missing_ok=True)
        _copy_database(settings.db_path, copy)
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_STORED, allowZip64=True) as archive:
            archive.writestr(NOTE, json.dumps({
                "aplikasi": __version__, "skema": latest_revision(), "dibuat": now.isoformat(),
                "lengkap": full}))
            archive.write(copy, DB, zipfile.ZIP_DEFLATED)
            done = 0
            for path in paths:
                archive.write(path, path.relative_to(settings.data_dir).as_posix())
                done += path.stat().st_size
                job.advance(done / total * 0.99)
        temporary.replace(target_dir / name)
    finally:
        temporary.unlink(missing_ok=True)
        copy.unlink(missing_ok=True)
    for old in target_dir.glob("anotasiyolo-cadangan-*.zip"):
        if old.name != name:
            old.unlink(missing_ok=True)
    write_note(settings, file=name, created=now.isoformat(), full=full)
    return name


def _check_database(path: Path) -> None:
    try:
        with closing(sqlite3.connect(path)) as connection:
            healthy = connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            connection.execute("SELECT count(*) FROM annotation")
    except (sqlite3.Error, TypeError) as error:
        raise BackupError("Database di cadangan ini rusak") from error
    if not healthy:
        raise BackupError("Database di cadangan ini rusak")
    known = {script.revision for script in ScriptDirectory.from_config(_alembic_config()).walk_revisions()}
    if revision not in known:
        raise BackupError("Cadangan ini dibuat oleh versi aplikasi yang lebih baru. Perbarui aplikasi dulu")


def unpack(settings: Settings, source) -> Path:
    """Ekstrak dan periksa paket cadangan ke folder sementara."""
    staging = Path(mkdtemp(prefix=".pulih-", dir=settings.data_dir))
    try:
        with zipfile.ZipFile(source) as archive:
            names = archive.namelist()
            if NOTE not in names or DB not in names:
                raise BackupError("File ini bukan cadangan AnotasiYOLO")
            for item in archive.infolist():
                parts = PurePosixPath(item.filename).parts
                if ".." in parts or "\\" in item.filename or ":" in item.filename or parts[:1] == ("/",):
                    raise BackupError("Cadangan ini berisi alamat file yang tidak wajar")
                if parts[0] not in (NOTE, DB, "projects"):
                    raise BackupError("File ini bukan cadangan AnotasiYOLO")
            if sum(item.file_size for item in archive.infolist()) * 1.05 > shutil.disk_usage(staging).free:
                raise BackupError("Ruang disk tidak cukup untuk memulihkan cadangan ini")
            archive.extractall(staging)
        _check_database(staging / DB)
        (staging / "projects").mkdir(exist_ok=True)
        return staging
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError) as error:
        shutil.rmtree(staging, ignore_errors=True)
        raise BackupError("File ini rusak atau bukan cadangan AnotasiYOLO") from error
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def automatic(settings: Settings, name: str) -> Path:
    """Siapkan salinan harian untuk dipulihkan. Gambar yang sekarang tetap dipakai."""
    source = folder(settings) / "otomatis" / f"{name}.db"
    if name not in automatic_names(settings):
        raise BackupError("Salinan harian tidak ditemukan")
    staging = Path(mkdtemp(prefix=".pulih-", dir=settings.data_dir))
    shutil.copyfile(source, staging / DB)
    try:
        _check_database(staging / DB)
    except BackupError:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return staging


def automatic_names(settings: Settings) -> list[str]:
    return sorted((path.stem for path in (folder(settings) / "otomatis").glob("*.db")), reverse=True)


def swap(settings: Settings, engine: Engine, staging: Path) -> Engine:
    """Ganti data sekarang dengan isi `staging`. Data sekarang dipindahkan, bukan dihapus."""
    engine.dispose()
    old = folder(settings) / f"sebelum-pulih-{datetime.now():%Y%m%d-%H%M%S-%f}"
    old.mkdir(parents=True)
    moved: list[tuple[Path, Path]] = []

    def move(source: Path, target: Path) -> None:
        source.rename(target)
        moved.append((source, target))

    fresh = None
    try:
        for name in (DB, f"{DB}-wal", f"{DB}-shm"):
            if (settings.data_dir / name).exists():
                move(settings.data_dir / name, old / name)
        if (staging / "projects").is_dir():
            if (settings.data_dir / "projects").exists():
                move(settings.data_dir / "projects", old / "projects")
            move(staging / "projects", settings.data_dir / "projects")
        move(staging / DB, settings.db_path)
        fresh = make_engine(settings.db_path)
        migrate(fresh, settings.db_path)
        return fresh
    except Exception as error:
        logger.exception("Pemulihan gagal")
        if fresh is not None:
            fresh.dispose()
        for source, target in reversed(moved):
            target.rename(source)
        raise BackupError("Pemulihan gagal. Data sebelumnya tidak berubah") from error
    finally:
        shutil.rmtree(staging, ignore_errors=True)
