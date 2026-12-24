"""Endpoint /api."""

import csv
import hashlib
import io
import random
import re
import shutil
import signal
import threading
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from PIL import Image as Pillow
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import delete, update
from sqlmodel import Session, func, select

from . import backup
from .agreement import MATCH_IOU, compare, summarize
from .assist import MAX_SPOTS, MIN_SCORE, Spot, carry, find_spots, load_pixels, with_rim
from .config import Settings
from .exporter import ExportOptions, export_dataset, select_images
from .guide import (
    PRACTICE, PRACTICE_IMAGES, PRACTICE_NAME, Plan, VideoNotes, apply_guide, clean_group,
    intent_from_name, plot_from_name, read_plan, small_boxes,
)
from .images import as_gray, browser_copy
from .importer import (
    ImportReport, add_image, class_count, extracted, import_dataset, import_zip_images, is_image,
    next_color,
)
from .jobs import Job, JobError, Jobs
from .models import Annotation, Image, ImageStatus, LabelClass, Project, Relabel, Video
from .quality import CONDITIONS, condition, mask_of, measure, measure_box
from .tiling import scan_complete
from .tracks import (
    delete_track, end_track, follow, leave_gap, merge_tracks, rebuild, set_class, settle_status,
    split_track, timeline,
)
from .videos import EXTENSIONS as VIDEO_EXTENSIONS
from .videos import VideoRejected, extract, frames_from, probe, video_dir
from .yolo import DatasetError, clip_box

router = APIRouter(prefix="/api")

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Color = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]
FINISHED = (ImageStatus.DONE.value, ImageStatus.NO_OBJECTS.value)
IMMUTABLE = {"Cache-Control": "private, max-age=31536000, immutable"}


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_session(request: Request):
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        yield session


SettingsDep = Annotated[Settings, Depends(get_settings)]
SessionDep = Annotated[Session, Depends(get_session)]


def find(session: Session, model, row_id: int, label: str):
    row = session.get(model, row_id)
    if row is None:
        raise HTTPException(404, f"{label} tidak ditemukan")
    return row


def get_project(project_id: int, session: SessionDep) -> Project:
    return find(session, Project, project_id, "Proyek")


ProjectDep = Annotated[Project, Depends(get_project)]


def get_jobs(request: Request) -> Jobs:
    return request.app.state.jobs


JobsDep = Annotated[Jobs, Depends(get_jobs)]


# --- Proyek ---


class ClassOut(BaseModel):
    id: int
    name: str
    color: str
    position: int
    description: str
    objects: int


class ProjectOut(BaseModel):
    id: int
    name: str
    task: str
    images: int
    videos: int
    objects: int
    status_counts: dict[str, int]
    has_source_split: bool
    dark_below: float
    blur_above: float
    unmeasured: int
    guide: str | None
    min_side: int
    splits_locked: bool
    # Gambar pertama yang belum selesai, untuk melanjutkan pekerjaan.
    next_image: int | None
    classes: list[ClassOut]


class ProjectCreate(BaseModel):
    name: Name
    # Task lain dibuka di Tahap 2.
    task: Literal["detect"] = "detect"
    guide: Literal["jagung"] | None = None


class ProjectUpdate(BaseModel):
    name: Name | None = None
    dark_below: float | None = Field(default=None, ge=0, le=255)
    blur_above: float | None = Field(default=None, ge=0, le=1)
    min_side: int | None = Field(default=None, ge=0, le=500)


def project_out(session: Session, project: Project) -> ProjectOut:
    counts = dict(session.exec(
        select(Image.status, func.count()).where(Image.project_id == project.id).group_by(Image.status)
    ).all())
    objects = dict(session.exec(
        select(Annotation.class_id, func.count()).join(LabelClass)
        .where(LabelClass.project_id == project.id).group_by(Annotation.class_id)
    ).all())
    classes = session.exec(
        select(LabelClass).where(LabelClass.project_id == project.id).order_by(LabelClass.position)
    ).all()
    imported = session.exec(
        select(Image.id).where(Image.project_id == project.id, Image.source_split.is_not(None)).limit(1)
    ).first()
    videos = session.exec(
        select(func.count()).select_from(Video).where(Video.project_id == project.id)
    ).one()
    unmeasured = session.exec(
        select(func.count()).select_from(Image)
        .where(Image.project_id == project.id, Image.blur.is_(None))
    ).one()
    return ProjectOut(
        next_image=session.exec(
            select(Image.id).where(Image.project_id == project.id, Image.status.not_in(FINISHED))
            .order_by(Image.id).limit(1)).first(),
        dark_below=project.dark_below, blur_above=project.blur_above, unmeasured=unmeasured,
        guide=project.guide, min_side=project.min_side, splits_locked=project.splits_locked,
        id=project.id, name=project.name, task=project.task,
        images=sum(counts.values()), videos=videos, objects=sum(objects.values()), status_counts=counts,
        has_source_split=imported is not None,
        classes=[ClassOut(**label.model_dump(), objects=objects.get(label.id, 0)) for label in classes],
    )


def require_unique_project(session: Session, name: str, own_id: int | None = None) -> None:
    other = session.exec(select(Project).where(Project.name == name)).first()
    if other and other.id != own_id:
        raise HTTPException(409, f"Proyek bernama {name} sudah ada")


@router.get("/projects")
def list_projects(session: SessionDep) -> list[ProjectOut]:
    projects = session.exec(select(Project).order_by(Project.id.desc())).all()
    return [project_out(session, project) for project in projects]


@router.post("/projects", status_code=201)
def create_project(body: ProjectCreate, session: SessionDep) -> ProjectOut:
    require_unique_project(session, body.name)
    project = Project(name=body.name, task=body.task)
    session.add(project)
    if body.guide:
        session.flush()
        apply_guide(session, project)
    session.commit()
    return project_out(session, project)


@router.get("/projects/{project_id}")
def read_project(project: ProjectDep, session: SessionDep) -> ProjectOut:
    return project_out(session, project)


@router.patch("/projects/{project_id}")
def update_project(project: ProjectDep, body: ProjectUpdate, session: SessionDep) -> ProjectOut:
    if body.name is not None:
        require_unique_project(session, body.name, project.id)
        project.name = body.name
    if body.dark_below is not None:
        project.dark_below = body.dark_below
    if body.blur_above is not None:
        project.blur_above = body.blur_above
    if body.min_side is not None:
        project.min_side = body.min_side
    project.updated_at = datetime.now(UTC)
    session.commit()
    return project_out(session, project)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(
    project: ProjectDep, session: SessionDep, settings: SettingsDep, jobs: JobsDep
) -> None:
    if jobs.busy(project_id=project.id):
        raise HTTPException(409, "Video di proyek ini masih diproses. Batalkan atau tunggu selesai")
    folder = settings.project_dir(project.id)
    session.exec(delete(Image).where(Image.project_id == project.id))
    session.delete(project)
    session.commit()
    shutil.rmtree(folder, ignore_errors=True)


# --- Kelas ---


class ClassCreate(BaseModel):
    name: Name


class ClassUpdate(BaseModel):
    name: Name | None = None
    color: Color | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None


class ClassOrder(BaseModel):
    ids: list[int]


class ClassMerge(BaseModel):
    into: int


def require_unique_class(session: Session, project_id: int, name: str, own_id: int | None = None):
    other = session.exec(
        select(LabelClass).where(LabelClass.project_id == project_id, LabelClass.name == name)
    ).first()
    if other and other.id != own_id:
        raise HTTPException(409, f"Kelas {name} sudah ada")


