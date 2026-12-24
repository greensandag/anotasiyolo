"""Ekspor dataset detect: pilih gambar, bagi split, potong tile, tulis, lalu periksa."""

import csv
import json
import os
import random
import re
import shutil
import subprocess
import sys
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from importlib.util import find_spec
from pathlib import Path
from tempfile import mkdtemp
from typing import Literal

import numpy as np
from PIL import Image as Pillow
from pydantic import BaseModel, Field, model_validator
from sqlmodel import Session, select

from . import yolo
from .config import Settings
from .images import as_gray
from .jobs import Job
from .models import Annotation, Image, ImageStatus, LabelClass, Project, Video
from .quality import CONDITIONS, Quality, condition, mask_of, measure, measure_box
from .tiling import Tile, clip_to_tile, scan_complete, tiles_of

# Abu-abu netral, sama dengan warna bantalan Ultralytics.
FILL = 114
# Tile yang hampir seluruhnya area abaikan tidak berguna untuk training maupun pengujian.
MAX_IGNORED = 0.8

# Split yang dinilai pada gambar utuh. Tile-nya selalu lengkap, tidak seperti di train.
EVALUATED = ("val", "test", yolo.ROBUSTNESS)
SCRIPTS = ("evaluasi_per_kondisi.py", "evaluasi_gambar_utuh.py")

EXPORTED = (ImageStatus.DONE.value, ImageStatus.NO_OBJECTS.value)
WINDOWS_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)$", re.IGNORECASE)


class ExportOptions(BaseModel):
    # plan: split yang ditentukan pengguna untuk setiap petak.
    split_mode: Literal["ratio", "source", "plan"] = "ratio"
    train: int = Field(default=70, ge=1, le=99)
    val: int = Field(default=20, ge=1, le=99)
    test: int = Field(default=10, ge=0, le=98)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)
    target: Literal["zip", "folder"] = "zip"
    folder: str = ""
    # 0 berarti gambar diekspor utuh.
    tile: int = Field(default=0, ge=0, le=4096)
    overlap: int = Field(default=20, ge=0, le=50)
    # Objek yang terpotong tepi tile hanya dilabeli jika minimal sekian persen luasnya terlihat.
    min_visible: int = Field(default=30, ge=1, le=100)
    # Tile kosong di train, sebagai persentase dari tile yang berisi objek.
    empty_tiles: int = Field(default=10, ge=0, le=1000)

    @model_validator(mode="after")
    def _sums_to_hundred(self):
        if self.train + self.val + self.test != 100:
            raise ValueError("Jumlah rasio harus 100")
        if 0 < self.tile < 160:
            raise ValueError("Ukuran tile minimal 160 piksel")
        return self


class SplitCount(BaseModel):
    images: int = 0
    groups: int = 0
    objects: int = 0


class Check(BaseModel):
    name: str
    state: Literal["ok", "failed", "skipped"]
    detail: str


class ExportReport(BaseModel):
    ok: bool
    splits: dict[str, SplitCount] = {}
    skipped: dict[str, int] = {}
    warnings: list[str] = []
    errors: list[str] = []
    checks: list[Check] = []
    # Jumlah gambar per split dan kondisi, misalnya conditions["test"]["gelap-kabur"].
    conditions: dict[str, dict[str, int]] = {}
    tile: int = 0
    location: str | None = None


def split_counts(total: int, ratios: dict[str, int]) -> dict[str, int]:
    """Bagi dengan sisa terbesar; tiap split berasio positif mendapat minimal satu gambar."""
    exact = {name: total * ratio / 100 for name, ratio in ratios.items()}
    counts = {name: int(value) for name, value in exact.items()}
    leftovers = sorted(ratios, key=lambda name: exact[name] - counts[name], reverse=True)
    for name in leftovers[: total - sum(counts.values())]:
        counts[name] += 1
    # Urutan ini mendahulukan train dan val, yang wajib ada bagi Ultralytics.
    for name in yolo.SPLITS:
        largest = max(counts, key=counts.get)
        if ratios.get(name) and counts[name] == 0 and counts[largest] > 1:
            counts[largest] -= 1
            counts[name] += 1
    return counts


