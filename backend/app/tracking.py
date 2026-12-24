"""Melacak satu box dari frame ke frame tanpa model terlatih.

Memakai aliran optik (median flow): titik-titik di dalam box diikuti maju lalu mundur, dan
titik yang tidak kembali ke tempat asalnya dibuang. Cocok untuk objek apa pun, termasuk hama
yang belum dikenali model mana pun. Pelacakan berhenti sendiri jika hasilnya meragukan.
"""

import cv2
import numpy as np

Box = tuple[float, float, float, float]

GRID = 12
MIN_POINTS = 10
MAX_ERROR = 1.5
PATCH = 32
TARGET_SIDE = 64
# Bagian yang diikuti: isi box, atau isi box beserta sekelilingnya. Lubang di daun hanya
# memperlihatkan latar di belakangnya, jadi yang harus diikuti adalah daun di sekelilingnya.
REGIONS = ((0.15, 0.85), (-0.35, 1.35))
CONTEXT = 0.25
# Kemiripan minimal dengan tampilan terbaru, dan dengan tampilan awal yang boleh jauh berubah.
MIN_RECENT = 0.5
MIN_FIRST = 0.15
REFRESH = 0.75
LK = {
    "winSize": (15, 15), "maxLevel": 3,
    "criteria": (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 20, 0.03),
}


Look = tuple[np.ndarray, np.ndarray]


def look_at(gray: np.ndarray, box: Box) -> Look:
    """Tampilan objeknya saja, dan tampilan objek beserta sedikit sekelilingnya."""
    x, y, w, h = box
    crops = []
    for context in (0, CONTEXT):
        size = (max(4, round(w * (1 + 2 * context))), max(4, round(h * (1 + 2 * context))))
        crop = cv2.getRectSubPix(gray, size, (float(x + w / 2), float(y + h / 2)))
        crops.append(cv2.resize(crop, (PATCH, PATCH), interpolation=cv2.INTER_AREA))
    return crops[0], crops[1]


def similarity(a: Look, b: Look) -> tuple[float, float]:
    return tuple(
        float(cv2.matchTemplate(p, q, cv2.TM_CCOEFF_NORMED)[0, 0]) for p, q in zip(a, b, strict=True)
    )


def _motion(points: np.ndarray, moved: np.ndarray, good: np.ndarray):
    """Pergeseran dan perubahan ukuran yang disepakati sebagian besar titik, atau None."""
    if good.sum() < MIN_POINTS:
        return None
    a, b = points[good], moved[good]
    shift = np.median(b - a, axis=0)
    together = np.linalg.norm(b - a - shift, axis=1) <= 3
    if together.sum() < MIN_POINTS:
        return None
    a, b = a[together], b[together]
    shift = np.median(b - a, axis=0)
    i, j = np.triu_indices(len(a), 1)
    distance = np.linalg.norm(a[i] - a[j], axis=1)
    far = distance > TARGET_SIDE * 0.2
    growth = 1.0
    if far.any():
        growth = float(np.median(np.linalg.norm(b[i] - b[j], axis=1)[far] / distance[far]))
    return shift, float(np.clip(growth, 0.95, 1.05))


