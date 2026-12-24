"""Pedoman pelabelan kerusakan daun jagung, dan pemeriksaan rencana petaknya.

Angka di sini adalah target awal, bukan standar baku. Isi pedoman yang dibaca pelabel ada di
frontend/src/guide/.
"""

import re
from collections import Counter, defaultdict
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints
from sqlmodel import Session, select

from .exporter import EXPORTED
from .models import Annotation, Image, LabelClass, Project, Video
from .quality import CONDITIONS, condition
from .tiling import scan_complete
from .yolo import SPLITS

CORN = "jagung"
# Proyek latihan memakai pedoman yang sama, tetapi isinya boleh diulang dari awal.
PRACTICE = "latihan"
PRACTICE_NAME = "Latihan melabeli"
PRACTICE_IMAGES = ("daun-rusak.jpg", "daun-kuning.jpg")
MIN_SIDE = 12
CLASSES = (
    ("lubang", "#ff7a1a",
     "Jaringan daun hilang dan seluruh kelilingnya masih daun. Bila bukaannya sampai ke tepi, pakai tepi_rusak."),
    ("tepi_rusak", "#35b6ff",
     "Tepi daun terpotong, bergerigi, atau termakan. Robekan lurus tanpa jaringan hilang tidak dilabeli."),
    ("jendela", "#ff5fd2",
     "Bercak pucat atau tembus cahaya, lapisan daun masih ada. Bila sudah tembus, pakai lubang."),
)

PLOTS = 15
FIELDS = 3
PLOTS_PER_SPLIT = {"train": 10, "val": 2, "test": 3}
BOXES_PER_CLASS = 300
MIN_F1, MIN_IOU, MIN_KAPPA = 0.8, 0.7, 0.6

_PLOT = re.compile(r"(?<![A-Za-z0-9])L(\d{1,4})_P(\d{1,4})(?![A-Za-z0-9])", re.IGNORECASE)
_LIGHT = {"pagi": "terang", "siang": "terang", "terang": "terang", "senja": "gelap", "gelap": "gelap"}


class VideoNotes(BaseModel):
    """Catatan lapangan. Isinya sama dengan daftar periksa di protokol pengambilan data."""

    # Jarak kamera ke tajuk, bukan ke tanah.
    distance_cm: int | None = Field(default=None, ge=1, le=50_000)
    speed: float | None = Field(default=None, ge=0, le=50, allow_inf_nan=False)
    # 1000 berarti 1/1000 detik.
    shutter: int | None = Field(default=None, ge=1, le=100_000)
    iso: int | None = Field(default=None, ge=1, le=1_000_000)
    wind: Literal["tenang", "lemah", "sedang", "kencang"] | None = None
    weather: Literal["cerah", "berawan", "mendung"] | None = None
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


def plot_from_name(name: str) -> str | None:
    """L1_P03_20270110_senja_kabur_150cm.mp4 berasal dari petak L1_P03."""
    found = _PLOT.search(name)
    return f"L{int(found[1])}_P{int(found[2]):02d}" if found else None


def clean_group(name: str) -> str:
    """l1_p3 dan L1_P03 adalah petak yang sama; dua ejaan akan memecahnya ke dua split."""
    return plot_from_name(name) if _PLOT.fullmatch(name) else name


def intent_from_name(name: str) -> tuple[str | None, str | None, int | None]:
    """(terang/gelap, tajam/kabur, jarak dalam cm) yang ditulis saat merekam."""
    if plot_from_name(name) is None:
        return None, None, None
    words = re.split(r"[_\s.\-]+", name.lower())
    light = next((_LIGHT[word] for word in words if word in _LIGHT), None)
    focus = next((word for word in words if word in ("tajam", "kabur")), None)
    distance = next((int(word[:-2]) for word in words if re.fullmatch(r"\d{1,6}cm", word)), None)
    return light, focus, distance


def apply_guide(session: Session, project: Project) -> None:
    """Tambahkan yang belum ada. Kelas, label, dan kelompok yang sudah diisi tidak diubah."""
    project.guide = CORN
    project.min_side = project.min_side or MIN_SIDE
    existing = {
        label.name: label
        for label in session.exec(select(LabelClass).where(LabelClass.project_id == project.id))
    }
    position = len(existing)
    for name, color, description in CLASSES:
        if label := existing.get(name):
            label.description = label.description or description
            continue
        session.add(LabelClass(
            project_id=project.id, name=name, color=color, description=description, position=position))
        position += 1
    for model in (Video, Image):
        query = select(model).where(model.project_id == project.id, model.split_group.is_(None))
        if model is Image:
            query = query.where(Image.video_id.is_(None))
        for row in session.exec(query):
            row.split_group = plot_from_name(row.file_name)


def is_small(geometry: dict, min_side: int) -> bool:
    return min(geometry["w"], geometry["h"]) < min_side


