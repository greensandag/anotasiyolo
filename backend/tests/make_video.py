"""Tulis video uji: kotak bertekstur bergerak di atas latar bertekstur.

Dipakai tes browser. Pakai: python make_video.py tujuan.avi [detik]
Posisi kotak pada detik t: x = 40 + 30t, y = 60 + 10t, ukuran 48x36.
"""

import sys

import cv2
import numpy as np

path, seconds = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 4
rng = np.random.default_rng(3)


def texture(width, height):
    small = rng.integers(30, 220, (height // 6 + 2, width // 6 + 2, 3), dtype=np.uint8)
    return cv2.resize(small, (width, height), interpolation=cv2.INTER_CUBIC)


leaf, bug = texture(400, 300), texture(48, 36)
writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), 30, (400, 300))
for number in range(int(seconds * 30)):
    t = number / 30
    frame = leaf.copy()
    x, y = round(40 + 30 * t), round(60 + 10 * t)
    frame[y : y + 36, x : x + 48] = bug
    writer.write(frame)
writer.release()
