"""Impor gambar dan dataset YOLO ke sebuah proyek."""

import shutil
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from pydantic import BaseModel, computed_field
from sqlmodel import Session, func, select

from . import yolo
from .config import Settings
from .guide import plot_from_name
from .images import EXTENSIONS, ImageRejected, prepare
from .models import Annotation, Image, ImageStatus, LabelClass, Project

MAX_LISTED = 200
PALETTE = [
    "#e6550d", "#1f78b4", "#33a02c", "#c51b8a", "#e0a800", "#17a2a2",
    "#7b4fc9", "#d62728", "#6b8e23", "#0b5fff", "#ff7fa8", "#8c564b",
]


class Problem(BaseModel):
    file: str
    line: int | None = None
    message: str


class ImportReport(BaseModel):
    added: int = 0
    labeled: int = 0
    rotated: int = 0
    duplicates: int = 0
    missing_labels: int = 0
    orphan_labels: int = 0
    clipped: int = 0
    classes_added: list[str] = []
    problem_count: int = 0
    problems: list[Problem] = []

    @computed_field
    @property
    def problems_hidden(self) -> int:
        return self.problem_count - len(self.problems)

    def problem(self, file: str, message: str, line: int | None = None) -> None:
        self.problem_count += 1
        if len(self.problems) < MAX_LISTED:
            self.problems.append(Problem(file=file, line=line, message=message))


def next_color(position: int) -> str:
    return PALETTE[position % len(PALETTE)]


def is_image(name: str) -> bool:
    path = PurePosixPath(name)
    hidden = any(
        (part.startswith(".") and part not in (".", "..")) or part == "__MACOSX" for part in path.parts
    )
    return path.suffix.lower() in EXTENSIONS and not hidden


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(content)
    temporary.replace(path)


def add_image(
    session: Session, settings: Settings, project: Project, name: str, content: bytes,
    report: ImportReport, source_split: str | None = None,
) -> tuple[Image | None, bool]:
    """Simpan satu gambar. Mengembalikan (gambar, baru?); None jika ditolak."""
    try:
        prepared = prepare(content)
    except ImageRejected as error:
        report.problem(name, str(error))
        return None, False
    existing = session.exec(
        select(Image).where(Image.project_id == project.id, Image.sha256 == prepared.sha256)
    ).first()
    if existing:
        report.duplicates += 1
        return existing, False
    folder = settings.project_dir(project.id)
    stored = folder / "images" / f"{prepared.sha256}{prepared.suffix}"
    _write(stored, prepared.content)
    _write(folder / "thumbs" / f"{prepared.sha256}.jpg", prepared.thumbnail)
    image = Image(
        project_id=project.id,
        file_name=PurePosixPath(name.replace("\\", "/")).name,
        stored_path=stored.relative_to(settings.data_dir).as_posix(),
        sha256=prepared.sha256,
        width=prepared.width,
        height=prepared.height,
        source_split=source_split,
        split_group=plot_from_name(name) if project.guide else None,
        brightness=prepared.quality.brightness,
        blur=prepared.quality.blur,
    )
    session.add(image)
    session.flush()
    report.added += 1
    report.rotated += prepared.rotated
    return image, True


@contextmanager
def open_zip(source) -> Iterator[zipfile.ZipFile]:
    try:
        with zipfile.ZipFile(source) as archive:
            yield archive
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as error:
        raise yolo.DatasetError("File ZIP rusak atau dikunci kata sandi") from error


def import_zip_images(
    session: Session, settings: Settings, project: Project, source, report: ImportReport
) -> None:
    with open_zip(source) as archive:
        names = [item for item in archive.infolist() if not item.is_dir() and is_image(item.filename)]
        if not names:
            report.problem(getattr(archive, "filename", None) or "ZIP", "Tidak ada gambar di dalam ZIP")
        for item in names:
            add_image(session, settings, project, item.filename, archive.read(item), report)
            session.commit()