def group_names(session: Session, images: list[Image], project_id: int) -> dict[int, str]:
    """Gambar dengan nama kelompok yang sama tidak boleh terpisah split."""
    videos = {
        video.id: video.split_group
        for video in session.exec(select(Video).where(Video.project_id == project_id))
    }
    names = {}
    for image in images:
        group = videos[image.video_id] if image.video_id else image.split_group
        if group:
            names[image.id] = f"kelompok:{group}"
        elif image.video_id:
            names[image.id] = f"video:{image.video_id}"
        else:
            names[image.id] = f"gambar:{image.sha256}"
    return names


def assign_groups(images: list[Image], groups: dict[int, str], options: ExportOptions) -> dict[int, str]:
    """Bagi kelompok utuh sedekat mungkin ke rasio. Kelompok terbesar ditempatkan lebih dulu."""
    sizes = Counter(groups[image.id] for image in images)
    if len(sizes) < 2:
        raise yolo.DatasetError(
            "Semua gambar siap ekspor berasal dari satu video atau kelompok. Train dan val harus "
            "berasal dari sumber berbeda supaya hasil evaluasinya jujur. Tambahkan video lain"
        )
    order = sorted(sizes)
    random.Random(options.seed).shuffle(order)
    order.sort(key=lambda name: -sizes[name])
    wanted = {name: getattr(options, name) * len(images) / 100 for name in yolo.SPLITS}
    active = [name for name in yolo.SPLITS if wanted[name]]
    filled, members = Counter(), defaultdict(list)
    for group in order:
        split = max(active, key=lambda name: (wanted[name] - filled[name]) / wanted[name] ** 0.5)
        filled[split] += sizes[group]
        members[split].append(group)
    for split in active:
        donor = max(active, key=lambda name: len(members[name]))
        if not members[split] and len(members[donor]) > 1:
            members[split].append(members[donor].pop())
    split_of_group = {group: split for split, names in members.items() for group in names}
    return {image.id: split_of_group[groups[image.id]] for image in images}


def assign_plan(
    images: list[Image], groups: dict[int, str], plan: dict[str, str], robust: set[int]
) -> dict[int, str]:
    """Split menurut rencana petak. `robust` berisi ID gambar uji ketahanan."""
    result, unset = {}, set()
    for image in images:
        split = plan.get(groups[image.id].removeprefix("kelompok:"))
        if not groups[image.id].startswith("kelompok:"):
            split = None
        if image.id in robust:
            if split in ("train", "val"):
                raise yolo.DatasetError(
                    f"Petak {groups[image.id].removeprefix('kelompok:')} dipakai untuk {split}, jadi videonya "
                    "tidak bisa menjadi uji ketahanan. Rekam dari petak test, atau batalkan tandanya")
            result[image.id] = yolo.ROBUSTNESS
        elif split is None:
            named = groups[image.id].startswith("kelompok:")
            unset.add(groups[image.id].removeprefix("kelompok:") if named else image.file_name)
        else:
            result[image.id] = split
    if unset:
        names = sorted(unset)
        more = f", dan {len(names) - 5} lainnya" if len(names) > 5 else ""
        raise yolo.DatasetError(
            f"Belum punya split: {', '.join(names[:5])}{more}. Tentukan petak dan splitnya di tab Petak")
    if empty := {"train", "val"} - set(result.values()):
        raise yolo.DatasetError(
            f"Belum ada gambar siap ekspor untuk {' dan '.join(sorted(empty))} menurut rencana petak")
    return result


def assign_splits(
    images: list[Image], groups: dict[int, str], options: ExportOptions
) -> dict[int, str]:
    if options.split_mode == "source":
        return {image.id: image.source_split or "train" for image in images}
    if len(set(groups.values())) < len(images):
        return assign_groups(images, groups, options)
    # Diurutkan dengan hash isi, supaya hasilnya tidak bergantung pada urutan impor.
    ordered = sorted(images, key=lambda image: image.sha256)
    random.Random(options.seed).shuffle(ordered)
    ratios = {name: getattr(options, name) for name in yolo.SPLITS}
    counts = split_counts(len(ordered), ratios)
    names = [name for name in yolo.SPLITS for _ in range(counts[name])]
    return {image.id: name for image, name in zip(ordered, names, strict=True)}


def _safe_stem(name: str) -> str:
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(name).stem).strip(" .") or "gambar"
    return f"{stem}_" if WINDOWS_RESERVED.match(stem) else stem[:150]


