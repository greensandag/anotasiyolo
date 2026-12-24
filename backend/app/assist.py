"""Bantuan melabeli: usulan posisi kotak dari frame sebelumnya, dan titik yang mirip lubang.

Keduanya hanya usulan. Tidak ada yang menjadi label sebelum pengguna menerimanya.
Disetel dengan satu video drone ladang jagung saat senja; lihat docs/SPEC.md bagian 12.
"""

import threading
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import cv2
import numpy as np

from .tracking import Box

# Frame yang lebih lebar dari ini diperkecil setengahnya; hasilnya sama, waktunya seperempat.
WIDE = 2600
RAYS = 24
RING = np.linspace(0, 2 * np.pi, RAYS, endpoint=False)
STEPS = 24
MIN_SCORE = 0.45
MAX_SPOTS = 6
RIM = 0.3
GRAY = np.float32([0.11, 0.59, 0.3])


class Spot(NamedTuple):
    box: Box
    score: float


class Cache:
    """Hasil terakhir disimpan. Hanya satu perhitungan berjalan pada satu waktu."""

    def __init__(self, size: int = 200) -> None:
        self._items: OrderedDict = OrderedDict()
        self._lock = threading.Lock()
        self._size = size

    def get(self, key, compute: Callable):
        with self._lock:
            if key not in self._items:
                self._items[key] = compute()
                if len(self._items) > self._size:
                    self._items.popitem(last=False)
            self._items.move_to_end(key)
            return self._items[key]


# --- Titik yang mirip lubang ---