def small_boxes(session: Session, project: Project) -> list[Annotation]:
    """Kotak pasti yang sisi pendeknya di bawah batas proyek."""
    if not project.min_side:
        return []
    rows = session.exec(
        select(Annotation).join(Image)
        .where(Image.project_id == project.id, Annotation.uncertain.is_(False)))
    return [row for row in rows if is_small(row.geometry, project.min_side)]


class Plot(BaseModel):
    name: str
    split: Literal["train", "val", "test"] | None
    videos: int = 0
    robustness: int = 0
    photos: int = 0
    images: int = 0
    ready: int = 0
    objects: int = 0
    conditions: dict[str, int]


class PlanCheck(BaseModel):
    ok: bool
    title: str
    detail: str


class Plan(BaseModel):
    plots: list[Plot]
    locked: bool
    # Video dan foto yang belum punya petak, jadi belum bisa masuk ke split mana pun.
    loose_videos: list[str]
    loose_photos: int
    small: int
    # Kotak pasti di gambar siap ekspor: class_counts["train"]["lubang"].
    class_counts: dict[str, dict[str, int]]
    checks: list[PlanCheck]


def _join(names, limit: int = 6) -> str:
    names = list(names)
    more = f", dan {len(names) - limit} lainnya" if len(names) > limit else ""
    return ", ".join(names[:limit]) + more