def unique_stems(images: list[Image]) -> dict[int, str]:
    """a.jpg dan a.png akan berbagi a.txt, jadi nama dasarnya harus unik."""
    taken: set[str] = set()
    result = {}
    for image in images:
        base = stem = _safe_stem(image.file_name)
        number = 2
        while stem.lower() in taken:
            stem = f"{base}_{number}"
            number += 1
        taken.add(stem.lower())
        result[image.id] = stem
    return result


def _ultralytics_check(yaml_path: Path, settings: Settings) -> Check:
    name = "check_det_dataset (Ultralytics)"
    if find_spec("ultralytics") is None:
        return Check(
            name=name, state="skipped",
            detail="Ultralytics tidak terpasang. Tidak wajib: format label sudah diperiksa aplikasi",
        )
    # Proses terpisah: PyTorch tidak ikut dimuat di server, dan galatnya tidak menular.
    code = (
        "import sys\n"
        "from ultralytics.data.utils import check_det_dataset\n"
        "data = check_det_dataset(sys.argv[1], autodownload=False)\n"
        "assert data['path'].resolve() == __import__('pathlib').Path(sys.argv[1]).resolve().parent\n"
    )
    config_dir = settings.data_dir / "ultralytics"
    config_dir.mkdir(exist_ok=True)
    environment = {
        **os.environ, "YOLO_AUTOINSTALL": "false", "YOLO_OFFLINE": "true",
        "YOLO_CONFIG_DIR": str(config_dir), "PYTHONIOENCODING": "utf-8",
    }
    try:
        result = subprocess.run(
            [sys.executable, "-c", code, str(yaml_path)], cwd=settings.data_dir, env=environment,
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
        )
    except subprocess.TimeoutExpired:
        return Check(name=name, state="failed", detail="Tidak selesai dalam 3 menit")
    if result.returncode:
        lines = result.stderr.strip().splitlines()
        return Check(name=name, state="failed", detail=lines[-1] if lines else "Gagal")
    return Check(name=name, state="ok", detail="Dataset diterima")


def _prepare_target(options: ExportOptions) -> Path:
    target = Path(options.folder.strip()).expanduser()
    if not options.folder.strip() or not target.is_absolute():
        raise yolo.DatasetError("Tulis alamat folder tujuan secara lengkap")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise yolo.DatasetError("Folder tujuan sudah berisi. Pilih folder baru atau kosong")
    if not target.parent.is_dir():
        raise yolo.DatasetError(f"Folder {target.parent} tidak ditemukan")
    return target


def _write_zip(source: Path, target: Path) -> None:
    temporary = target.with_suffix(".tmp")
    with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
        for path in sorted(source.rglob("*")):
            if path.is_file():
                packed = path.suffix in (".jpg", ".png", ".webp")
                archive.write(
                    path, path.relative_to(source).as_posix(),
                    zipfile.ZIP_STORED if packed else zipfile.ZIP_DEFLATED,
                )
    temporary.replace(target)


@dataclass
class Entry:
    """Satu file gambar di dataset hasil: gambar utuh atau satu tile."""

    stem: str
    split: str
    width: int
    height: int
    tile: Tile | None = None
    # (indeks kelas, x, y, w, h) dalam piksel gambar hasil.
    boxes: list[tuple] = field(default_factory=list)
    # (x, y, w, h) yang ditutup: objek ragu dan potongan objek yang terlalu sedikit terlihat.
    covered: list[tuple] = field(default_factory=list)
    has_area: bool = False

    def suffix(self, source: str) -> str:
        """Gambar yang diubah ditulis ulang; selain JPEG menjadi PNG supaya tidak rusak."""
        if self.tile is None and not self.covered and not self.has_area:
            return source
        return ".jpg" if source == ".jpg" else ".png"


@dataclass
class Selection:
    classes: list[LabelClass]
    images: list[Image]
    skipped: dict[str, int]
    groups: dict[int, str]
    split_of: dict[int, str]
    # Gambar uji ketahanan yang tidak ikut, karena hanya didukung oleh rencana petak.
    left_out: int = 0