def renumber(session: Session, project_id: int) -> None:
    labels = session.exec(
        select(LabelClass).where(LabelClass.project_id == project_id).order_by(LabelClass.position)
    ).all()
    for position, label in enumerate(labels):
        label.position = position


def touch_images_of_class(session: Session, class_id: int) -> None:
    """Naikkan versi, supaya editor yang masih terbuka tahu datanya sudah berubah."""
    affected = select(Annotation.image_id).where(Annotation.class_id == class_id)
    session.exec(update(Image).where(Image.id.in_(affected)).values(version=Image.version + 1))


def replace_class_in_relabels(session: Session, project_id: int, old: int, new: int | None) -> None:
    def changed(boxes: list[dict]) -> list[dict]:
        return [
            {**box, "class_id": new} if box["class_id"] == old else box
            for box in boxes if new is not None or box["class_id"] != old
        ]

    for row in session.exec(select(Relabel).where(Relabel.project_id == project_id)):
        row.original, row.boxes = changed(row.original), changed(row.boxes)


@router.post("/projects/{project_id}/classes", status_code=201)
def create_class(project: ProjectDep, body: ClassCreate, session: SessionDep) -> ProjectOut:
    require_unique_class(session, project.id, body.name)
    position = class_count(session, project.id)
    session.add(LabelClass(
        project_id=project.id, name=body.name, color=next_color(position), position=position
    ))
    session.commit()
    return project_out(session, project)


@router.put("/projects/{project_id}/classes/order")
def reorder_classes(project: ProjectDep, body: ClassOrder, session: SessionDep) -> ProjectOut:
    labels = {
        label.id: label
        for label in session.exec(select(LabelClass).where(LabelClass.project_id == project.id))
    }
    if sorted(body.ids) != sorted(labels):
        raise HTTPException(409, "Daftar kelas sudah berubah. Muat ulang halaman")
    for position, class_id in enumerate(body.ids):
        labels[class_id].position = position
    session.commit()
    return project_out(session, project)


@router.patch("/classes/{class_id}")
def update_class(class_id: int, body: ClassUpdate, session: SessionDep) -> ProjectOut:
    label = find(session, LabelClass, class_id, "Kelas")
    if body.name is not None:
        require_unique_class(session, label.project_id, body.name, label.id)
        label.name = body.name
    if body.color is not None:
        label.color = body.color
    if body.description is not None:
        label.description = body.description
    session.commit()
    return project_out(session, session.get(Project, label.project_id))


@router.post("/classes/{class_id}/merge")
def merge_class(class_id: int, body: ClassMerge, session: SessionDep) -> ProjectOut:
    label = find(session, LabelClass, class_id, "Kelas")
    into = find(session, LabelClass, body.into, "Kelas tujuan")
    if into.id == label.id or into.project_id != label.project_id:
        raise HTTPException(422, "Pilih kelas lain di proyek yang sama")
    project_id = label.project_id
    touch_images_of_class(session, label.id)
    session.exec(update(Annotation).where(Annotation.class_id == label.id).values(class_id=into.id))
    replace_class_in_relabels(session, project_id, label.id, into.id)
    session.delete(label)
    session.flush()
    renumber(session, project_id)
    session.commit()
    return project_out(session, session.get(Project, project_id))


@router.delete("/classes/{class_id}")
def delete_class(class_id: int, session: SessionDep, with_objects: bool = False) -> ProjectOut:
    label = find(session, LabelClass, class_id, "Kelas")
    used = session.exec(
        select(func.count()).select_from(Annotation).where(Annotation.class_id == label.id)
    ).one()
    if used and not with_objects:
        raise HTTPException(409, f"Kelas {label.name} masih dipakai {used} objek")
    project_id = label.project_id
    affected = session.exec(
        select(Annotation.image_id).where(Annotation.class_id == label.id).distinct()
    ).all()
    touch_images_of_class(session, label.id)
    session.exec(delete(Annotation).where(Annotation.class_id == label.id))
    replace_class_in_relabels(session, project_id, label.id, None)
    session.delete(label)
    session.flush()
    renumber(session, project_id)
    for image_id in affected:
        image = session.get(Image, image_id)
        session.refresh(image)
        image.status = settle_status(image.status, count_objects(session, image_id))
    session.commit()
    return project_out(session, session.get(Project, project_id))


# --- Gambar ---


class ImageItem(BaseModel):
    id: int
    file_name: str
    width: int
    height: int
    status: str
    sha256: str
    objects: int
    video_id: int | None
    split_group: str | None
    brightness: float | None
    blur: float | None
    scanned: bool


class ImagePage(BaseModel):
    total: int
    items: list[ImageItem]


class Box(BaseModel):
    class_id: int
    x: float = Field(allow_inf_nan=False)
    y: float = Field(allow_inf_nan=False)
    w: float = Field(allow_inf_nan=False)
    h: float = Field(allow_inf_nan=False)
    track: int | None = Field(default=None, ge=1, lt=2**53)
    keyframe: bool = True
    uncertain: bool = False


Area = Annotated[list[float], Field(min_length=4, max_length=4)]


class Scan(BaseModel):
    size: int = Field(ge=100, le=10000)
    done: list[Annotated[int, Field(ge=0)]] = Field(max_length=10000)


class ImageDetail(BaseModel):
    id: int
    project_id: int
    file_name: str
    width: int
    height: int
    status: str
    sha256: str
    version: int
    video_id: int | None
    timestamp_ms: float | None
    brightness: float | None
    blur: float | None
    ignore_areas: list[Area]
    scan: Scan | None
    boxes: list[Box]


class AnnotationSave(BaseModel):
    version: int
    status: ImageStatus
    boxes: list[Box]


class SaveResult(BaseModel):
    version: int
    status: str
    boxes: list[Box]


class ImageIds(BaseModel):
    ids: list[int]


def count_objects(session: Session, image_id: int) -> int:
    return session.exec(
        select(func.count()).select_from(Annotation).where(Annotation.image_id == image_id)
    ).one()


def read_boxes(session: Session, image_id: int) -> list[Box]:
    rows = session.exec(
        select(Annotation).where(Annotation.image_id == image_id).order_by(Annotation.id)
    ).all()
    return [
        Box(class_id=row.class_id, track=row.track, keyframe=row.is_keyframe, uncertain=row.uncertain,
            **row.geometry)
        for row in rows
    ]


Condition = Literal["terang-tajam", "terang-kabur", "gelap-tajam", "gelap-kabur"]


def image_filter(
    project: Project, status: ImageStatus | None, class_id: int | None, video_id: int | None,
    state: Condition | None,
):
    conditions = [Image.project_id == project.id]
    if state:
        light, focus = state.split("-")
        dark, blurred = Image.brightness < project.dark_below, Image.blur > project.blur_above
        conditions += [
            Image.blur.is_not(None),
            dark if light == "gelap" else ~dark, blurred if focus == "kabur" else ~blurred,
        ]
    if status:
        conditions.append(Image.status == status.value)
    if class_id:
        conditions.append(
            Image.id.in_(select(Annotation.image_id).where(Annotation.class_id == class_id))
        )
    if video_id is not None:
        # 0 berarti foto biasa, bukan frame video.
        conditions.append(Image.video_id == video_id if video_id else Image.video_id.is_(None))
    return conditions


