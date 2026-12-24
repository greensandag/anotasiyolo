"""Ubah frame HDR (HLG atau PQ, BT.2020) menjadi warna biasa (sRGB).

Ponsel baru merekam HDR secara bawaan. Tanpa konversi yang benar, daun yang terkena matahari
menjadi kuning rata dan detail kerusakannya hilang.
"""

import cv2
import numpy as np

TRANSFER_PQ, TRANSFER_HLG = 16, 18
GAMMA = 2.2
BT2020_TO_BT709 = np.float32([
    [1.6605, -0.5876, -0.0728], [-0.1246, 1.1329, -0.0083], [-0.0182, -0.1006, 1.1187],
])


def _hlg_table() -> np.ndarray:
    # HLG dirancang supaya tampil wajar di layar biasa jika dibaca dengan gamma biasa.
    # Dengan begitu bagian terang tidak terpotong dan kontrasnya tidak dilebih-lebihkan.
    return (np.linspace(0, 1, 65536) ** GAMMA).astype(np.float32)


def _pq_table() -> np.ndarray:
    m1, m2, c1, c2, c3 = 0.1593017578125, 78.84375, 0.8359375, 18.8515625, 18.6875
    power = np.linspace(0, 1, 65536) ** (1 / m2)
    light = 10000 / 203 * (np.maximum(power - c1, 0) / (c2 - c3 * power)) ** (1 / m1)
    # Kurva Reinhard diperluas: 1000 nit menjadi putih, bagian gelap hampir tidak berubah.
    white = 1000 / 203
    return np.minimum(light * (1 + light / white**2) / (1 + light), 1).astype(np.float32)


TABLES = {TRANSFER_HLG: _hlg_table(), TRANSFER_PQ: _pq_table()}
ENCODE = np.round(np.linspace(0, 1, 4096) ** (1 / GAMMA) * 255).astype(np.uint8)


def is_hdr(transfer: int) -> bool:
    return transfer in TABLES


def to_sdr(rgb: np.ndarray, transfer: int) -> np.ndarray:
    """rgb: uint16 penuh dalam RGB BT.2020. Hasilnya BGR uint8."""
    light = cv2.transform(TABLES[transfer][rgb], BT2020_TO_BT709)
    index = np.clip(light * 4095 + 0.5, 0, 4095).astype(np.uint16)
    return ENCODE[index][..., ::-1].copy()