def select_images(session: Session, project: Project, options: ExportOptions) -> Selection:
    """Pilih gambar dan split. Melempar DatasetError jika ekspornya tidak mungkin."""
    if options.target == "folder":
        _prepare_target(options)
    classes = session.exec(
        select(LabelClass).where(LabelClass.project_id == project.id).order_by(LabelClass.position)
    ).all()
    everything = session.exec(
        select(Image).where(Image.project_id == project.id).order_by(Image.id)
    ).all()
    images = [image for image in everything if image.status in EXPORTED]
    robust_videos = set(session.exec(
        select(Video.id).where(Video.project_id == project.id, Video.robustness.is_(True))))
    robust = {image.id for image in images if image.video_id in robust_videos}
    planned = options.split_mode == "plan"
    if not planned:
        images = [image for image in images if image.id not in robust]
    skipped = Counter(image.status for image in everything if image.status not in EXPORTED)
    if not classes:
        raise yolo.DatasetError("Proyek belum memiliki kelas")
    if len(images) < 2:
        raise yolo.DatasetError(
            "Dibutuhkan minimal 2 gambar berstatus selesai atau tanpa objek (untuk train dan val)"
        )
    groups = group_names(session, images, project.id)
    split_of = (
        assign_plan(images, groups, project.splits or {}, robust) if planned
        else assign_splits(images, groups, options))
    return Selection(
        list(classes), images, dict(skipped), groups, split_of, 0 if planned else len(robust))


def plan_entries(
    selection: Selection, boxes: dict[int, list[tuple]], uncertain: dict[int, list[tuple]],
    areas: dict[int, list | None], options: ExportOptions, report: ExportReport,
) -> dict[int, list[Entry]]:
    """Tentukan semua file hasil dan labelnya, tanpa membuka gambarnya."""
    stems = unique_stems(selection.images)
    planned: dict[int, list[Entry]] = {}
    lost = never_whole = cut = hidden = blocked = 0
    for image in selection.images:
        split, stem = selection.split_of[image.id], stems[image.id]
        ignored = mask_of(areas[image.id], image.width, image.height)
        if ignored is not None:
            def visible_enough(box, ignored=ignored):
                x, y, w, h = box[-4:]
                part = ignored[int(y) : max(int(y) + 1, round(y + h)), int(x) : max(int(x) + 1, round(x + w))]
                return part.mean() < 0.5

            kept = [box for box in boxes[image.id] if visible_enough(box)]
            hidden += len(boxes[image.id]) - len(kept)
            boxes[image.id] = kept
        if not options.tile or max(image.width, image.height) <= options.tile:
            planned[image.id] = [
                Entry(stem, split, image.width, image.height, boxes=list(boxes[image.id]),
                      covered=list(uncertain[image.id]), has_area=ignored is not None)]
            continue
        entries = [
            Entry(f"{stem}_x{tile.x}_y{tile.y}", split, tile.w, tile.h, tile)
            for tile in tiles_of(image.width, image.height, options.tile, options.overlap / 100)
        ]
        if ignored is not None:
            useful = []
            for entry in entries:
                x, y, w, h = entry.tile
                part = ignored[y : y + h, x : x + w].mean()
                entry.has_area = part > 0
                if part <= MAX_IGNORED:
                    useful.append(entry)
            blocked += len(entries) - len(useful)
            entries = useful
        for box in uncertain[image.id]:
            for entry in entries:
                if clipped := clip_to_tile(box, entry.tile):
                    entry.covered.append(clipped[0])
        for index, *box in boxes[image.id]:
            best = 0.0
            for entry in entries:
                clipped = clip_to_tile(tuple(box), entry.tile)
                if clipped is None:
                    continue
                part, visible = clipped
                best = max(best, visible)
                if visible >= options.min_visible / 100:
                    entry.boxes.append((index, *part))
                else:
                    entry.covered.append(part)
                    cut += 1
            lost += best < options.min_visible / 100
            never_whole += best < 0.999
        planned[image.id] = entries

    if options.tile:
        # Tile kosong hanya dikurangi di train. Val dan test dibiarkan utuh, supaya deteksi
        # palsu di area kosong tetap ikut dinilai.
        train = [e for entries in planned.values() for e in entries if e.split == "train" and e.tile]
        empty = [entry for entry in train if not entry.boxes]
        keep = round((len(train) - len(empty)) * options.empty_tiles / 100)
        if keep < len(empty):
            chosen = {id(e) for e in random.Random(options.seed).sample(empty, keep)}
            dropped = {id(entry) for entry in empty} - chosen
            for image_id, entries in planned.items():
                planned[image_id] = [entry for entry in entries if id(entry) not in dropped]
            report.warnings.append(f"{len(dropped)} tile kosong di train tidak disertakan")
        if lost:
            report.errors.append(
                f"{lost} objek tidak masuk ke tile mana pun. Perbesar tile atau turunkan batas terlihat")
        if never_whole:
            report.warnings.append(
                f"{never_whole} objek tidak pernah tampil utuh di satu tile. Perbesar tile atau "
                "tumpang tindihnya jika jumlahnya banyak")
        if cut:
            report.warnings.append(
                f"{cut} potongan objek di tepi tile ditutup dan tidak dilabeli, karena terlihat "
                f"kurang dari {options.min_visible}%")
        if blocked:
            report.warnings.append(f"{blocked} tile yang hampir seluruhnya area abaikan tidak disertakan")
    if hidden:
        report.warnings.append(f"{hidden} objek di dalam area abaikan tidak disertakan")
    return planned