@router.get("/projects/{project_id}/images")
def list_images(
    project: ProjectDep, session: SessionDep, status: ImageStatus | None = None,
    class_id: int | None = None, video_id: int | None = None, condition: Condition | None = None,
    offset: int = 0, limit: int = 60,
) -> ImagePage:
    conditions = image_filter(project, status, class_id, video_id, condition)
    total = session.exec(select(func.count()).select_from(Image).where(*conditions)).one()
    images = session.exec(
        select(Image).where(*conditions).order_by(Image.id)
        .offset(max(offset, 0)).limit(min(max(limit, 1), 200))
    ).all()
    objects = Counter(session.exec(
        select(Annotation.image_id).where(Annotation.image_id.in_([image.id for image in images]))
    ).all())
    return ImagePage(
        total=total,
        items=[
            ImageItem(
                **image.model_dump(), objects=objects[image.id],
                scanned=scan_complete(image.scan, image.width, image.height),
            )
            for image in images
        ],
    )


@router.get("/projects/{project_id}/image-ids")
def list_image_ids(
    project: ProjectDep, session: SessionDep, status: ImageStatus | None = None,
    class_id: int | None = None, video_id: int | None = None, condition: Condition | None = None,
    unfinished: bool = False,
) -> list[int]:
    conditions = image_filter(project, status, class_id, video_id, condition)
    if unfinished:
        conditions.append(Image.status.not_in(FINISHED))
    return list(session.exec(select(Image.id).where(*conditions).order_by(Image.id)).all())


@router.post("/projects/{project_id}/images")
def upload_images(
    project: ProjectDep, files: list[UploadFile], session: SessionDep, settings: SettingsDep
) -> ImportReport:
    report = ImportReport()
    for file in files:
        name = file.filename or "tanpa nama"
        if name.lower().endswith(".zip"):
            try:
                import_zip_images(session, settings, project, file.file, report)
            except DatasetError as error:
                report.problem(name, str(error))
        elif is_image(name):
            add_image(session, settings, project, name, file.file.read(), report)
            session.commit()
        else:
            report.problem(name, "Jenis file tidak didukung")
    return report


@router.post("/projects/{project_id}/images/delete")
def delete_images(
    project: ProjectDep, body: ImageIds, session: SessionDep, settings: SettingsDep
) -> int:
    images = [
        image for image_id in set(body.ids)
        if (image := session.get(Image, image_id)) and image.project_id == project.id
    ]
    for image in images:
        session.delete(image)
    session.commit()
    for image in images:
        path = settings.data_dir / image.stored_path
        for file in (path, path.with_suffix(".preview.png"), thumbnail_path(settings, image)):
            file.unlink(missing_ok=True)
    return len(images)


@router.get("/images/{image_id}")
def read_image(image_id: int, session: SessionDep) -> ImageDetail:
    image = find(session, Image, image_id, "Gambar")
    return ImageDetail(**{
        **image.model_dump(), "ignore_areas": areas_of(session, image), "boxes": read_boxes(session, image.id)
    })


def thumbnail_path(settings: Settings, image: Image) -> Path:
    return settings.project_dir(image.project_id) / "thumbs" / f"{image.sha256}.jpg"


@router.get("/images/{image_id}/file")
def read_image_file(image_id: int, session: SessionDep, settings: SettingsDep) -> FileResponse:
    image = find(session, Image, image_id, "Gambar")
    path = settings.data_dir / image.stored_path
    if not path.is_file():
        raise HTTPException(404, "File gambar hilang dari folder data")
    return FileResponse(browser_copy(path), headers=IMMUTABLE)


@router.get("/images/{image_id}/thumbnail")
def read_thumbnail(image_id: int, session: SessionDep, settings: SettingsDep) -> FileResponse:
    path = thumbnail_path(settings, find(session, Image, image_id, "Gambar"))
    if not path.is_file():
        raise HTTPException(404, "Thumbnail tidak ditemukan")
    return FileResponse(path, headers=IMMUTABLE)


@router.put("/images/{image_id}/annotations")
def save_annotations(image_id: int, body: AnnotationSave, session: SessionDep) -> SaveResult:
    image = find(session, Image, image_id, "Gambar")
    # Pemeriksaan versi dan penulisan dalam satu perintah, supaya dua tab tidak bisa sama-sama lolos.
    changed = session.exec(
        update(Image).where(Image.id == image.id, Image.version == body.version)
        .values(version=Image.version + 1, updated_at=datetime.now(UTC))
    )
    if changed.rowcount == 0:
        raise HTTPException(409, "Gambar ini sudah diubah di tempat lain")
    allowed = set(session.exec(
        select(LabelClass.id).where(LabelClass.project_id == image.project_id)
    ).all())
    before = {
        row.track: row for row in
        session.exec(select(Annotation).where(Annotation.image_id == image.id)).all()
    } if image.video_id else {}
    if image.video_id:
        numbers = [box.track for box in body.boxes]
        if None in numbers or len(set(numbers)) != len(numbers):
            raise HTTPException(422, "Setiap objek di frame video harus punya track sendiri")
    rows = []
    for box in body.boxes:
        if box.class_id not in allowed:
            raise HTTPException(422, "Ada objek dengan kelas yang sudah dihapus. Muat ulang gambar")
        clipped = clip_box(box.x, box.y, box.w, box.h, image.width, image.height)
        if clipped is None:
            raise HTTPException(422, "Ada box tanpa luas atau di luar gambar")
        row = Annotation(
            image_id=image.id, class_id=box.class_id, geometry=dict(zip("xywh", clipped, strict=True)),
            uncertain=box.uncertain,
        )
        if image.video_id:
            row.track = box.track
            # Box yang belum ada di track ini pasti diletakkan pengguna, misalnya lewat undo.
            row.is_keyframe = box.keyframe or box.track not in before
            row.ends = box.track in before and before[box.track].ends and row.is_keyframe
        rows.append(row)
    if image.video_id:
        leave_gap(session, image, before.keys() - {row.track for row in rows} - {None})
        session.flush()
        for row in rows:
            if row.track in before and before[row.track].class_id != row.class_id:
                set_class(session, image.video_id, row.track, row.class_id, image.id)
    session.exec(
        delete(Annotation).where(Annotation.image_id == image.id)
        .execution_options(synchronize_session="fetch")
    )
    session.add_all(rows)
    if image.video_id:
        kept = {row.track: row for row in rows}
        tracks = {
            track for track in (before.keys() | kept.keys()) - {None}
            if track not in before or track not in kept
            or before[track].geometry != kept[track].geometry
            or before[track].is_keyframe != kept[track].is_keyframe
            or before[track].uncertain != kept[track].uncertain
        }
        rebuild(session, image.video_id, tracks, keep_status=image.id)
    boxes = read_boxes(session, image.id)
    status = settle_status(body.status, len(boxes))
    session.exec(update(Image).where(Image.id == image.id).values(status=status))
    session.commit()
    return SaveResult(version=body.version + 1, status=status, boxes=boxes)


def areas_of(session: Session, image: Image) -> list:
    if image.video_id:
        return session.get(Video, image.video_id).ignore_areas or []
    return image.ignore_areas or []


class AreasUpdate(BaseModel):
    areas: list[Area] = Field(max_length=50)


