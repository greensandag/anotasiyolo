"""Ukuran blur dan kecerahan untuk gambar, tile, atau box.

Blur memakai ukuran Crete dkk. (2007), "The blur effect": gambar dikaburkan sekali lagi, lalu
dihitung seberapa banyak detail yang hilang. Gambar tajam kehilangan banyak, gambar kabur hampir
tidak berubah. Hasilnya 0 (tajam) sampai 1 (kabur) dan tidak bergantung pada kontras, berbeda
dengan varians Laplacian yang menganggap semua gambar gelap sebagai gambar kabur.
"""

from typing import NamedTuple

import cv2
import numpy as np

WINDOW = 11
# Box diukur beserta sekelilingnya, karena blur hanya terlihat jika ada tepi di dalamnya.
BOX_CONTEXT = 0.5
BOX_MIN_SIDE = 48

DEFAULT_DARK_BELOW = 90.0
# Setara gambar tajam yang dikaburkan Gaussian sekitar 2 piksel.
DEFAULT_BLUR_ABOVE = 0.55

LIGHT, FOCUS = ("terang", "gelap"), ("tajam", "kabur")
CONDITIONS = tuple(f"{light}-{focus}" for light in LIGHT for focus in FOCUS)


class Quality(NamedTuple):
    brightness: float  # rata-rata kecerahan, 0-255
    blur: float  # 0 tajam, 1 kabur


def mask_of(areas: list | None, width: int, height: int) -> np.ndarray | None:
    """True di piksel yang diabaikan. None jika tidak ada area."""
    if not areas:
        return None
    mask = np.zeros((height, width), bool)
    for x, y, w, h in areas:
        mask[max(0, int(y)) : int(np.ceil(y + h)), max(0, int(x)) : int(np.ceil(x + w))] = True
    return mask


def measure(gray: np.ndarray, ignored: np.ndarray | None = None) -> Quality:
    image = gray.astype(np.float32)
    worst = 0.0
    brightness = float(image.mean())
    if ignored is not None and ignored.any():
        if ignored.all():
            return Quality(0.0, 1.0)
        brightness = float(image[~ignored].mean())
        # Tepi area abaikan ikut dilewati, karena pengaburan ulang mencampur piksel di sekitarnya.
        near = cv2.dilate(ignored.astype(np.uint8), np.ones((WINDOW + 2, WINDOW + 2), np.uint8))
        keep = (near == 0).astype(np.float32)
    else:
        keep = None
    # Arah vertikal dan horizontal terpisah: blur gerakan hanya merusak satu arah.
    for sobel, window in (((1, 0), (WINDOW, 1)), ((0, 1), (1, WINDOW))):
        edges = np.abs(cv2.Sobel(image, cv2.CV_32F, *sobel))
        softened = np.abs(cv2.Sobel(cv2.blur(image, window), cv2.CV_32F, *sobel))
        if keep is not None:
            edges, softened = edges * keep, softened * keep
        total = float(edges.sum())
        lost = float(np.maximum(edges - softened, 0).sum())
        worst = max(worst, 1 - lost / total if total else 1.0)
    return Quality(round(brightness, 2), round(worst, 4))


def measure_box(gray: np.ndarray, x: float, y: float, w: float, h: float) -> Quality:
    height, width = gray.shape
    half_w = max(w * (1 + BOX_CONTEXT), BOX_MIN_SIDE) / 2
    half_h = max(h * (1 + BOX_CONTEXT), BOX_MIN_SIDE) / 2
    cx, cy = x + w / 2, y + h / 2
    left, right = int(max(0, cx - half_w)), int(min(width, cx + half_w + 1))
    top, bottom = int(max(0, cy - half_h)), int(min(height, cy + half_h + 1))
    # Kecerahan dari box itu sendiri; blur dari box beserta sekelilingnya.
    inside = gray[int(y) : int(np.ceil(y + h)), int(x) : int(np.ceil(x + w))]
    brightness = float(inside.mean()) if inside.size else 0.0
    return Quality(round(brightness, 2), measure(gray[top:bottom, left:right]).blur)


def condition(quality: tuple[float, float], dark_below: float, blur_above: float) -> str:
    """Untuk box, pakai kecerahan gambarnya: daun yang cerah di gambar senja tetap difoto gelap."""
    brightness, blur = quality
    return f"{LIGHT[brightness < dark_below]}-{FOCUS[blur > blur_above]}"