def _cover(entry: Entry, ignored: np.ndarray | None) -> np.ndarray:
    """Piksel yang ditutup di gambar hasil ini."""
    mask = np.zeros((entry.height, entry.width), bool)
    for x, y, w, h in entry.covered:
        mask[int(y) : int(np.ceil(y + h)), int(x) : int(np.ceil(x + w))] = True
    # Objek yang pasti tidak boleh ikut tertutup oleh objek ragu di sebelahnya.
    for _, x, y, w, h in entry.boxes:
        mask[int(y) : int(np.ceil(y + h)), int(x) : int(np.ceil(x + w))] = False
    return mask if ignored is None else mask | ignored


def _write_image(
    source: Path, entries: list[Entry], areas: list | None, staging: Path
) -> tuple[Quality | None, list[tuple[Quality, list[Quality]]]]:
    """Tulis semua file hasil dari satu gambar, lalu ukur kualitas gambar utuhnya dan setiap hasilnya."""
    with Pillow.open(source) as picture:
        picture.load()
        gray = as_gray(picture)
        everywhere = mask_of(areas, *picture.size)
        whole = measure(gray, everywhere) if entries[0].split in EVALUATED else None
        measured = []
        for entry in entries:
            folder = staging / "images" / entry.split
            region, part, ignored = gray, picture, everywhere
            if entry.tile is not None:
                x, y, w, h = entry.tile
                region = gray[y : y + h, x : x + w]
                part = picture.crop((x, y, x + w, y + h))
                ignored = everywhere[y : y + h, x : x + w] if everywhere is not None else None
            name = f"{entry.stem}{entry.suffix(source.suffix)}"
            if entry.tile is None and part is picture and not entry.covered and not entry.has_area:
                shutil.copyfile(source, folder / name)
            else:
                mask = _cover(entry, ignored)
                if mask.any():
                    part = part.copy() if part.mode in ("RGB", "L") else part.convert("RGB")
                    fill = FILL if part.mode == "L" else (FILL,) * 3
                    part.paste(fill, mask=Pillow.fromarray(mask.astype(np.uint8) * 255))
                profile = picture.info.get("icc_profile")
                if name.endswith(".jpg"):
                    part.save(folder / name, quality=95, icc_profile=profile)
                else:
                    part.save(folder / name, compress_level=1, icc_profile=profile)
            measured.append((
                whole if whole and entry.tile is None else measure(region, ignored),
                [measure_box(region, *box) for _, *box in entry.boxes]))
    return whole, measured


def source_names(videos: list[Video]) -> dict[int, str]:
    """Nama file video, dibuat unik: drone sering memberi nama DJI_0001 di setiap kartu memori."""
    seen, names = Counter(), {}
    for video in sorted(videos, key=lambda video: video.id):
        seen[video.file_name] += 1
        number = seen[video.file_name]
        names[video.id] = video.file_name if number == 1 else f"{video.file_name} ({number})"
    return names


