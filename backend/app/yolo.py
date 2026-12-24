"""Format label YOLO untuk task detect. Aturannya ada di docs/SPEC.md."""

import math
from collections.abc import Iterable
from pathlib import Path

import yaml

# Ultralytics menoleransi kelebihan 1% pada koordinat.
TOLERANCE = 0.01
SPLITS = ("train", "val", "test")
# Uji tambahan di luar ketiga split, misalnya video dari ketinggian lain.
ROBUSTNESS = "ketahanan"


class DatasetError(Exception):
    """Dataset tidak bisa diproses; pesannya ditampilkan ke pengguna."""


def clip_box(x: float, y: float, w: float, h: float, width: int, height: int):
    """Potong box piksel ke batas gambar. None jika tidak ada luas yang tersisa."""
    left, top = max(0.0, x), max(0.0, y)
    right, bottom = min(float(width), x + w), min(float(height), y + h)
    if right <= left or bottom <= top:
        return None
    return left, top, right - left, bottom - top


def format_line(index: int, x: float, y: float, w: float, h: float, width: int, height: int) -> str:
    values = ((x + w / 2) / width, (y + h / 2) / height, w / width, h / height)
    return " ".join([str(index), *(f"{value:.6f}" for value in values)])


def parse_line(line: str, class_count: int) -> tuple[int, float, float, float, float]:
    columns = line.split()
    if len(columns) != 5:
        hint = " (mungkin label poligon, OBB, atau pose)" if len(columns) > 6 else ""
        raise ValueError(f"Harus 5 kolom, ditemukan {len(columns)}{hint}")
    try:
        numbers = [float(column) for column in columns]
    except ValueError:
        raise ValueError("Ada kolom yang bukan angka") from None
    if not all(math.isfinite(number) for number in numbers):
        raise ValueError("Ada kolom yang bukan angka")
    index, x, y, w, h = numbers
    if not index.is_integer() or not 0 <= index < class_count:
        raise ValueError(f"Kelas {columns[0]} tidak ada di data.yaml (0-{class_count - 1})")
    if min(x, y) < -TOLERANCE or max(x, y, w, h) > 1 + TOLERANCE:
        raise ValueError("Koordinat di luar rentang 0-1")
    if w <= 0 or h <= 0:
        raise ValueError("Lebar atau tinggi box nol")
    return int(index), x, y, w, h


def to_pixels(x: float, y: float, w: float, h: float, width: int, height: int):
    return clip_box((x - w / 2) * width, (y - h / 2) * height, w * width, h * height, width, height)


def read_names(yaml_path: Path) -> list[str]:
    try:
        data = yaml.safe_load(yaml_path.read_text(encoding="utf-8-sig"))
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        raise DatasetError(f"{yaml_path.name} tidak bisa dibaca") from error
    names = data.get("names") if isinstance(data, dict) else None
    if isinstance(names, dict):
        if sorted(names, key=str) != sorted(range(len(names)), key=str):
            raise DatasetError("Indeks 'names' di data.yaml harus berurutan mulai dari 0")
        names = [names[index] for index in range(len(names))]
    if not isinstance(names, list) or not names:
        raise DatasetError("data.yaml tidak memiliki daftar 'names'")
    if "kpt_shape" in data:
        raise DatasetError("Ini dataset pose. Proyek ini hanya menerima dataset detect")
    names = [str(name).strip() for name in names]
    if len(set(names)) != len(names) or not all(names):
        raise DatasetError("Nama kelas di data.yaml kosong atau kembar")
    return names


def find_yaml(root: Path) -> Path:
    candidates = [path for path in root.rglob("*") if path.name in ("data.yaml", "data.yml")]
    if not candidates:
        raise DatasetError("data.yaml tidak ditemukan")
    return min(candidates, key=lambda path: (len(path.parts), str(path)))


def label_path_for(image: Path, root: Path) -> Path:
    """Sama seperti Ultralytics: folder 'images' terakhir diganti 'labels'."""
    parts = list(image.relative_to(root).parts)
    for position in range(len(parts) - 2, -1, -1):
        if parts[position] == "images":
            parts[position] = "labels"
            break
    return root.joinpath(*parts).with_suffix(".txt")


def split_of(path: Path, root: Path) -> str | None:
    aliases = {"train": "train", "val": "val", "valid": "val", "validation": "val", "test": "test"}
    for part in path.relative_to(root).parts[:-1]:
        if part.lower() in aliases:
            return aliases[part.lower()]
    return None


def write_yaml(
    root: Path, names: list[str], splits: Iterable[str] | dict[str, str], file: str = "data.yaml"
) -> None:
    # Tanpa kunci 'path': lihat docs/SPEC.md bagian 5.
    data = splits if isinstance(splits, dict) else {split: f"images/{split}" for split in splits}
    data = dict(data)
    data["names"] = dict(enumerate(names))
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    (root / file).write_text(text, encoding="utf-8", newline="\n")


def validate_export(root: Path) -> list[str]:
    """Baca ulang hasil ekspor dari disk, terpisah dari kode yang menulisnya."""
    errors: list[str] = []
    try:
        names = read_names(root / "data.yaml")
    except (DatasetError, OSError) as error:
        return [str(error)]
    for split in (*SPLITS, ROBUSTNESS):
        images, labels = root / "images" / split, root / "labels" / split
        if not images.is_dir():
            if split in ("train", "val"):
                errors.append(f"Split {split} kosong")
            continue
        image_stems = [path.stem for path in images.iterdir()]
        label_stems = {path.stem for path in labels.iterdir()} if labels.is_dir() else set()
        if len({stem.lower() for stem in image_stems}) != len(image_stems):
            errors.append(f"{split}: ada nama gambar yang kembar")
        for stem in sorted(set(image_stems) - label_stems):
            errors.append(f"{split}/{stem}: gambar tanpa file label")
        for stem in sorted(label_stems - set(image_stems)):
            errors.append(f"{split}/{stem}: label tanpa gambar")
        for path in sorted(labels.glob("*.txt")):
            lines = path.read_text(encoding="utf-8").splitlines()
            if len(set(lines)) != len(lines):
                errors.append(f"{split}/{path.name}: ada baris kembar")
            for number, line in enumerate(lines, 1):
                try:
                    parse_line(line, len(names))
                except ValueError as error:
                    errors.append(f"{split}/{path.name} baris {number}: {error}")
    return errors
