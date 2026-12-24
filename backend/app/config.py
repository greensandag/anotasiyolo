"""Lokasi file aplikasi."""

import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT_DIR = BACKEND_DIR.parent


def _default_data_dir() -> Path:
    return Path(os.environ.get("ANOTASIYOLO_DATA_DIR") or ROOT_DIR / "data").expanduser().resolve()


def _public_hosts() -> tuple[str, ...]:
    return tuple(h.strip() for h in os.environ.get("ANOTASIYOLO_HOSTS", "").split(",") if h.strip())


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=_default_data_dir)
    frontend_dist: Path = ROOT_DIR / "frontend" / "dist"
    # Hanya untuk server yang dibuka dari luar. Tanpa keduanya, aplikasi hanya melayani komputer ini.
    public_hosts: tuple[str, ...] = field(default_factory=_public_hosts)
    password: str = field(default_factory=lambda: os.environ.get("ANOTASIYOLO_PASSWORD", ""), repr=False)

    def __post_init__(self):
        if self.public_hosts and len(self.password) < 12:
            raise ValueError("ANOTASIYOLO_HOSTS membutuhkan ANOTASIYOLO_PASSWORD minimal 12 karakter")

    @property
    def db_path(self) -> Path:
        return self.data_dir / "anotasiyolo.db"

    def project_dir(self, project_id: int) -> Path:
        return self.data_dir / "projects" / str(project_id)
