"""Pilih frame yang berbeda satu sama lain, supaya tidak melabeli gambar yang hampir kembar.

Frame kabur atau gelap sengaja tidak dihindari: keduanya kondisi yang diteliti.
"""

from pathlib import Path

import cv2
import numpy as np

from .jobs import Job, JobError
from .videos import open_video

WIDTH = 96
# Calon frame diambil tiap 0,1 detik, atau lebih jarang untuk video panjang.
STEP_MS = 100
MAX_CANDIDATES = 600
# Di atas ini dua frame memperlihatkan tanaman yang sama dari sudut yang hampir sama.
# Ditetapkan dengan melihat pasangan frame dari tiga video ladang jagung.
TWIN = 0.6
MARGIN = 0.2


def similarity(first: np.ndarray, second: np.ndarray) -> float:
    """Korelasi terbaik saat bagian tengah satu frame digeser di atas frame lain. 1 berarti kembar."""
    height, width = first.shape
    y, x = round(height * MARGIN), round(width * MARGIN)

    def best(a, b):
        score = cv2.matchTemplate(b, a[y : height - y, x : width - x], cv2.TM_CCOEFF_NORMED).max()
        return float(score) if np.isfinite(score) else 0.0

    # Bidang polos tidak punya pola, jadi korelasinya tidak berarti.
    if min(first.std(), second.std()) < 1:
        return 1.0 if abs(float(first.mean()) - float(second.mean())) < 8 else 0.0
    return max(best(first, second), best(second, first))


def spread(pictures: list[np.ndarray], times: np.ndarray, count: int) -> list[int]:
    """Tambahkan satu per satu frame yang paling berbeda dari semua yang sudah dipilih.

    Berhenti sebelum `count` jika sisanya kembar dengan yang sudah ada. Jarak waktu ikut dihitung,
    supaya pilihannya tetap tersebar di seluruh video.
    """
    gap = max(float(times[-1] - times[0]) / count / 2, 1e-6)
    chosen = [len(pictures) // (2 * count)]
    distance, twin = np.full(len(pictures), np.inf), np.zeros(len(pictures), bool)
    while len(chosen) < count:
        last = chosen[-1]
        alike = np.array([similarity(pictures[last], picture) for picture in pictures])
        twin |= alike >= TWIN
        twin[last] = True
        distance = np.minimum(distance, (1 - alike) * np.minimum(1, np.abs(times - times[last]) / gap))
        if twin.all():
            break
        chosen.append(int(np.where(twin, -1, distance).argmax()))
    return sorted(chosen)


def pick(path: Path, duration_ms: float, count: int, job: Job) -> set[int]:
    """Nomor frame yang dipilih, urutannya sama dengan Reader.frames()."""
    numbers, times, pictures = [], [], []
    step, due = max(STEP_MS, duration_ms / MAX_CANDIDATES), 0.0
    with open_video(path) as reader:
        for number, (ms, frame) in enumerate(reader.frames()):
            if ms + 0.5 < due:
                continue
            due = ms + step
            job.advance(min(ms / duration_ms, 1) * 0.45)
            # Diperkecil langsung dari data video, tanpa konversi warna penuh.
            gray = frame.reformat(
                width=WIDTH * 3, height=max(8, round(WIDTH * 3 * frame.height / frame.width)), format="gray").to_ndarray()
            small = cv2.resize(gray, None, fx=1 / 3, fy=1 / 3, interpolation=cv2.INTER_AREA)
            numbers.append(number)
            times.append(ms)
            pictures.append(cv2.GaussianBlur(small, (0, 0), 1))
    if not pictures:
        raise JobError("Tidak ada frame yang bisa dibaca")
    return {numbers[index] for index in spread(pictures, np.array(times), count)}