def _write_notes(
    staging: Path, videos: dict[int, Video], names: dict[int, str], images: list[Image],
    split_of: dict[int, str], boxes: dict[int, list[tuple]],
) -> None:
    """Satu baris per video: catatan lapangan di sebelah hasil ukurnya."""
    frames = defaultdict(list)
    for image in images:
        if image.video_id:
            frames[image.video_id].append(image)
    if not frames:
        return

    def mean(values, digits: int):
        known = [value for value in values if value is not None]
        return round(sum(known) / len(known), digits) if known else ""

    with (staging / "catatan_video.csv").open("w", newline="", encoding="utf-8-sig") as file:
        table = csv.writer(file)
        table.writerow([
            "sumber", "petak", "split", "jarak_tajuk_cm", "kecepatan_m_s", "shutter_1_per", "iso", "angin",
            "cuaca", "catatan", "pengambilan_frame", "frame", "objek", "kecerahan", "blur"])
        for video_id, group in sorted(frames.items()):
            video = videos[video_id]
            notes = video.notes or {}
            table.writerow([
                names[video_id], video.split_group or "", split_of[group[0].id],
                *(notes.get(key, "") for key in ("distance_cm", "speed", "shutter", "iso", "wind", "weather", "text")),
                "otomatis" if video.picked else "jarak tetap", len(group),
                sum(len(boxes[image.id]) for image in group),
                mean((image.brightness for image in group), 2), mean((image.blur for image in group), 4)])


def _whole_image(
    image: Image, entries: list[Entry], boxes: list[tuple], quality: Quality, source: str, stem: str,
    limits: tuple[float, float],
) -> dict:
    """Label dan letak tile satu gambar utuh, untuk evaluasi_gambar_utuh.py."""
    suffix = Path(image.stored_path).suffix
    tiles = [
        {"file": f"{entry.stem}{entry.suffix(suffix)}",
         **(entry.tile or Tile(0, 0, image.width, image.height))._asdict()}
        for entry in entries]
    return {
        "file": stem, "split": entries[0].split, "sumber": source, "kondisi": condition(quality, *limits),
        "kecerahan": quality.brightness, "blur": quality.blur, "lebar": image.width, "tinggi": image.height,
        # [kelas, x, y, w, h] dalam piksel gambar asli.
        "kotak": [[index, *(round(value, 2) for value in box)] for index, *box in boxes], "tile": tiles}


def _write_tables(
    staging: Path, project: Project, classes: list[LabelClass], records: list[tuple], report: ExportReport
) -> None:
    """Daftar kondisi, data yaml per kondisi, dan tabel kualitas untuk analisis."""
    names = [label.name for label in classes]
    limits = (project.dark_below, project.blur_above)
    lists: dict[tuple[str, str], list[str]] = defaultdict(list)
    with (
        (staging / "kualitas_gambar.csv").open("w", newline="", encoding="utf-8-sig") as image_file,
        (staging / "kualitas_box.csv").open("w", newline="", encoding="utf-8-sig") as box_file,
    ):
        image_table, box_table = csv.writer(image_file), csv.writer(box_file)
        image_table.writerow(
            ["file", "split", "sumber", "lebar", "tinggi", "objek", "kecerahan", "blur", "kondisi"])
        box_table.writerow(
            ["file", "split", "kelas", "lebar_px", "tinggi_px", "kecerahan", "blur", "kondisi"])
        for file, source, entry, quality, box_qualities in records:
            state = condition(quality, *limits)
            lists[entry.split, state].append(file)
            image_table.writerow([
                file, entry.split, source, entry.width, entry.height, len(entry.boxes), *quality, state])
            for (index, _, _, w, h), box_quality in zip(entry.boxes, box_qualities, strict=True):
                box_table.writerow([
                    file, entry.split, names[index], round(w, 1), round(h, 1), *box_quality,
                    condition(box_quality._replace(brightness=quality.brightness), *limits)])
    report.conditions = {
        split: {state: len(lists[split, state]) for state in CONDITIONS} for split in yolo.SPLITS}
    for state in CONDITIONS:
        splits = {"train": "images/train", "val": "images/val"}
        for split in ("val", "test"):
            files = lists[split, state]
            if not files:
                continue
            # Diawali './' supaya Ultralytics membacanya relatif terhadap file daftar ini.
            text = "".join(f"./images/{split}/{file}\n" for file in sorted(files))
            (staging / f"{split}-{state}.txt").write_text(text, encoding="utf-8", newline="\n")
            splits[split] = f"{split}-{state}.txt"
        if len(splits) == 3 or splits["val"] != "images/val":
            yolo.write_yaml(staging, names, splits, f"data-{state}.yaml")
    if any(split == yolo.ROBUSTNESS for split, _ in lists):
        folder = f"images/{yolo.ROBUSTNESS}"
        # Hanya untuk evaluasi. 'val' wajib ada, jadi keduanya menunjuk ke folder yang sama.
        yolo.write_yaml(
            staging, names, {"train": "images/train", "val": folder, "test": folder},
            f"data-{yolo.ROBUSTNESS}.yaml")
    for script in SCRIPTS:
        shutil.copyfile(Path(__file__).with_name(script), staging / script)


