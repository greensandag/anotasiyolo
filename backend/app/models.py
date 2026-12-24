"""Tabel database. Penjelasan tiap kolom ada di docs/DATABASE.md."""

from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import JSON, CheckConstraint, Column, ForeignKey, Index, Integer, UniqueConstraint
from sqlmodel import Field, SQLModel

from .quality import DEFAULT_BLUR_ABOVE, DEFAULT_DARK_BELOW


class Task(StrEnum):
    DETECT = "detect"
    SEGMENT = "segment"
    SEMANTIC = "semantic"
    POSE = "pose"
    OBB = "obb"
    CLASSIFY = "classify"


class ImageStatus(StrEnum):
    UNANNOTATED = "unannotated"
    IN_PROGRESS = "in_progress"
    NEEDS_REVIEW = "needs_review"
    DONE = "done"
    NO_OBJECTS = "no_objects"


def _one_of(column: str, values: type[StrEnum]) -> str:
    return f"{column} IN ({', '.join(repr(v.value) for v in values)})"


def _now() -> datetime:
    return datetime.now(UTC)


def _fk(target: str, ondelete: str) -> Column:
    return Column(Integer, ForeignKey(target, ondelete=ondelete), nullable=False, index=True)


class Project(SQLModel, table=True):
    __tablename__ = "project"
    __table_args__ = (CheckConstraint(_one_of("task", Task), name="ck_project_task"),)

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(unique=True)
    task: str
    # Batas kondisi gambar: gelap jika kecerahannya di bawah, kabur jika blurnya di atas.
    dark_below: float = Field(
        default=DEFAULT_DARK_BELOW, sa_column_kwargs={"server_default": str(DEFAULT_DARK_BELOW)})
    blur_above: float = Field(
        default=DEFAULT_BLUR_ABOVE, sa_column_kwargs={"server_default": str(DEFAULT_BLUR_ABOVE)})
    # Pedoman pelabelan yang dipakai, lihat guide.py. Kosong berarti tanpa pedoman.
    guide: str | None = None
    # Box dengan sisi pendek di bawah ini otomatis ditandai ragu. 0 berarti tidak dipakai.
    min_side: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    # Split yang ditentukan pengguna per kelompok, misalnya {"L1_P03": "test"}.
    splits: dict | None = Field(default=None, sa_column=Column(JSON(none_as_null=True)))
    splits_locked: bool = Field(default=False, sa_column_kwargs={"server_default": "0"})
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class LabelClass(SQLModel, table=True):
    __tablename__ = "label_class"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_label_class_name"),
        CheckConstraint("position >= 0", name="ck_label_class_position"),
    )

    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(sa_column=_fk("project.id", "CASCADE"))
    name: str
    color: str
    position: int
    # Batas kelas ini, ditampilkan saat melabeli.
    description: str = Field(default="", sa_column_kwargs={"server_default": ""})


class Video(SQLModel, table=True):
    __tablename__ = "video"
    __table_args__ = (UniqueConstraint("project_id", "sha256", name="uq_video_sha256"),)

    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(sa_column=_fk("project.id", "CASCADE"))
    file_name: str
    stored_path: str
    sha256: str
    width: int
    height: int
    duration_ms: float
    source_fps: float
    # Perkiraan ukuran satu frame JPEG, untuk menghitung kebutuhan disk.
    frame_bytes: int
    # Frame per detik yang diekstrak. None berarti belum diekstrak.
    sample_fps: float | None = None
    split_group: str | None = None
    # Daftar [x, y, w, h] dalam piksel, berlaku untuk semua frame. Misalnya badan drone.
    ignore_areas: list | None = Field(default=None, sa_column=Column(JSON(none_as_null=True)))
    # Direkam pada ketinggian lain, khusus untuk menguji ketahanan model. Tidak pernah masuk train.
    robustness: bool = Field(default=False, sa_column_kwargs={"server_default": "0"})
    # Catatan lapangan, lihat VideoNotes di guide.py. Kosong berarti belum diisi.
    notes: dict | None = Field(default=None, sa_column=Column(JSON(none_as_null=True)))
    # Frame dipilih otomatis supaya tidak kembar, bukan diambil dengan jarak tetap.
    picked: bool = Field(default=False, sa_column_kwargs={"server_default": "0"})
    created_at: datetime = Field(default_factory=_now)