@router.put("/images/{image_id}/ignore-areas")
def save_ignore_areas(
    image_id: int, body: AreasUpdate, request: Request, session: SessionDep, settings: SettingsDep,
    jobs: JobsDep,
) -> list[Area]:
    """Untuk frame video, areanya berlaku di semua frame."""
    image = find(session, Image, image_id, "Gambar")
    areas = []
    for area in body.areas:
        clipped = clip_box(*area, image.width, image.height)
        if clipped:
            areas.append(list(clipped))
    affected = Image.id == image.id
    if image.video_id:
        session.get(Video, image.video_id).ignore_areas = areas or None
        affected = Image.video_id == image.video_id
    else:
        image.ignore_areas = areas or None
    session.flush()
    # Kecerahan dan blur diukur ulang tanpa area ini.
    session.exec(update(Image).where(affected).values(blur=None, brightness=None))
    session.commit()
    try:
        jobs.start("measure", image.project_id, None, measuring(
            request.app.state.engine, settings, image.project_id))
    except JobError:
        pass  # Sudah ada pengukuran berjalan; sisanya bisa diukur dari tab Kondisi.
    return areas


@router.put("/images/{image_id}/scan", status_code=204)
def save_scan(image_id: int, body: Scan, session: SessionDep) -> None:
    image = find(session, Image, image_id, "Gambar")
    image.scan = {"size": body.size, "done": sorted(set(body.done))}
    session.commit()


class GroupUpdate(BaseModel):
    ids: list[int]
    group: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""


@router.post("/projects/{project_id}/images/group")
def group_images(project: ProjectDep, body: GroupUpdate, session: SessionDep) -> int:
    group = clean_group(body.group) or None
    for old in session.exec(
        select(Image.split_group).where(
            Image.id.in_(body.ids), Image.project_id == project.id, Image.video_id.is_(None)).distinct()
    ):
        require_free_group(project, old, group)
    result = session.exec(
        update(Image).where(
            Image.id.in_(body.ids), Image.project_id == project.id, Image.video_id.is_(None)
        ).values(split_group=group)
    )
    session.commit()
    return result.rowcount


# --- Bantuan melabeli ---


class SpotOut(BaseModel):
    x: float
    y: float
    w: float
    h: float
    score: float


class Suggestion(BaseModel):
    track: int
    class_id: int
    # Kosong jika objeknya tidak bisa diikuti sampai frame ini.
    box: Area | None
    snapped: bool


# Lebih lama dari ini, daunnya hampir pasti sudah keluar dari gambar.
MAX_CARRY_MS = 8000


def spots_of(request: Request, settings: Settings, image: Image, areas: list) -> list[Spot]:
    def compute():
        pixels = load_pixels(settings.data_dir / image.stored_path)
        return [] if pixels is None else find_spots(pixels, areas)

    return request.app.state.assist.get(("titik", image.id, image.sha256, str(areas)), compute)


@router.get("/images/{image_id}/spots")
def read_spots(
    image_id: int, request: Request, session: SessionDep, settings: SettingsDep
) -> list[SpotOut]:
    """Titik yang mirip lubang di gambar ini, terlepas dari kotak yang sudah ada."""
    image = find(session, Image, image_id, "Gambar")
    areas = areas_of(session, image)
    session.commit()
    strong = [spot for spot in spots_of(request, settings, image, areas) if spot.score >= MIN_SCORE]
    return [
        SpotOut(
            **dict(zip("xywh", clip_box(*with_rim(spot.box), image.width, image.height), strict=True)),
            score=spot.score)
        for spot in strong[:MAX_SPOTS]]


@router.get("/images/{image_id}/carry")
def suggest_positions(
    image_id: int, request: Request, session: SessionDep, settings: SettingsDep
) -> list[Suggestion]:
    """Usulan posisi untuk objek di frame sebelumnya yang belum ada di frame ini."""
    image = find(session, Image, image_id, "Gambar")
    if image.video_id is None:
        return []
    previous = session.exec(
        select(Image).where(Image.video_id == image.video_id, Image.timestamp_ms < image.timestamp_ms)
        .order_by(Image.timestamp_ms.desc()).limit(1)
    ).first()
    if previous is None:
        return []
    rows = session.exec(
        select(Annotation).where(
            Annotation.image_id == previous.id, Annotation.track.is_not(None), Annotation.ends.is_(False))
        .order_by(Annotation.id)
    ).all()
    here = set(session.exec(select(Annotation.track).where(Annotation.image_id == image.id)).all())
    if not {row.track for row in rows} - here:
        return []
    video, areas = session.get(Video, image.video_id), areas_of(session, image)
    boxes = [tuple(row.geometry[key] for key in "xywh") for row in rows]
    names = {
        label.id: label.name for label in
        session.exec(select(LabelClass).where(LabelClass.project_id == image.project_id))}
    # Hanya lubang yang bentuknya bisa dirapatkan; tepi rusak dan jendela cukup digeser.
    snapping = [names[row.class_id] == "lubang" for row in rows]
    session.commit()

    def compute():
        if image.timestamp_ms - previous.timestamp_ms > MAX_CARRY_MS:
            return [None] * len(rows)
        try:
            found = carry(
                frames_from(settings.data_dir / video.stored_path, previous.timestamp_ms),
                image.timestamp_ms, boxes,
                # Dihitung di dalam kunci cache yang sama, jadi langsung, bukan lewat spots_of.
                lambda: spots, snapping)
        except (JobError, VideoRejected):
            return [None] * len(rows)
        return found

    spots = spots_of(request, settings, image, areas) if any(snapping) else []
    found = request.app.state.assist.get(("terus", image.id, previous.id, str(boxes), str(snapping)), compute)
    result = []
    for row, item in zip(rows, found, strict=True):
        if row.track in here:
            continue
        clipped = clip_box(*item.box, image.width, image.height) if item and item.box else None
        result.append(Suggestion(
            track=row.track, class_id=row.class_id, box=clipped, snapped=bool(clipped and item.snapped)))
    return result


# --- Cadangan ---


class BackupOptions(BaseModel):
    full: bool = False


class BackupInfo(BaseModel):
    file: str | None = None
    created: datetime | None = None
    full: bool = False
    # Cadangan yang belum diunduh masih berada di komputer yang sama dengan data aslinya.
    downloaded: datetime | None = None
    size: int
    size_full: int
    automatic: list[str]


@router.get("/backup")
def read_backup(settings: SettingsDep) -> BackupInfo:
    small, full = backup.sizes(settings)
    note = backup.read_note(settings)
    if note.get("file") and not (backup.folder(settings) / note["file"]).is_file():
        note["file"] = None
    return BackupInfo(**note, size=small, size_full=full, automatic=backup.automatic_names(settings))


@router.post("/backup", status_code=202)
def create_backup(body: BackupOptions, settings: SettingsDep, jobs: JobsDep) -> Job:
    return start_job(jobs, "backup", 0, None, lambda job: backup.make_backup(settings, body.full, job))


@router.get("/backup/file")
def download_backup(settings: SettingsDep) -> FileResponse:
    name = backup.read_note(settings).get("file")
    path = backup.folder(settings) / (name or "")
    if not name or not path.is_file():
        raise HTTPException(404, "Belum ada cadangan")
    backup.write_note(settings, downloaded=datetime.now().isoformat())
    return FileResponse(path, filename=name, headers={"Cache-Control": "no-store"})


def restore_from(request: Request, settings: Settings, jobs: Jobs, prepare) -> None:
    if jobs.any_running():
        raise HTTPException(409, "Masih ada pekerjaan yang berjalan. Tunggu sampai selesai")
    try:
        staging = prepare()
        request.app.state.engine = backup.swap(settings, request.app.state.engine, staging)
    except backup.BackupError as error:
        # Mesin database yang lama tetap bisa dipakai; koneksinya dibuka lagi saat dibutuhkan.
        raise HTTPException(422, str(error)) from error