def _proposals(image: np.ndarray, factor: int) -> list[tuple[float, float, float]]:
    """(x, y, ukuran) dari bintik yang lebih gelap atau kurang hijau dari daun di sekitarnya."""
    small = image if factor == 1 else cv2.resize(image, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    blue, green, red = cv2.split(small.astype(np.float32))
    light = 0.11 * blue + 0.59 * green + 0.3 * red
    leafy = (green > red * 1.03).astype(np.float32)

    def blurred(values, sigma):
        return cv2.GaussianBlur(values, (0, 0), sigma)

    found = []
    for size in (3, 4.5, 6.5, 9.5, 14):
        inside, around = size * 0.6, size * 2.2
        surround = blurred(light, around)
        dark = (surround - blurred(light, inside)) / (surround * 0.25 + 4)
        pale = (blurred(green - red, around) - blurred(green - red, inside)) / (blurred(green, around) * 0.15 + 3)
        share = blurred(leafy, around * 1.3)
        score = (np.maximum(dark, 0) + np.maximum(pale, 0)) * np.clip((share - 0.55) / 0.3, 0, 1)
        side = int(2 * size) | 1
        peaks = (score == cv2.dilate(score, np.ones((side, side)))) & (score > 0.35)
        for y, x in zip(*np.nonzero(peaks), strict=True):
            found.append((float(score[y, x]), (x + 0.5) * factor, (y + 0.5) * factor, size * 2.6 * factor))
    found.sort(reverse=True)
    kept: list[tuple] = []
    for item in found[:3000]:
        if all((item[1] - k[1]) ** 2 + (item[2] - k[2]) ** 2 > (0.5 * max(item[3], k[3])) ** 2 for k in kept):
            kept.append(item)
            if len(kept) == 500:
                break
    return [item[1:] for item in kept]


def _enclosed(smooth: np.ndarray, x: float, y: float, size: float) -> Spot | None:
    """Lubang dikelilingi daun dari segala arah; celah di antara dua daun tidak."""
    reach = float(np.clip(size * 1.6, 22, 110))
    radius = np.linspace(0, reach, STEPS)
    columns = (x + np.outer(np.cos(RING), radius)).astype(np.float32)
    rows = (y + np.outer(np.sin(RING), radius)).astype(np.float32)
    rays = cv2.remap(smooth, columns, rows, cv2.INTER_LINEAR, borderValue=(0, 0, 0)).astype(np.float32)
    light, greenness = rays @ GRAY, rays[..., 1] - rays[..., 2]
    core, core_green = light[:, :3].mean(), greenness[:, :3].mean()
    leaf, leaf_green = np.median(light[:, -5:]), np.median(greenness[:, -5:])
    if leaf_green < 4 or leaf < 25:
        return None
    # 0 seperti bagian tengah, 1 seperti daun di sekitarnya.
    parts = []
    if abs(leaf - core) > 6:
        parts.append((light - core) / (leaf - core))
    if leaf_green - core_green > 5:
        parts.append((greenness - core_green) / (leaf_green - core_green))
    if not parts:
        return None
    likeness = np.clip(np.mean(parts, axis=0), -1, 2)
    reached = likeness[:, 2:] > 0.6
    edge = np.where(reached.any(axis=1), reached.argmax(axis=1) + 2, STEPS)
    if (edge >= STEPS - 4).sum() > 2:
        return None
    beyond = np.array([
        greenness[ray, min(step + 1, STEPS - 1):].mean() if step < STEPS else 0
        for ray, step in enumerate(edge)])
    covered = float((beyond > 0.45 * leaf_green).mean())
    if covered <= 0.85:
        return None
    length = np.where(edge < STEPS, radius[np.minimum(edge, STEPS - 1)], reach)
    across, down = np.cos(RING) * length, np.sin(RING) * length
    box = (float(x + across.min() - 1), float(y + down.min() - 1),
           float(np.ptp(across) + 2), float(np.ptp(down) + 2))
    if min(box[2:]) < 9:
        return None
    contrast = max((leaf - core) / (leaf + 5), 0) + 0.7 * max((leaf_green - core_green) / (leaf_green + 4), 0)
    uneven = light[:, -9:].std() / (leaf + 5)
    return Spot(box, float(covered**3 * contrast * np.exp(-3 * uneven)))


def touches(a: Box, b: Box) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def find_spots(image: np.ndarray, areas: list | None = None) -> list[Spot]:
    """Semua titik mirip lubang, yang paling meyakinkan lebih dulu."""
    height, width = image.shape[:2]
    if min(height, width) < 64:
        return []
    smooth = cv2.GaussianBlur(image, (0, 0), 1.3)
    spots = [
        spot for x, y, size in _proposals(image, 2 if width > WIDE else 1)
        if (spot := _enclosed(smooth, x, y, size))]
    spots.sort(key=lambda spot: -spot.score)
    kept: list[Spot] = []
    for spot in spots:
        x, y, w, h = spot.box
        if x < 0 or y < 0 or x + w > width or y + h > height:
            continue
        if any(touches(spot.box, area) for area in areas or []) or any(touches(spot.box, k.box) for k in kept):
            continue
        kept.append(spot)
    return kept


# --- Usulan posisi dari frame sebelumnya ---

CONTEXT = 40
SPACING = 6
LK = {"winSize": (21, 21), "maxLevel": 3}


def _leaf(image: np.ndarray) -> np.ndarray:
    blue, green, red = (image[..., i].astype(np.int16) for i in range(3))
    return (2 * green - red - blue) > 12


class Carrier:
    """Ikuti beberapa kotak sekaligus lewat semua frame asli, berpegang pada daun di sekitarnya.

    Tanah hampir diam sementara daun di dekat kamera bisa bergeser ratusan piksel, jadi titik di
    luar daun tidak dipakai. Berbeda dengan Tracker, hasilnya usulan sehingga batasnya lebih longgar.
    """

    def __init__(self, image: np.ndarray, boxes: list[Box]) -> None:
        self.scale = 0.5 if image.shape[1] > WIDE else 1.0
        self.image, self.gray = self._prepare(image)
        self.sizes = [box[2:] for box in boxes]
        self.corners: list[np.ndarray | None] = [
            np.float32([[x, y], [x + w, y], [x + w, y + h], [x, y + h]]) * self.scale for x, y, w, h in boxes]

    def _prepare(self, image):
        if self.scale != 1:
            image = cv2.resize(image, None, fx=self.scale, fy=self.scale, interpolation=cv2.INTER_AREA)
        return image, cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    def update(self, image: np.ndarray) -> None:
        image, gray = self._prepare(image)
        leaf = _leaf(self.image)
        self.corners = [
            None if corners is None else self._move(corners, leaf, gray) for corners in self.corners]
        self.image, self.gray = image, gray

    def _move(self, corners: np.ndarray, leaf: np.ndarray, gray: np.ndarray) -> np.ndarray | None:
        low, high = corners.min(axis=0), corners.max(axis=0)
        columns, rows = np.meshgrid(
            np.arange(low[0] - CONTEXT, high[0] + CONTEXT, SPACING),
            np.arange(low[1] - CONTEXT, high[1] + CONTEXT, SPACING))
        points = np.stack([columns.ravel(), rows.ravel()], axis=1).astype(np.float32)
        height, width = gray.shape
        points = points[((points > 2) & (points < (width - 3, height - 3))).all(axis=1)]
        inside = ((points >= low - SPACING) & (points <= high + SPACING)).all(axis=1)
        on_leaf = leaf[points[:, 1].astype(int), points[:, 0].astype(int)]
        if on_leaf.mean() > 0.2 if len(points) else False:
            points = points[on_leaf | inside]
        if len(points) < 12:
            return None
        moved, found, _ = cv2.calcOpticalFlowPyrLK(self.gray, gray, points[:, None], None, **LK)
        back, found_back, _ = cv2.calcOpticalFlowPyrLK(gray, self.gray, moved, None, **LK)
        good = (found.ravel() == 1) & (found_back.ravel() == 1)
        good &= np.linalg.norm(back[:, 0] - points, axis=1) < 1
        if good.sum() < 10:
            return None
        matrix, used = cv2.estimateAffinePartial2D(points[good], moved[good, 0], ransacReprojThreshold=1.5)
        if matrix is None or used.sum() < 8:
            return None
        return (corners @ matrix[:, :2].T + matrix[:, 2]).astype(np.float32)

    def boxes(self) -> list[Box | None]:
        result: list[Box | None] = []
        height, width = self.gray.shape
        for corners, (w, h) in zip(self.corners, self.sizes, strict=True):
            if corners is None:
                result.append(None)
                continue
            x, y = corners.mean(axis=0)
            growth = float(np.linalg.norm(corners[1] - corners[0]) / (w * self.scale))
            if not (0 <= x < width and 0 <= y < height and 0.4 < growth < 2.5):
                result.append(None)
                continue
            w, h = w * growth, h * growth
            result.append((float(x / self.scale - w / 2), float(y / self.scale - h / 2), w, h))
        return result


def with_rim(box: Box) -> Box:
    """Pedoman meminta pinggiran pucatnya ikut. Kotak buatan pengguna sekitar 1,7 kali titiknya."""
    x, y, w, h = box
    return x - w * RIM, y - h * RIM, w * (1 + 2 * RIM), h * (1 + 2 * RIM)


def snap(box: Box, spots: list[Spot]) -> Box | None:
    """Lubang yang paling cocok di dekat tebakan ini, dengan ukuran yang masuk akal."""
    x, y, w, h = box
    best, best_score = None, 0.0
    for spot in spots:
        sx, sy, sw, sh = spot.box
        distance = float(np.hypot(sx + sw / 2 - x - w / 2, sy + sh / 2 - y - h / 2))
        if distance > max(70, 1.2 * max(w, h)) or not 0.45 < min(sw, sh) / min(w, h) < 2.2:
            continue
        score = spot.score / (1 + distance / 40)
        if score > best_score:
            best, best_score = spot.box, score
    return best


class Carried(NamedTuple):
    box: Box | None
    snapped: bool


def carry(frames, target_ms: float, boxes: list[Box], spots: Callable[[], list[Spot]], snapping: list[bool]):
    """Usulan posisi `boxes` pada waktu `target_ms`. `frames` dimulai dari frame asal kotaknya."""
    carrier: Carrier | None = None
    for frame in frames:
        if carrier is None:
            carrier = Carrier(frame.pixels, boxes)
            continue
        carrier.update(frame.pixels)
        if frame.ms >= target_ms - 1 or not any(corners is not None for corners in carrier.corners):
            break
    if carrier is None:
        return [Carried(None, False) for _ in boxes]
    result, taken = [], set()
    for box, allowed in zip(carrier.boxes(), snapping, strict=True):
        exact = snap(box, spots()) if box and allowed else None
        # Dua kotak tidak boleh menempel ke lubang yang sama.
        if exact and exact not in taken:
            taken.add(exact)
            # Titiknya hanya bagian yang berlubang; ukuran buatan pengguna sudah memuat pinggiran pucatnya.
            x, y, w, h = exact
            wide, tall = max(w, box[2]), max(h, box[3])
            result.append(Carried((x - (wide - w) / 2, y - (tall - h) / 2, wide, tall), True))
        else:
            result.append(Carried(box, False))
    return result


def load_pixels(path: Path) -> np.ndarray | None:
    # imdecode, karena imread tidak bisa membuka alamat berhuruf non-ASCII di Windows.
    try:
        return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    except (OSError, cv2.error):
        return None