def read_plan(session: Session, project: Project, agreement: dict | None) -> Plan:
    """`agreement` adalah ringkasan uji label terakhir yang sudah selesai."""
    videos = {v.id: v for v in session.exec(select(Video).where(Video.project_id == project.id))}
    images = session.exec(select(Image).where(Image.project_id == project.id)).all()
    labels = {
        label.id: label.name for label in
        session.exec(select(LabelClass).where(LabelClass.project_id == project.id)
                     .order_by(LabelClass.position))}
    boxes: dict[int, Counter] = defaultdict(Counter)
    for image_id, class_id in session.exec(
        select(Annotation.image_id, Annotation.class_id).join(Image)
        .where(Image.project_id == project.id, Annotation.uncertain.is_(False))
    ):
        boxes[image_id][class_id] += 1

    splits = project.splits or {}
    plots: dict[str, Plot] = {}

    def plot(name: str) -> Plot:
        return plots.setdefault(name, Plot(
            name=name, split=splits.get(name), conditions=dict.fromkeys(CONDITIONS, 0)))

    for video in videos.values():
        if video.split_group:
            plot(video.split_group).videos += not video.robustness
            plot(video.split_group).robustness += video.robustness
    class_counts = {split: dict.fromkeys(labels.values(), 0) for split in SPLITS}
    measured: dict[int, Counter] = defaultdict(Counter)
    loose_photos = 0
    for image in images:
        video = videos.get(image.video_id)
        group = video.split_group if video else image.split_group
        state = None if image.blur is None else condition(
            (image.brightness, image.blur), project.dark_below, project.blur_above)
        if video and state:
            measured[video.id][state] += 1
        if video is None and group is None:
            loose_photos += 1
        # Video uji ketahanan dilaporkan terpisah, jadi tidak ikut mengisi kondisi petak.
        if group is None or (video and video.robustness):
            continue
        item = plot(group)
        item.photos += video is None
        item.images += 1
        item.objects += boxes[image.id].total()
        if state:
            item.conditions[state] += 1
        if image.status in EXPORTED:
            item.ready += 1
            if item.split:
                for class_id, count in boxes[image.id].items():
                    class_counts[item.split][labels[class_id]] += count
    ordered = sorted(plots.values(), key=lambda p: [
        int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", p.name)])
    # Petak yang hanya berisi video uji ketahanan tidak membutuhkan split.
    main = [p for p in ordered if p.videos or p.photos]
    small = len(small_boxes(session, project))
    loose_videos = sorted(v.file_name for v in videos.values() if not v.split_group and not v.robustness)
    return Plan(
        plots=ordered, locked=project.splits_locked, loose_videos=loose_videos, loose_photos=loose_photos,
        small=small, class_counts=class_counts,
        checks=_checks(
            project, main, videos, images, measured, class_counts, loose_videos, loose_photos, small,
            agreement),
    )


def _checks(
    project, plots, videos, images, measured, class_counts, loose_videos, loose_photos, small, agreement,
) -> list[PlanCheck]:
    checks = []

    def add(ok: bool, title: str, detail: str) -> None:
        checks.append(PlanCheck(ok=bool(ok), title=title, detail=detail))

    fields = {int(found[1]) for p in plots if (found := _PLOT.search(p.name))}
    add(len(plots) >= PLOTS, "Jumlah petak", f"{len(plots)} dari {PLOTS} petak")
    add(len(fields) >= FIELDS, "Jumlah lahan",
        f"{len(fields)} dari {FIELDS} lahan, dibaca dari nama petak seperti L1_P03")
    loose = [f"{len(loose_videos)} video"] * bool(loose_videos) + [f"{loose_photos} foto"] * bool(loose_photos)
    add(not loose, "Semua data punya petak",
        f"{' dan '.join(loose)} belum punya petak" if loose else "Lengkap")

    lacking = [p.name for p in plots if not all(p.conditions.values())]
    add(plots and not lacking, "Keempat kondisi di setiap petak",
        "Belum ada petak" if not plots else f"Belum lengkap: {_join(lacking)}" if lacking else "Lengkap")

    wrong = []
    distances = defaultdict(list)
    for video in videos.values():
        light, focus, distance = intent_from_name(video.file_name)
        distance = (video.notes or {}).get("distance_cm") or distance
        if distance and not video.robustness:
            distances[distance].append(video.file_name)
        if total := measured[video.id].total():
            dark = sum(n for state, n in measured[video.id].items() if state.startswith("gelap"))
            blurred = sum(n for state, n in measured[video.id].items() if state.endswith("kabur"))
            if (light and (light == "gelap") != (dark * 2 > total)) or (
                focus and (focus == "kabur") != (blurred * 2 > total)
            ):
                wrong.append(video.file_name)
    add(not wrong, "Hasil ukur sesuai rencana rekaman",
        f"Sebagian besar frame tidak sesuai nama filenya: {_join(wrong, 3)}" if wrong
        else "Tidak ada video yang bertentangan dengan nama filenya")
    silent = sorted(v.file_name for v in videos.values() if not v.notes)
    if videos:
        add(not silent, "Catatan lapangan",
            f"{len(silent)} dari {len(videos)} video belum punya catatan. Isi selagi masih ingat"
            if silent else "Semua video punya catatan")
    add(len(distances) <= 1, "Ketinggian video utama seragam",
        f"Ada {_join(f'{d} cm' for d in sorted(distances))}. Tandai yang berbeda sebagai uji ketahanan"
        if len(distances) > 1 else f"{next(iter(distances))} cm" if distances
        else "Belum ada jarak di catatan lapangan atau nama file")

    counts = Counter(p.split for p in plots)
    unset = [p.name for p in plots if p.split is None]
    summary = ", ".join(f"{counts[name]} {name}" for name in SPLITS)
    target = ", ".join(f"{PLOTS_PER_SPLIT[name]} {name}" for name in SPLITS)
    add(plots and not unset and all(counts[name] >= PLOTS_PER_SPLIT[name] for name in SPLITS),
        "Pembagian petak",
        f"{summary}. Target {target}" + (f". Belum dibagi: {_join(unset)}" if unset else ""))
    add(project.splits_locked, "Pembagian dikunci",
        "Terkunci" if project.splits_locked else "Kunci sebelum training pertama")
    seen = {state for p in plots if p.split == "test" for state, n in p.conditions.items() if n}
    missing = [state for state in CONDITIONS if state not in seen]
    add(not missing, "Test memuat keempat kondisi",
        f"Belum ada: {', '.join(missing)}" if missing else "Lengkap")
    leaked = sorted({
        v.split_group for v in videos.values()
        if v.robustness and v.split_group and (project.splits or {}).get(v.split_group) in ("train", "val")})
    if any(v.robustness for v in videos.values()):
        add(not leaked, "Uji ketahanan terpisah dari train",
            f"Petaknya ada di train atau val: {_join(leaked)}" if leaked else "Terpisah")

    few = [f"{name} {count}" for name, count in class_counts["train"].items() if count < BOXES_PER_CLASS]
    add(class_counts["train"] and not few, "Contoh per kelas di train",
        f"Target {BOXES_PER_CLASS} kotak. Baru: {', '.join(few)}. Bila tetap kurang, gabungkan kelasnya"
        if few else f"Semua kelas punya minimal {BOXES_PER_CLASS} kotak" if class_counts["train"]
        else "Belum ada kelas")
    if project.min_side:
        add(not small, f"Kotak di bawah {project.min_side} piksel ditandai ragu",
            f"{small} kotak kecil masih dianggap pasti" if small else "Sesuai")
    ready = [image for image in images if image.status in EXPORTED]
    unscanned = sum(not scan_complete(image.scan, image.width, image.height) for image in ready)
    add(ready and not unscanned, "Semua gambar disisir",
        "Belum ada gambar selesai" if not ready else f"{unscanned} dari {len(ready)} gambar selesai belum disisir"
        if unscanned else "Lengkap")

    if agreement is None:
        add(False, "Uji label", "Belum ada uji label yang selesai")
    else:
        # Kappa kosong berarti hanya ada satu kelas, jadi tidak ada yang bisa tertukar.
        values = (("F1", agreement["f1"], MIN_F1), ("IoU", agreement["mean_iou"], MIN_IOU),
                  ("kappa", agreement["kappa"], MIN_KAPPA))
        known = [(name, value, limit) for name, value, limit in values if value is not None]
        low = [name for name, value, limit in known if value < limit]
        text = ", ".join(f"{name} {value:.2f} (target {limit:.2f})".replace(".", ",") for name, value, limit in known)
        add(known and not low, "Uji label", text or "Tidak ada kotak yang bisa dibandingkan")
    return checks