# Tanpa SessionDep: tidak boleh ada koneksi terbuka saat databasenya diganti.
@router.post("/restore", status_code=204)
def restore_backup(file: UploadFile, request: Request, settings: SettingsDep, jobs: JobsDep) -> None:
    restore_from(request, settings, jobs, lambda: backup.unpack(settings, file.file))


@router.post("/restore/{name}", status_code=204)
def restore_automatic(name: str, request: Request, settings: SettingsDep, jobs: JobsDep) -> None:
    restore_from(request, settings, jobs, lambda: backup.automatic(settings, name))


# --- Latihan dan menutup aplikasi ---


@router.post("/practice")
def start_practice(session: SessionDep, settings: SettingsDep) -> ProjectOut:
    """Siapkan proyek latihan dari awal. Hanya proyek latihan yang dikosongkan."""
    project = session.exec(select(Project).where(Project.guide == PRACTICE)).first()
    if project is None:
        name, number = PRACTICE_NAME, 2
        while session.exec(select(Project.id).where(Project.name == name)).first():
            name, number = f"{PRACTICE_NAME} {number}", number + 1
        project = Project(name=name, task="detect")
        session.add(project)
        session.flush()
    for image in session.exec(select(Image).where(Image.project_id == project.id)).all():
        session.delete(image)
    session.exec(delete(LabelClass).where(LabelClass.project_id == project.id))
    session.flush()
    apply_guide(session, project)
    project.guide = PRACTICE
    session.commit()
    report = ImportReport()
    for name in PRACTICE_IMAGES:
        content = (Path(__file__).parent / "latihan" / name).read_bytes()
        add_image(session, settings, project, name, content, report)
    session.commit()
    return project_out(session, project)


@router.post("/shutdown", status_code=202)
def shut_down(settings: SettingsDep, jobs: JobsDep) -> None:
    """Hentikan server, seperti Ctrl+C di terminal."""
    if settings.public_hosts:
        raise HTTPException(403, "Aplikasi di server tidak bisa ditutup dari browser")
    if jobs.any_running():
        raise HTTPException(409, "Masih ada pekerjaan yang berjalan. Tunggu sampai selesai atau batalkan dulu")
    # Beri waktu supaya jawaban ini sampai ke browser.
    threading.Timer(0.5, signal.raise_signal, [signal.SIGINT]).start()


# --- Pedoman dan rencana petak ---


class SplitPlan(BaseModel):
    # None berarti petaknya belum dibagi.
    splits: dict[str, Literal["train", "val", "test"] | None]


class SplitLock(BaseModel):
    locked: bool


def require_free_group(project: Project, old: str | None, new: str | None) -> None:
    """Memindahkan data antar petak sama dengan mengubah splitnya."""
    if project.splits_locked and old != new and old in (project.splits or {}):
        raise HTTPException(409, f"Pembagian petak sudah dikunci, jadi isi petak {old} tidak bisa dipindah")


@router.post("/projects/{project_id}/guide")
def use_guide(project: ProjectDep, session: SessionDep) -> ProjectOut:
    apply_guide(session, project)
    session.commit()
    return project_out(session, project)


def plan_out(session: Session, project: Project) -> Plan:
    numbers = session.exec(
        select(Relabel.round).where(Relabel.project_id == project.id).distinct()
        .order_by(Relabel.round.desc())
    ).all()
    rounds = (round_out(session, project, number) for number in numbers)
    latest = next((found for found in rounds if all(item.finished for item in found.items)), None)
    return read_plan(session, project, latest.overall.model_dump() if latest else None)


@router.get("/projects/{project_id}/plan")
def show_plan(project: ProjectDep, session: SessionDep) -> Plan:
    return plan_out(session, project)


@router.patch("/projects/{project_id}/plan")
def update_plan(project: ProjectDep, body: SplitPlan, session: SessionDep) -> Plan:
    splits = dict(project.splits or {})
    for name, split in body.splits.items():
        # Petak baru tetap boleh ditambahkan setelah dikunci; yang lama tidak boleh berubah.
        if project.splits_locked and name in splits and splits[name] != split:
            raise HTTPException(409, "Pembagian petak sudah dikunci")
        if split is None:
            splits.pop(name, None)
        else:
            splits[name] = split
    project.splits = splits or None
    session.commit()
    return plan_out(session, project)


@router.put("/projects/{project_id}/plan/lock")
def lock_plan(project: ProjectDep, body: SplitLock, session: SessionDep) -> Plan:
    if body.locked:
        plan = plan_out(session, project)
        main = [plot for plot in plan.plots if plot.videos or plot.photos]
        if any(plot.split is None for plot in main) or {"train", "val", "test"} - {p.split for p in main}:
            raise HTTPException(422, "Bagi dulu semua petak, dengan minimal satu petak di train, val, dan test")
    project.splits_locked = body.locked
    session.commit()
    return plan_out(session, project)


@router.post("/projects/{project_id}/small-uncertain")
def mark_small_uncertain(project: ProjectDep, session: SessionDep) -> int:
    """Tandai ragu semua kotak yang sisi pendeknya di bawah batas proyek."""
    rows = small_boxes(session, project)
    for row in rows:
        row.uncertain = True
    session.flush()
    for image_id in {row.image_id for row in rows}:
        session.exec(update(Image).where(Image.id == image_id).values(version=Image.version + 1))
    session.commit()
    return len(rows)


# --- Video ---


class VideoOut(BaseModel):
    id: int
    file_name: str
    width: int
    height: int
    duration_ms: float
    source_fps: float
    frame_bytes: int
    sample_fps: float | None
    split_group: str | None
    robustness: bool
    notes: VideoNotes | None
    # Jarak ke tajuk yang tertulis di nama file, sebagai isian awal catatan.
    named_distance: int | None
    picked: bool
    frames: int
    status_counts: dict[str, int]
    first_image: int | None
    next_image: int | None
    objects: int


class VideoUpdate(BaseModel):
    split_group: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    robustness: bool | None = None
    notes: VideoNotes | None = None


class ExtractOptions(BaseModel):
    """Jarak tetap (fps), atau frame yang saling berbeda, paling banyak `frames`."""

    fps: float | None = Field(default=None, ge=0.05, le=1000, allow_inf_nan=False)
    frames: int | None = Field(default=None, ge=1, le=200)

    @model_validator(mode="after")
    def _one_way(self):
        if (self.fps is None) == (self.frames is None):
            raise ValueError("Isi fps atau frames, salah satu saja")
        return self


class FrameRef(BaseModel):
    image_id: int


class SplitTrack(FrameRef):
    new_track: int = Field(ge=1, lt=2**53)


class MergeTrack(BaseModel):
    into: int


class FollowOptions(FrameRef):
    frames: int = Field(default=30, ge=1, le=1000)


def video_out(session: Session, video: Video) -> VideoOut:
    counts = dict(session.exec(
        select(Image.status, func.count()).where(Image.video_id == video.id).group_by(Image.status)
    ).all())
    first = session.exec(
        select(Image.id).where(Image.video_id == video.id).order_by(Image.timestamp_ms).limit(1)
    ).first()
    tracks = session.exec(
        select(func.count(func.distinct(Annotation.track))).join(Image).where(Image.video_id == video.id)
    ).one()
    return VideoOut(
        **video.model_dump(), frames=sum(counts.values()), status_counts=counts,
        first_image=first, objects=tracks, named_distance=intent_from_name(video.file_name)[2],
        next_image=session.exec(
            select(Image.id).where(Image.video_id == video.id, Image.status.not_in(FINISHED))
            .order_by(Image.timestamp_ms).limit(1)).first(),
    )