@contextmanager
def extracted(source, settings: Settings) -> Iterator[Path]:
    """Ekstrak ZIP ke folder sementara. extractall membuang '..' dan path absolut."""
    with open_zip(source) as archive, TemporaryDirectory(dir=settings.data_dir) as folder:
        needed = sum(item.file_size for item in archive.infolist())
        if needed > shutil.disk_usage(folder).free:
            raise yolo.DatasetError("Ruang disk tidak cukup untuk mengekstrak ZIP")
        archive.extractall(folder)
        yield Path(folder)


def _match_classes(
    session: Session, project: Project, names: list[str], report: ImportReport
) -> list[int]:
    existing = {
        label.name: label.id
        for label in session.exec(select(LabelClass).where(LabelClass.project_id == project.id))
    }
    for name in names:
        if name not in existing:
            position = len(existing)
            label = LabelClass(
                project_id=project.id, name=name, color=next_color(position), position=position
            )
            session.add(label)
            session.flush()
            existing[name] = label.id
            report.classes_added.append(name)
    return [existing[name] for name in names]


def _read_labels(path: Path, shown: str, image: Image, class_ids: list[int], report: ImportReport):
    """Mengembalikan (anotasi, semua baris sah?)."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except UnicodeDecodeError:
        report.problem(shown, "Bukan file teks UTF-8")
        return [], False
    annotations, clean, seen = [], True, set()
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            index, x, y, w, h = yolo.parse_line(line, len(class_ids))
        except ValueError as error:
            report.problem(shown, str(error), number)
            clean = False
            continue
        if (index, x, y, w, h) in seen:
            report.problem(shown, "Baris kembar dilewati", number)
            continue
        seen.add((index, x, y, w, h))
        box = yolo.to_pixels(x, y, w, h, image.width, image.height)
        if box is None:
            report.problem(shown, "Box berada di luar gambar", number)
            clean = False
            continue
        # Selisih di bawah 0,01% hanya pembulatan 6 desimal, bukan box yang keluar gambar.
        if max(abs(box[2] / image.width - w), abs(box[3] / image.height - h)) > 1e-4:
            report.clipped += 1
        annotations.append(
            Annotation(
                image_id=image.id,
                class_id=class_ids[index],
                geometry=dict(zip("xywh", box, strict=True)),
            )
        )
    return annotations, clean


def import_dataset(
    session: Session, settings: Settings, project: Project, folder: Path
) -> ImportReport:
    report = ImportReport()
    yaml_path = yolo.find_yaml(folder)
    root = yaml_path.parent
    names = yolo.read_names(yaml_path)
    images = sorted(
        path for path in root.rglob("*")
        if path.is_file() and is_image(path.relative_to(root).as_posix())
    )
    if not images:
        # Roboflow dan beberapa alat lain menaruh data.yaml di samping folder gambar.
        raise yolo.DatasetError("Tidak ada gambar di folder yang memuat data.yaml")
    class_ids = _match_classes(session, project, names, report)
    session.commit()

    expected = set()
    for path in images:
        shown = path.relative_to(root).as_posix()
        label_path = yolo.label_path_for(path, root)
        expected.add(label_path)
        image, created = add_image(
            session, settings, project, shown, path.read_bytes(), report, yolo.split_of(path, root)
        )
        if image is None:
            continue
        if not label_path.is_file():
            report.missing_labels += 1
            session.commit()
            continue
        # Gambar yang sudah ada hanya diberi label jika belum pernah disentuh,
        # supaya impor tidak menimpa pekerjaan pengguna.
        if created or image.status == ImageStatus.UNANNOTATED:
            shown_label = label_path.relative_to(root).as_posix()
            annotations, clean = _read_labels(label_path, shown_label, image, class_ids, report)
            session.add_all(annotations)
            if not clean:
                image.status = ImageStatus.NEEDS_REVIEW.value
            elif annotations:
                image.status = ImageStatus.DONE.value
            else:
                image.status = ImageStatus.NO_OBJECTS.value
            image.version += 1
            report.labeled += 1
        session.commit()

    texts = {path for path in root.rglob("*.txt") if "labels" in path.relative_to(root).parts}
    report.orphan_labels = len(texts - expected)
    return report


def class_count(session: Session, project_id: int) -> int:
    return session.exec(
        select(func.count()).select_from(LabelClass).where(LabelClass.project_id == project_id)
    ).one()