def step(previous: np.ndarray, current: np.ndarray, box: Box) -> list[Box]:
    """Kemungkinan posisi box di frame berikutnya, satu untuk setiap bagian yang diikuti."""
    x, y, w, h = (float(value) for value in box)
    height, width = previous.shape
    margin = 1.5 * max(w, h) + 16
    left, top = int(max(0, x - margin)), int(max(0, y - margin))
    right, bottom = int(min(width, x + w + margin)), int(min(height, y + h + margin))
    # Objek kecil diperbesar supaya cukup banyak titik yang bisa diikuti.
    zoom = float(np.clip(TARGET_SIDE / min(w, h), 0.2, 4))
    before, after = (
        cv2.resize(image[top:bottom, left:right], None, fx=zoom, fy=zoom, interpolation=cv2.INTER_LINEAR)
        for image in (previous, current)
    )
    grids = []
    for low, high in REGIONS:
        columns, rows = np.meshgrid(np.linspace(low, high, GRID), np.linspace(low, high, GRID))
        grids.append(np.stack(
            [(x + columns.ravel() * w - left) * zoom, (y + rows.ravel() * h - top) * zoom], axis=1))
    points = np.concatenate(grids).astype(np.float32)[:, None]
    moved, found, _ = cv2.calcOpticalFlowPyrLK(before, after, points, None, **LK)
    returned, found_back, _ = cv2.calcOpticalFlowPyrLK(after, before, moved, None, **LK)
    error = np.linalg.norm(returned - points, axis=2).ravel()
    inside = ((points[:, 0] >= 0) & (points[:, 0] < (before.shape[1], before.shape[0]))).all(axis=1)
    good = inside & (found.ravel() == 1) & (found_back.ravel() == 1) & (error <= MAX_ERROR)
    boxes = []
    for index in range(len(REGIONS)):
        part = slice(index * GRID**2, (index + 1) * GRID**2)
        motion = _motion(points[part, 0], moved[part, 0], good[part])
        if motion is None:
            continue
        shift, growth = motion
        # Pembesaran dihitung dari titik tengah box, karena titik-titiknya tersebar rata di sana.
        new_w, new_h = w * growth, h * growth
        boxes.append((
            float(x + shift[0] / zoom - (new_w - w) / 2), float(y + shift[1] / zoom - (new_h - h) / 2),
            new_w, new_h,
        ))
    return boxes


class Tracker:
    def __init__(self, pixels: np.ndarray, box: Box) -> None:
        self.gray = cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY)
        self.box = box
        self.first = self.recent = look_at(self.gray, box)

    def update(self, pixels: np.ndarray) -> Box | None:
        """Posisi box di frame berikutnya, atau None jika objeknya tidak bisa diikuti."""
        gray = cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY)
        candidates = [
            (similarity(self.recent, look), look, box)
            for box in step(self.gray, gray, self.box)
            for look in (look_at(gray, box),)
        ]
        if not candidates:
            return None
        scores, look, box = max(candidates, key=lambda item: sum(item[0]))
        # Hama bergerak di atas daun: sekelilingnya berubah, tubuhnya tidak. Lubang sebaliknya:
        # isinya berubah, tepinya tidak. Cukup salah satu yang tetap mirip.
        score = max(scores)
        x, y, w, h = box
        height, width = gray.shape
        visible = max(0, min(width, x + w) - max(0, x)) * max(0, min(height, y + h) - max(0, y))
        if min(w, h) < 4 or visible < 0.5 * w * h:
            return None
        if score < MIN_RECENT or max(similarity(self.first, look)) < MIN_FIRST:
            return None
        # Tampilan acuan hanya diganti saat mulai berbeda, supaya pergeseran kecil tidak menumpuk.
        if score < REFRESH:
            self.recent = look
        self.gray, self.box = gray, box
        return box


def lerp(a: Box, b: Box, t: float) -> Box:
    return tuple(p + (q - p) * t for p, q in zip(a, b, strict=True))


def iou(a: Box, b: Box) -> float:
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / (a[2] * a[3] + b[2] * b[3] - w * h)


def pick_keyframes(times: list[float], boxes: list[Box], tolerance: float = 0.9) -> list[int]:
    """Keyframe sesedikit mungkin, selama interpolasinya tetap ber-IoU >= tolerance.

    Dengan sedikit keyframe, koreksi pengguna di satu frame ikut memperbaiki frame di sekitarnya.
    """
    keep = {0, len(boxes) - 1}
    pending = [(0, len(boxes) - 1)]
    while pending:
        first, last = pending.pop()
        worst, worst_iou = None, tolerance
        for index in range(first + 1, last):
            t = (times[index] - times[first]) / (times[last] - times[first])
            overlap = iou(lerp(boxes[first], boxes[last], t), boxes[index])
            if overlap < worst_iou:
                worst, worst_iou = index, overlap
        if worst is not None:
            keep.add(worst)
            pending += [(first, worst), (worst, last)]
    return sorted(keep)