def get_video(video_id: int, session: SessionDep) -> Video:
    return find(session, Video, video_id, "Video")


VideoDep = Annotated[Video, Depends(get_video)]


@router.get("/projects/{project_id}/videos")
def list_videos(project: ProjectDep, session: SessionDep) -> list[VideoOut]:
    videos = session.exec(select(Video).where(Video.project_id == project.id).order_by(Video.id)).all()
    return [video_out(session, video) for video in videos]


@router.post("/projects/{project_id}/videos", status_code=201)
def upload_video(
    project: ProjectDep, file: UploadFile, session: SessionDep, settings: SettingsDep
) -> VideoOut:
    name = Path((file.filename or "video").replace("\\", "/")).name
    suffix = Path(name).suffix.lower()
    if suffix not in VIDEO_EXTENSIONS:
        raise HTTPException(422, "Jenis video tidak didukung. Pakai MP4, MOV, AVI, MKV, M4V, atau WEBM")
    digest = hashlib.file_digest(file.file, "sha256").hexdigest()
    if session.exec(
        select(Video.id).where(Video.project_id == project.id, Video.sha256 == digest)
    ).first():
        raise HTTPException(409, f"Video {name} sudah ada di proyek ini")
    file.file.seek(0)
    video = Video(
        project_id=project.id, file_name=name, stored_path="", sha256=digest,
        width=1, height=1, duration_ms=0, source_fps=1, frame_bytes=0,
        split_group=plot_from_name(name) if project.guide else None,
    )
    session.add(video)
    session.flush()
    folder = video_dir(settings, video)
    try:
        # Sisa folder dari ID lama yang gagal terhapus tidak boleh tercampur.
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        path = folder / f"video{suffix}"
        with path.open("wb") as target:
            shutil.copyfileobj(file.file, target, 1024 * 1024)
        info = probe(path)
    except VideoRejected as error:
        shutil.rmtree(folder, ignore_errors=True)
        raise HTTPException(422, f"{name}: {error}") from error
    except OSError as error:
        shutil.rmtree(folder, ignore_errors=True)
        raise HTTPException(500, f"Video gagal disimpan: {error.strerror or error}") from error
    video.stored_path = path.relative_to(settings.data_dir).as_posix()
    for key, value in info.model_dump().items():
        setattr(video, key, value)
    session.commit()
    return video_out(session, video)


@router.patch("/videos/{video_id}")
def update_video(video: VideoDep, body: VideoUpdate, session: SessionDep) -> VideoOut:
    if body.split_group is not None:
        group = clean_group(body.split_group) or None
        require_free_group(session.get(Project, video.project_id), video.split_group, group)
        video.split_group = group
    if body.robustness is not None:
        video.robustness = body.robustness
    if body.notes is not None:
        # Catatan yang semuanya kosong sama dengan belum diisi.
        filled = {key: value for key, value in body.notes.model_dump().items() if value not in (None, "")}
        video.notes = filled or None
    session.commit()
    return video_out(session, video)


@router.delete("/videos/{video_id}", status_code=204)
def delete_video(video: VideoDep, session: SessionDep, settings: SettingsDep, jobs: JobsDep) -> None:
    if jobs.busy(video_id=video.id):
        raise HTTPException(409, "Video ini masih diproses. Batalkan atau tunggu selesai")
    images = session.exec(select(Image).where(Image.video_id == video.id)).all()
    thumbs = [thumbnail_path(settings, image) for image in images]
    folder = video_dir(settings, video)
    session.exec(delete(Image).where(Image.video_id == video.id))
    session.exec(delete(Video).where(Video.id == video.id))
    session.commit()
    for thumb in thumbs:
        thumb.unlink(missing_ok=True)
    shutil.rmtree(folder, ignore_errors=True)


def start_job(jobs: Jobs, kind: str, project_id: int, video_id: int | None, work) -> Job:
    try:
        return jobs.start(kind, project_id, video_id, work)
    except JobError as error:
        raise HTTPException(409, str(error)) from error


@router.post("/videos/{video_id}/extract", status_code=202)
def extract_frames(
    video: VideoDep, body: ExtractOptions, request: Request, settings: SettingsDep, jobs: JobsDep
) -> Job:
    if video.sample_fps is not None:
        raise HTTPException(409, "Frame video ini sudah diekstrak")
    engine, video_id = request.app.state.engine, video.id
    return start_job(jobs, "extract", video.project_id, video.id, lambda job: extract(engine, settings, video_id, job, body.fps, body.frames))


@router.get("/videos/{video_id}/timeline")
def read_timeline(video: VideoDep, session: SessionDep) -> dict:
    return timeline(session, video.id)


@router.post("/videos/{video_id}/finish")
def finish_video(video: VideoDep, session: SessionDep) -> VideoOut:
    """Tandai semua frame: selesai jika ada objek, tanpa objek jika kosong."""
    filled = select(Annotation.image_id).join(Image).where(Image.video_id == video.id)
    frames = Image.video_id == video.id
    for condition, status in (
        (Image.id.in_(filled), ImageStatus.DONE.value),
        (Image.id.not_in(filled), ImageStatus.NO_OBJECTS.value),
    ):
        session.exec(
            update(Image).where(frames, condition, Image.status != status)
            .values(status=status, version=Image.version + 1)
            .execution_options(synchronize_session=False)
        )
    session.commit()
    return video_out(session, video)


def frame_in(session: Session, video: Video, image_id: int) -> Image:
    image = find(session, Image, image_id, "Frame")
    if image.video_id != video.id:
        raise HTTPException(422, "Frame ini bukan bagian dari video tersebut")
    return image


def change_track(session: Session, action) -> None:
    try:
        action()
    except JobError as error:
        raise HTTPException(422, str(error)) from error
    session.commit()


@router.delete("/videos/{video_id}/tracks/{track}", status_code=204)
def remove_track(video: VideoDep, track: int, session: SessionDep) -> None:
    change_track(session, lambda: delete_track(session, video.id, track))


@router.post("/videos/{video_id}/tracks/{track}/end", status_code=204)
def finish_track(video: VideoDep, track: int, body: FrameRef, session: SessionDep) -> None:
    frame = frame_in(session, video, body.image_id)
    change_track(session, lambda: end_track(session, video.id, track, frame))


@router.post("/videos/{video_id}/tracks/{track}/split", status_code=204)
def divide_track(video: VideoDep, track: int, body: SplitTrack, session: SessionDep) -> None:
    frame = frame_in(session, video, body.image_id)
    change_track(session, lambda: split_track(session, video.id, track, frame, body.new_track))


@router.post("/videos/{video_id}/tracks/{track}/merge", status_code=204)
def join_tracks(video: VideoDep, track: int, body: MergeTrack, session: SessionDep) -> None:
    change_track(session, lambda: merge_tracks(session, video.id, track, body.into))