def export_dataset(
    session: Session, settings: Settings, project: Project, options: ExportOptions, job: Job
) -> ExportReport:
    selection = select_images(session, project, options)
    target = _prepare_target(options) if options.target == "folder" else None
    classes, images = selection.classes, selection.images
    index_of = {label.id: index for index, label in enumerate(classes)}
    boxes: dict[int, list[tuple]] = defaultdict(list)
    uncertain: dict[int, list[tuple]] = defaultdict(list)
    class_of: list[int] = [label.id for label in classes]
    sizes = {image.id: (image.width, image.height) for image in images}
    report = ExportReport(ok=False, skipped=selection.skipped, tile=options.tile)
    duplicates = 0
    seen: dict[int, set[str]] = defaultdict(set)
    for image_id, class_id, g, doubtful in session.exec(
        select(Annotation.image_id, Annotation.class_id, Annotation.geometry, Annotation.uncertain)
        .join(Image).where(Image.project_id == project.id).order_by(Annotation.id)
    ):
        if image_id not in sizes:
            continue
        if doubtful:
            uncertain[image_id].append((g["x"], g["y"], g["w"], g["h"]))
            continue
        box = (index_of[class_id], g["x"], g["y"], g["w"], g["h"])
        line = yolo.format_line(*box, *sizes[image_id])
        if line in seen[image_id]:
            duplicates += 1
            continue
        seen[image_id].add(line)
        boxes[image_id].append(box)
    videos = {v.id: v for v in session.exec(select(Video).where(Video.project_id == project.id))}
    video_names = source_names(videos.values())
    areas = {
        image.id: videos[image.video_id].ignore_areas if image.video_id else image.ignore_areas
        for image in images
    }
    if doubts := sum(map(len, uncertain.values())):
        report.warnings.append(f"{doubts} objek bertanda ragu ditutup dan tidak dilabeli")
    # Hanya diingatkan jika mode sisir memang dipakai di proyek ini.
    if any(image.scan for image in images):
        unscanned = sum(not scan_complete(image.scan, image.width, image.height) for image in images)
        if unscanned:
            report.warnings.append(f"{unscanned} gambar belum selesai disisir")

    planned = plan_entries(selection, boxes, uncertain, areas, options, report)
    everything = [entry for entries in planned.values() for entry in entries]
    if selection.left_out:
        report.warnings.append(
            f"{selection.left_out} gambar uji ketahanan tidak ikut. Pakai pembagian menurut rencana petak")
    if options.split_mode == "plan" and not project.splits_locked:
        report.warnings.append("Pembagian petak belum dikunci. Kunci sebelum training pertama")
    splits_of_group = defaultdict(set)
    for image in images:
        splits_of_group[selection.groups[image.id]].add(selection.split_of[image.id])
    report.splits = {
        name: SplitCount(
            images=sum(entry.split == name for entry in everything),
            objects=sum(len(entry.boxes) for entry in everything if entry.split == name),
            groups=sum(name in found for found in splits_of_group.values()),
        )
        for name in (*yolo.SPLITS, yolo.ROBUSTNESS)
        if name in yolo.SPLITS or any(entry.split == name for entry in everything)
    }
    per_class = defaultdict(Counter)
    for entry in everything:
        per_class[entry.split].update(class_of[index] for index, *_ in entry.boxes)

    project_dir = settings.project_dir(project.id)
    project_dir.mkdir(parents=True, exist_ok=True)
    # Ditulis di sebelah tujuan, lalu diganti nama: ekspor gagal tidak meninggalkan sisa.
    staging = Path(mkdtemp(prefix=".anotasiyolo-", dir=target.parent if target else project_dir))
    pool = ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 1))
    try:
        staging.chmod(0o755)
        used = [name for name in yolo.SPLITS if report.splits[name].images]
        for split in (name for name, count in report.splits.items() if count.images):
            for kind in ("images", "labels"):
                (staging / kind / split).mkdir(parents=True, exist_ok=True)
        work = [
            (image, entries, pool.submit(
                _write_image, settings.data_dir / image.stored_path, entries, areas[image.id], staging))
            for image in images if (entries := planned[image.id])
        ]
        records, wholes = [], []
        stems = unique_stems(images)
        for done, (image, entries, future) in enumerate(work, 1):
            try:
                whole, measured = future.result()
            except FileNotFoundError:
                report.errors.append(f"File gambar {image.file_name} hilang dari folder data")
                continue
            source = video_names.get(image.video_id) or image.split_group or image.file_name
            suffix = Path(image.stored_path).suffix
            if whole:
                wholes.append(_whole_image(
                    image, entries, boxes[image.id], whole, source, stems[image.id],
                    (project.dark_below, project.blur_above)))
            for entry, (quality, box_qualities) in zip(entries, measured, strict=True):
                name = f"{entry.stem}{entry.suffix(suffix)}"
                lines = []
                for index, *box in entry.boxes:
                    line = yolo.format_line(index, *box, entry.width, entry.height)
                    # Dua objek bisa menjadi potongan yang sama setelah dipotong tepi tile.
                    if line not in lines:
                        lines.append(line)
                (staging / "labels" / entry.split / f"{entry.stem}.txt").write_text(
                    "".join(f"{line}\n" for line in lines), encoding="utf-8", newline="\n")
                records.append((name, source, entry, quality, box_qualities))
            job.advance(done / len(work) * 0.85)

        yolo.write_yaml(staging, [label.name for label in classes], used)
        _write_tables(staging, project, classes, records, report)
        _write_notes(staging, videos, video_names, images, selection.split_of, boxes)
        (staging / "gambar_utuh.json").write_text(
            json.dumps(wholes, ensure_ascii=False), encoding="utf-8", newline="\n")
        if duplicates:
            report.warnings.append(f"{duplicates} box yang persis sama hanya ditulis sekali")
        if options.split_mode == "ratio":
            if options.test and "test" not in used:
                report.warnings.append(
                    "Split test kosong, karena gambar atau kelompoknya terlalu sedikit. "
                    "Dibutuhkan minimal 3 video atau kelompok"
                )
            for name in yolo.SPLITS:
                actual = 100 * sum(s == name for s in selection.split_of.values()) / len(images)
                if name in used and abs(actual - getattr(options, name)) > 10:
                    report.warnings.append(
                        f"{name} berisi {actual:.0f}% gambar, bukan {getattr(options, name)}%, karena "
                        "video dan kelompok tidak boleh dipecah"
                    )
        for name in ("train", "val"):
            empty = [label.name for label in classes if not per_class[name][label.id]]
            if empty:
                report.warnings.append(f"Tidak ada contoh di {name} untuk kelas: {', '.join(empty)}")
        if "test" in used:
            missing = [state for state, count in report.conditions["test"].items() if not count]
            if missing:
                report.warnings.append(
                    f"Split test tidak punya gambar untuk kondisi: {', '.join(missing)}. "
                    "mAP-nya tidak bisa dihitung"
                )

        divided = sum(len(found - {yolo.ROBUSTNESS}) > 1 for found in splits_of_group.values())
        if divided:
            report.errors.append(
                f"{divided} video atau kelompok tersebar di lebih dari satu split. "
                "Pilih pembagian ulang secara acak, atau ubah kelompoknya"
            )
        report.errors += yolo.validate_export(staging)
        report.checks.append(Check(
            name="Pemeriksaan format", state="failed" if report.errors else "ok",
            detail=f"{len(report.errors)} kesalahan" if report.errors else "Semua file label sesuai",
        ))
        job.advance(0.88)
        if not report.errors:
            check = _ultralytics_check(staging / "data.yaml", settings)
            report.checks.append(check)
            if check.state == "failed":
                report.errors.append(f"Ultralytics menolak dataset: {check.detail}")
        if report.errors:
            report.errors = report.errors[:200]
            return report

        job.advance(0.92)
        if target:
            if target.exists():
                target.rmdir()
            staging.rename(target)
            report.location = str(target)
        else:
            _write_zip(staging, project_dir / "export.zip")
            report.location = f"/api/projects/{project.id}/export.zip"
        report.ok = True
        return report
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
        shutil.rmtree(staging, ignore_errors=True)