class Image(SQLModel, table=True):
    __tablename__ = "image"
    __table_args__ = (
        UniqueConstraint("project_id", "sha256", name="uq_image_sha256"),
        CheckConstraint(_one_of("status", ImageStatus), name="ck_image_status"),
        CheckConstraint("width > 0 AND height > 0", name="ck_image_size"),
        Index("ix_image_project_status", "project_id", "status"),
    )

    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(sa_column=_fk("project.id", "CASCADE"))
    file_name: str
    stored_path: str
    sha256: str
    width: int
    height: int
    status: str = ImageStatus.UNANNOTATED.value
    # Naik setiap kali anotasi disimpan, supaya dua tab tidak saling menimpa.
    version: int = Field(default=0, sa_column_kwargs={"server_default": "0"})
    # Split dari dataset YOLO yang diimpor: train, val, atau test.
    source_split: str | None = None
    # Gambar dengan kelompok yang sama selalu berada di split yang sama.
    split_group: str | None = None
    # Lihat quality.py. Kosong untuk gambar yang diimpor sebelum versi 0.4.
    brightness: float | None = None
    blur: float | None = None
    # Area abaikan untuk foto; frame video memakai milik videonya.
    ignore_areas: list | None = Field(default=None, sa_column=Column(JSON(none_as_null=True)))
    # Mode sisir: {"size": lebar petak, "done": [nomor petak yang sudah diperiksa]}.
    scan: dict | None = Field(default=None, sa_column=Column(JSON(none_as_null=True)))
    # Hanya untuk frame video.
    video_id: int | None = Field(
        default=None,
        sa_column=Column(Integer, ForeignKey("video.id", ondelete="CASCADE"), index=True),
    )
    frame_number: int | None = None
    timestamp_ms: float | None = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class Annotation(SQLModel, table=True):
    __tablename__ = "annotation"

    id: int | None = Field(default=None, primary_key=True)
    image_id: int = Field(sa_column=_fk("image.id", "CASCADE"))
    # RESTRICT: kelas yang masih dipakai tidak boleh terhapus diam-diam bersama labelnya.
    class_id: int = Field(sa_column=_fk("label_class.id", "RESTRICT"))
    geometry: dict = Field(sa_column=Column(JSON, nullable=False))
    # Objek yang sama di beberapa frame video memakai nomor track yang sama.
    track: int | None = Field(default=None, index=True)
    # False berarti hasil interpolasi, yang dihitung ulang setiap kali keyframe berubah.
    is_keyframe: bool = Field(default=True, sa_column_kwargs={"server_default": "1"})
    # Objek menghilang setelah keyframe ini, jadi jangan diinterpolasi ke keyframe berikutnya.
    ends: bool = Field(default=False, sa_column_kwargs={"server_default": "0"})
    # Tidak jelas kerusakan atau bukan. Ditutup saat ekspor, bukan dilabeli.
    uncertain: bool = Field(default=False, sa_column_kwargs={"server_default": "0"})
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class Relabel(SQLModel, table=True):
    """Satu gambar yang dilabeli ulang tanpa melihat label pertamanya."""

    __tablename__ = "relabel"
    __table_args__ = (UniqueConstraint("round", "image_id", name="uq_relabel_round_image"),)

    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(sa_column=_fk("project.id", "CASCADE"))
    image_id: int = Field(sa_column=_fk("image.id", "CASCADE"))
    round: int
    annotator: str
    # Label pertama disalin saat uji dibuat, supaya perbaikan sesudahnya tidak mengubah hasil uji.
    original: list = Field(sa_column=Column(JSON, nullable=False))
    boxes: list = Field(sa_column=Column(JSON, nullable=False))
    version: int = 0
    status: str = ImageStatus.UNANNOTATED.value
    created_at: datetime = Field(default_factory=_now)