@router.post("/videos/{video_id}/tracks/{track}/follow", status_code=202)
def follow_track(
    video: VideoDep, track: int, body: FollowOptions, request: Request, settings: SettingsDep,
    jobs: JobsDep,
) -> Job:
    engine, video_id = request.app.state.engine, video.id
    return start_job(jobs, "track", video.project_id, video.id, lambda job: follow(
        engine, settings, video_id, track, body.image_id, body.frames, job))


@router.get("/projects/{project_id}/jobs")
def running_jobs(project: ProjectDep, jobs: JobsDep) -> list[Job]:
    return jobs.running(project.id)


@router.get("/jobs/{job_id}")
def read_job(job_id: str, jobs: JobsDep) -> Job:
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "Pekerjaan tidak ditemukan. Mungkin aplikasi baru dijalankan ulang")
    return job


@router.post("/jobs/{job_id}/cancel", status_code=202)
def cancel_job(job_id: str, jobs: JobsDep) -> Job:
    job = read_job(job_id, jobs)
    jobs.cancel(job)
    return job


# --- Kondisi gambar ---


def measure_brightness(gray, areas: list) -> float:
    ignored = mask_of(areas, gray.shape[1], gray.shape[0])
    return float(gray.mean() if ignored is None or ignored.all() else gray[~ignored].mean())


class QualityPoints(BaseModel):
    ids: list[int]
    brightness: list[float]
    blur: list[float]


class BoxQuality(BaseModel):
    brightness: float
    blur: float
    condition: str


@router.get("/projects/{project_id}/quality")
def read_quality(project: ProjectDep, session: SessionDep) -> QualityPoints:
    rows = session.exec(
        select(Image.id, Image.brightness, Image.blur)
        .where(Image.project_id == project.id, Image.blur.is_not(None)).order_by(Image.id)
    ).all()
    return QualityPoints(
        ids=[row[0] for row in rows], brightness=[row[1] for row in rows], blur=[row[2] for row in rows])


@router.post("/projects/{project_id}/quality", status_code=202)
def measure_images(
    project: ProjectDep, request: Request, settings: SettingsDep, jobs: JobsDep
) -> Job:
    """Ukur gambar yang belum punya nilai."""
    return start_job(
        jobs, "measure", project.id, None, measuring(request.app.state.engine, settings, project.id))


def measuring(engine, settings: Settings, project_id: int):
    def work(job: Job) -> str:
        with Session(engine) as session:
            done = missing = 0
            skipped: set[int] = set()
            # Diambil bertahap: area abaikan bisa berubah lagi selama pengukuran berjalan.
            while True:
                conditions = (
                    Image.project_id == project_id, Image.blur.is_(None), Image.id.not_in(skipped))
                left = session.exec(select(func.count()).select_from(Image).where(*conditions)).one()
                image = session.exec(select(Image).where(*conditions).limit(1)).first()
                if image is None:
                    break
                image_id, areas = image.id, areas_of(session, image)
                path = settings.data_dir / image.stored_path
                session.commit()
                try:
                    with Pillow.open(path) as picture:
                        quality = measure(as_gray(picture), mask_of(areas, *picture.size))
                except OSError:
                    missing += 1
                    skipped.add(image_id)
                    continue
                session.expire_all()
                image = session.get(Image, image_id)
                if image is None or areas_of(session, image) != areas:
                    session.commit()
                    continue
                image.brightness, image.blur = quality
                # Disimpan satu per satu: pembatalan tidak membuang yang sudah selesai.
                session.commit()
                done += 1
                job.advance(done / (done + left - 1) if left > 1 else 1)
        note = f", {missing} file tidak bisa dibuka" if missing else ""
        return f"{done} gambar diukur{note}"

    return work


@router.get("/images/{image_id}/box-quality")
def read_box_quality(image_id: int, session: SessionDep, settings: SettingsDep) -> list[BoxQuality]:
    """Kualitas setiap box yang tersimpan, dengan urutan yang sama seperti di gambar."""
    image = find(session, Image, image_id, "Gambar")
    project = session.get(Project, image.project_id)
    boxes = read_boxes(session, image.id)
    if not boxes:
        return []
    try:
        with Pillow.open(settings.data_dir / image.stored_path) as picture:
            gray = as_gray(picture)
    except OSError as error:
        raise HTTPException(404, "File gambar hilang dari folder data") from error
    overall = measure_brightness(gray, areas_of(session, image))
    result = []
    for box in boxes:
        quality = measure_box(gray, box.x, box.y, box.w, box.h)
        result.append(BoxQuality(
            **quality._asdict(),
            condition=condition(
                quality._replace(brightness=overall), project.dark_below, project.blur_above)))
    return result


# --- Uji konsistensi label ---


class RoundCreate(BaseModel):
    annotator: Name
    percent: int = Field(default=10, ge=1, le=100)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)


class RelabelItem(BaseModel):
    id: int
    image_id: int
    file_name: str
    sha256: str
    width: int
    height: int
    finished: bool
    condition: str | None = None
    matched: int | None = None
    only_first: int | None = None
    only_second: int | None = None
    # Baru diisi setelah selesai, supaya label pertama tidak terlihat sebelum waktunya.
    first: list[Box] = []
    second: list[Box] = []


class Agreement(BaseModel):
    images: int
    matched: int
    only_first: int
    only_second: int
    f1: float | None
    interval: tuple[float, float] | None
    mean_iou: float | None
    class_agreement: float | None
    kappa: float | None


class RoundOut(BaseModel):
    round: int
    annotator: str
    created_at: datetime
    match_iou: float = MATCH_IOU
    items: list[RelabelItem]
    overall: Agreement
    by_condition: dict[str, Agreement]



def round_out(session: Session, project: Project, number: int) -> RoundOut:
    rows = session.exec(
        select(Relabel, Image).join(Image)
        .where(Relabel.project_id == project.id, Relabel.round == number).order_by(Relabel.id)
    ).all()
    if not rows:
        raise HTTPException(404, "Uji tidak ditemukan")
    items, results, grouped = [], [], {}
    for row, image in rows:
        finished = row.status in FINISHED
        item = RelabelItem(
            id=row.id, image_id=image.id, file_name=image.file_name, sha256=image.sha256,
            width=image.width, height=image.height, finished=finished)
        if finished:
            result = compare(row.original, row.boxes)
            results.append(result)
            item.matched, item.only_first, item.only_second = (
                result[key] for key in ("matched", "only_first", "only_second"))
            item.first = [Box(**box) for box in row.original]
            item.second = [Box(**box) for box in row.boxes]
            if image.blur is not None:
                item.condition = condition(
                    (image.brightness, image.blur), project.dark_below, project.blur_above)
                grouped.setdefault(item.condition, []).append(result)
        items.append(item)
    return RoundOut(
        round=number, annotator=rows[0][0].annotator, created_at=rows[0][0].created_at, items=items,
        overall=Agreement(**summarize(results)),
        by_condition={
            state: Agreement(**summarize(grouped[state])) for state in CONDITIONS if state in grouped},
    )


@router.get("/projects/{project_id}/rounds")
def list_rounds(project: ProjectDep, session: SessionDep) -> list[RoundOut]:
    numbers = session.exec(
        select(Relabel.round).where(Relabel.project_id == project.id).distinct()
        .order_by(Relabel.round.desc())
    ).all()
    return [round_out(session, project, number) for number in numbers]


