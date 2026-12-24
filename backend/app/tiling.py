"""Potong gambar besar menjadi tile supaya objek kecil tidak hilang saat training."""

import math
from typing import NamedTuple

Box = tuple[float, float, float, float]


class Tile(NamedTuple):
    x: int
    y: int
    w: int
    h: int


def _starts(length: int, size: int, overlap: int) -> list[int]:
    if length <= size:
        return [0]
    # Jaraknya dibuat rata, jadi tidak ada tile sisa yang sempit di tepi kanan atau bawah.
    count = math.ceil((length - overlap) / (size - overlap))
    return [round(i * (length - size) / (count - 1)) for i in range(count)]


def tiles_of(width: int, height: int, size: int, overlap: float) -> list[Tile]:
    """overlap: bagian minimal tile yang tumpang tindih dengan tetangganya, 0 sampai 0.5."""
    shared = round(size * overlap)
    return [
        Tile(x, y, min(size, width), min(size, height))
        for y in _starts(height, size, shared)
        for x in _starts(width, size, shared)
    ]


def scan_cells(width: int, height: int, size: int) -> list[Tile]:
    """Petak mode sisir. Harus sama dengan scanCells di frontend/src/editor/geometry.ts."""
    columns, rows = math.ceil(width / size), math.ceil(height / (size * 2 / 3))
    xs = [round(i * width / columns) for i in range(columns + 1)]
    ys = [round(i * height / rows) for i in range(rows + 1)]
    return [
        Tile(xs[c], ys[r], xs[c + 1] - xs[c], ys[r + 1] - ys[r]) for r in range(rows) for c in range(columns)
    ]


def scan_complete(scan: dict | None, width: int, height: int) -> bool:
    return bool(scan) and set(scan["done"]) >= set(range(len(scan_cells(width, height, scan["size"]))))


def clip_to_tile(box: Box, tile: Tile) -> tuple[Box, float] | None:
    """Box dalam koordinat tile, dan bagian luasnya yang terlihat. None jika tidak terlihat."""
    x, y, w, h = box
    left, top = max(x, tile.x), max(y, tile.y)
    right, bottom = min(x + w, tile.x + tile.w), min(y + h, tile.y + tile.h)
    if right - left < 1 or bottom - top < 1:
        # Objek yang memang lebih kecil dari satu piksel tetap sah jika seluruhnya di dalam.
        if right <= left or bottom <= top or (right - left) * (bottom - top) < 0.999 * w * h:
            return None
    visible = (right - left) * (bottom - top) / (w * h)
    return (left - tile.x, top - tile.y, right - left, bottom - top), min(1.0, visible)