@router.post("/projects/{project_id}/rounds", status_code=201)
def create_round(project: ProjectDep, body: RoundCreate, session: SessionDep) -> RoundOut:
    images = session.exec(
        select(Image).where(Image.project_id == project.id, Image.status.in_(FINISHED))
        .order_by(Image.sha256)
    ).all()
    if len(images) < 2:
        raise HTTPException(422, "Dibutuhkan minimal 2 gambar yang sudah selesai dilabeli")
    rng = random.Random(body.seed)
    # Diambil merata dari setiap kondisi, supaya kondisi yang jarang ikut teruji.
    grouped: dict[str, list[Image]] = {}
    for image in images:
        state = "" if image.blur is None else condition(
            (image.brightness, image.blur), project.dark_below, project.blur_above)
        grouped.setdefault(state, []).append(image)
    chosen = []
    for state in sorted(grouped):
        members = grouped[state]
        chosen += rng.sample(members, max(1, round(len(members) * body.percent / 100)))
    rng.shuffle(chosen)
    last = session.exec(select(func.max(Relabel.round))).one() or 0
    for image in chosen:
        original = [
            {**box.model_dump(), "track": None, "keyframe": True} for box in read_boxes(session, image.id)]
        session.add(Relabel(
            project_id=project.id, image_id=image.id, round=last + 1, annotator=body.annotator,
            original=original, boxes=[],
        ))
        session.flush()
    session.commit()
    return round_out(session, project, last + 1)


@router.delete("/projects/{project_id}/rounds/{number}", status_code=204)
def delete_round(project: ProjectDep, number: int, session: SessionDep) -> None:
    session.exec(delete(Relabel).where(Relabel.project_id == project.id, Relabel.round == number))
    session.commit()


@router.get("/projects/{project_id}/rounds/{number}.csv")
def download_round(project: ProjectDep, number: int, session: SessionDep) -> Response:
    data = round_out(session, project, number)
    output = io.StringIO()
    table = csv.writer(output)
    table.writerow(["file", "kondisi", "cocok", "hanya_label_pertama", "hanya_label_kedua"])
    for item in data.items:
        if item.finished:
            table.writerow([
                item.file_name, item.condition or "", item.matched, item.only_first, item.only_second])
    table.writerow([])
    table.writerow([
        "ringkasan", "gambar", "cocok", "hanya_pertama", "hanya_kedua", "f1", "f1_bawah_95", "f1_atas_95",
        "iou_rata2", "kesamaan_kelas", "kappa"])
    for name, item in (("semua", data.overall), *data.by_condition.items()):
        values = [item.f1, *(item.interval or (None, None)), item.mean_iou, item.class_agreement, item.kappa]
        table.writerow([
            name, item.images, item.matched, item.only_first, item.only_second,
            *("" if value is None else round(value, 4) for value in values)])
    return Response(
        "\ufeff" + output.getvalue(), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="uji-konsistensi-{number}.csv"'})


@router.get("/relabels/{relabel_id}")
def read_relabel(relabel_id: int, session: SessionDep) -> ImageDetail:
    """Bentuknya sama dengan gambar biasa, dengan ID negatif. Label pertama tidak disertakan."""
    row = find(session, Relabel, relabel_id, "Uji")
    image = session.get(Image, row.image_id)
    return ImageDetail(**{
        **image.model_dump(), "id": -row.id, "status": row.status, "version": row.version,
        # Diperlakukan sebagai foto, supaya frame lain tidak memberi petunjuk.
        "video_id": None, "timestamp_ms": None, "scan": None,
        "ignore_areas": areas_of(session, image), "boxes": row.boxes,
    })


@router.get("/relabels/{relabel_id}/file")
def read_relabel_file(relabel_id: int, session: SessionDep, settings: SettingsDep) -> FileResponse:
    return read_image_file(find(session, Relabel, relabel_id, "Uji").image_id, session, settings)


@router.put("/relabels/{relabel_id}/annotations")
def save_relabel(relabel_id: int, body: AnnotationSave, session: SessionDep) -> SaveResult:
    row = find(session, Relabel, relabel_id, "Uji")
    image = session.get(Image, row.image_id)
    changed = session.exec(
        update(Relabel).where(Relabel.id == row.id, Relabel.version == body.version)
        .values(version=Relabel.version + 1)
    )
    if changed.rowcount == 0:
        raise HTTPException(409, "Gambar ini sudah diubah di tempat lain")
    allowed = set(session.exec(
        select(LabelClass.id).where(LabelClass.project_id == image.project_id)).all())
    boxes = []
    for box in body.boxes:
        clipped = clip_box(box.x, box.y, box.w, box.h, image.width, image.height)
        if clipped is None or box.class_id not in allowed:
            raise HTTPException(422, "Ada box tanpa luas, di luar gambar, atau dengan kelas yang sudah dihapus")
        boxes.append({
            **box.model_dump(), **dict(zip("xywh", clipped, strict=True)), "track": None, "keyframe": True})
    row.boxes = boxes
    row.status = settle_status(body.status, len(boxes))
    session.commit()
    return SaveResult(version=body.version + 1, status=row.status, boxes=boxes)


# --- Dataset YOLO ---


class FolderSource(BaseModel):
    folder: str


def run_dataset_import(action) -> ImportReport:
    try:
        return action()
    except DatasetError as error:
        raise HTTPException(422, str(error)) from error


@router.post("/projects/{project_id}/import/zip")
def import_yolo_zip(
    project: ProjectDep, file: UploadFile, session: SessionDep, settings: SettingsDep
) -> ImportReport:
    def action():
        with extracted(file.file, settings) as folder:
            return import_dataset(session, settings, project, folder)

    return run_dataset_import(action)


@router.post("/projects/{project_id}/import/folder")
def import_yolo_folder(
    project: ProjectDep, body: FolderSource, session: SessionDep, settings: SettingsDep
) -> ImportReport:
    folder = Path(body.folder.strip().strip('"')).expanduser()
    if not body.folder.strip() or not folder.is_absolute() or not folder.is_dir():
        raise HTTPException(422, "Folder tidak ditemukan. Tulis alamatnya secara lengkap")
    return run_dataset_import(lambda: import_dataset(session, settings, project, folder))


@router.post("/projects/{project_id}/export", status_code=202)
def export_project(
    project: ProjectDep, body: ExportOptions, request: Request, session: SessionDep,
    settings: SettingsDep, jobs: JobsDep,
) -> Job:
    # Kesalahan yang sudah pasti disampaikan sekarang, bukan setelah pekerjaannya mengantre.
    try:
        select_images(session, project, body)
    except DatasetError as error:
        raise HTTPException(422, str(error)) from error
    engine, project_id = request.app.state.engine, project.id

    def work(job: Job) -> str:
        with Session(engine, expire_on_commit=False) as own:
            try:
                report = export_dataset(own, settings, own.get(Project, project_id), body, job)
            except DatasetError as error:
                raise JobError(str(error)) from error
            except OSError as error:
                raise JobError(f"Gagal menulis ekspor: {error.strerror or error}") from error
        job.result = report.model_dump()
        return "Ekspor selesai" if report.ok else "Ekspor dihentikan"

    return start_job(jobs, "export", project_id, None, work)


@router.get("/projects/{project_id}/export.zip")
def download_export(project: ProjectDep, settings: SettingsDep) -> FileResponse:
    path = settings.project_dir(project.id) / "export.zip"
    if not path.is_file():
        raise HTTPException(404, "Belum ada hasil ekspor")
    name = re.sub(r"[^\w.-]+", "-", project.name).strip("-.") or "dataset"
    return FileResponse(path, filename=f"{name}-yolo26.zip", headers={"Cache-Control": "no-store"})
