"""Hitung mAP model pada gambar utuh, bukan per tile.

Pakai, dari folder dataset ini:
  python evaluasi_gambar_utuh.py --model runs/detect/train/weights/best.pt --imgsz 640

Model membaca tile seperti biasa. Hasilnya dikembalikan ke koordinat gambar asli, kotak yang sama
dari tile bertetangga digabung, lalu dibandingkan dengan label gambar utuh.

Menghasilkan:
  hasil_gambar_utuh.csv       mAP untuk semua gambar dan untuk setiap kondisi
  hasil_per_gambar.csv        temuan benar, salah, dan terlewat per gambar. Kolom 'sumber' sama
                              dengan di catatan_video.csv, jadi bisa digabung dengan catatan lapangan
"""

import argparse
import csv
import json
from pathlib import Path

import numpy as np

CONDITIONS = ("terang-tajam", "terang-kabur", "gelap-tajam", "gelap-kabur")
# Video dari ketinggian lain, jika ada di dataset ini.
ROBUSTNESS = "ketahanan"
MIN_IMAGES = 30
# Dua kotak dianggap objek yang sama jika IoU-nya di daerah yang dilihat kedua tile minimal sekian.
SAME = 0.5
# Kotak yang berjarak sekian piksel dari tepi tile dianggap terpotong.
EDGE = 3


def overlap(a, b):
    """Luas irisan setiap kotak a dengan setiap kotak b, format [x1, y1, x2, y2]."""
    low = np.maximum(a[:, None, :2], b[None, :, :2])
    high = np.minimum(a[:, None, 2:], b[None, :, 2:])
    return np.clip(high - low, 0, None).prod(axis=2)


def area(boxes):
    return np.clip(boxes[:, 2:] - boxes[:, :2], 0, None).prod(axis=1)


def iou(a, b):
    shared = overlap(a, b)
    return shared / np.maximum(area(a)[:, None] + area(b)[None] - shared, 1e-9)


def merge(tiles, found, width, height):
    """Gabungkan kotak dari semua tile satu gambar.

    tiles: [x, y, w, h] per tile. found: per tile, array [x1, y1, x2, y2, conf, kelas] dalam
    koordinat gambar utuh. Kotak dari tile yang sama tidak pernah digabung.
    """
    count = sum(map(len, found))
    if not count:
        return np.zeros((0, 6))
    boxes = np.concatenate(found)
    owner = np.concatenate([np.full(len(rows), number) for number, rows in enumerate(found)])
    start = np.cumsum([0, *map(len, found)])
    # Terpotong: menempel ke tepi tile yang bukan tepi gambar.
    x, y, w, h = np.asarray(tiles, float)[owner].T
    truncated = (
        ((boxes[:, 0] <= x + EDGE) & (x > 0)) | ((boxes[:, 1] <= y + EDGE) & (y > 0))
        | ((boxes[:, 2] >= x + w - EDGE) & (x + w < width))
        | ((boxes[:, 3] >= y + h - EDGE) & (y + h < height)))

    pairs = []
    for i, (ax, ay, aw, ah) in enumerate(tiles):
        for j in range(i + 1, len(tiles)):
            bx, by, bw, bh = tiles[j]
            region = np.array([max(ax, bx), max(ay, by), min(ax + aw, bx + bw), min(ay + ah, by + bh)], float)
            if region[2] <= region[0] or region[3] <= region[1] or not len(found[i]) or not len(found[j]):
                continue
            a, b = found[i], found[j]
            seen_a, seen_b = a[:, :4].copy(), b[:, :4].copy()
            for seen in (seen_a, seen_b):
                seen[:, [0, 2]] = seen[:, [0, 2]].clip(region[0], region[2])
                seen[:, [1, 3]] = seen[:, [1, 3]].clip(region[1], region[3])
            score = iou(seen_a, seen_b)
            # Potongan tipis di tepi: cukup jika sebagian besar isinya ada di kotak tetangganya.
            shared = overlap(a[:, :4], b[:, :4])
            inside_b = shared / np.maximum(area(a[:, :4]), 1e-9)[:, None] * truncated[start[i] : start[i + 1], None]
            inside_a = shared / np.maximum(area(b[:, :4]), 1e-9)[None] * truncated[start[j] : start[j + 1]][None]
            score = np.maximum(score, np.maximum(inside_a, inside_b)) * (a[:, 5][:, None] == b[:, 5][None])
            for p, q in np.argwhere(score >= SAME):
                first, second = start[i] + p, start[j] + q
                pairs.append((min(boxes[first, 4], boxes[second, 4]), score[p, q], first, second))

    # Pasangan paling yakin lebih dulu, supaya tebakan lemah tidak merebut pasangan kotak yang benar.
    # Satu kelompok hanya memuat satu kotak dari setiap tile.
    group = {number: {number} for number in range(count)}
    for _, _, p, q in sorted(pairs, key=lambda pair: (-pair[0], -pair[1], pair[2], pair[3])):
        first, second = group[p], group[q]
        if first is second or {owner[k] for k in first} & {owner[k] for k in second}:
            continue
        first |= second
        for member in second:
            group[member] = first

    result = []
    for members in {id(m): m for m in group.values()}.values():
        rows = np.array(sorted(members))
        whole = rows[~truncated[rows]]
        if len(whole):
            best = boxes[whole[boxes[whole, 4].argmax()], :4]
        else:  # Tidak ada tile yang melihatnya utuh: gabungkan potongannya.
            best = np.concatenate([boxes[rows, :2].min(axis=0), boxes[rows, 2:4].max(axis=0)])
        strongest = boxes[rows[boxes[rows, 4].argmax()]]
        result.append([*best, strongest[4], strongest[5]])
    result = np.array(result)
    return result[np.argsort(-result[:, 4], kind="stable")]


def tally(predicted, truth, minimum):
    """(benar, salah, terlewat) pada IoU 0,5 untuk kotak dengan keyakinan minimal `minimum`."""
    predicted = predicted[predicted[:, 4] >= minimum]
    score = iou(predicted[:, :4], truth[:, 1:]) * (predicted[:, 5][:, None] == truth[:, 0][None])
    used, hits = set(), 0
    for row in score:
        options = [k for k in np.argsort(-row) if row[k] >= 0.5 and k not in used]
        if options:
            used.add(options[0])
            hits += 1
    return hits, len(predicted) - hits, len(truth) - hits


def save(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", required=True, help="file .pt hasil training")
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--device", default=None)
    parser.add_argument("--split", default="test", choices=["test", "val"])
    parser.add_argument("--conf", type=float, default=0.25, help="batas keyakinan untuk hasil_per_gambar.csv")
    options = parser.parse_args()

    from types import SimpleNamespace

    import torch
    from ultralytics import YOLO
    from ultralytics.engine.validator import BaseValidator
    from ultralytics.utils.metrics import ap_per_class

    root = Path(__file__).resolve().parent
    images = json.loads((root / "gambar_utuh.json").read_text(encoding="utf-8"))
    images = [image for image in images if image["split"] in (options.split, ROBUSTNESS)]
    if not any(image["split"] == options.split for image in images):
        raise SystemExit(f"Split {options.split} kosong")
    model = YOLO(options.model)
    # Pencocokan dan rumus AP dipinjam dari Ultralytics, supaya setara dengan mAP per tile.
    thresholds = SimpleNamespace(iouv=torch.linspace(0.5, 0.95, 10))
    details = []
    for number, image in enumerate(images, 1):
        print(f"\r{number}/{len(images)} gambar", end="", flush=True)
        folder = root / "images" / image["split"]
        found = []
        for first in range(0, len(image["tile"]), options.batch):
            part = image["tile"][first : first + options.batch]
            outputs = model.predict(
                [str(folder / tile["file"]) for tile in part], imgsz=options.imgsz, conf=0.001, iou=0.7,
                max_det=300, batch=options.batch, device=options.device, verbose=False)
            for tile, output in zip(part, outputs, strict=True):
                rows = output.boxes.data.cpu().numpy()[:, :6].astype(float)
                rows[:, :4] += [tile["x"], tile["y"], tile["x"], tile["y"]]
                found.append(rows)
        tiles = [(tile["x"], tile["y"], tile["w"], tile["h"]) for tile in image["tile"]]
        predicted = merge(tiles, found, image["lebar"], image["tinggi"])
        truth = np.array(image["kotak"], float).reshape(-1, 5)
        truth[:, 3:] += truth[:, 1:3]
        correct = np.zeros((len(predicted), 10), bool)
        if len(predicted) and len(truth):
            correct = BaseValidator.match_predictions(
                thresholds, torch.tensor(predicted[:, 5]), torch.tensor(truth[:, 0]),
                torch.tensor(iou(truth[:, 1:], predicted[:, :4]))).numpy()
        details.append((image, predicted, truth, correct))
    print()

    rows = []
    for condition in ("semua", *CONDITIONS, ROBUSTNESS):
        chosen = [
            item for item in details
            if (item[0]["split"] == ROBUSTNESS) == (condition == ROBUSTNESS)
            and condition in ("semua", ROBUSTNESS, item[0]["kondisi"])]
        if not chosen:
            if condition != ROBUSTNESS:
                print(f"{condition}: tidak ada gambar, dilewati")
            continue
        predicted, truth, correct = (np.concatenate([item[k] for item in chosen]) for k in (1, 2, 3))
        scores = dict.fromkeys(("precision", "recall", "mAP50", "mAP50-95"), 0.0)
        if len(truth) == 0:
            scores = dict.fromkeys(scores, "")  # Tanpa objek, mAP tidak terdefinisi.
        elif correct.any():
            _, _, p, r, _, ap, *_ = ap_per_class(correct, predicted[:, 4], predicted[:, 5], truth[:, 0])
            values = (p.mean(), r.mean(), ap[:, 0].mean(), ap.mean())
            scores = dict(zip(scores, (round(float(value), 4) for value in values), strict=True))
        rows.append({"kondisi": condition, "gambar": len(chosen), "objek": len(truth), **scores})
    save(root / "hasil_gambar_utuh.csv", rows)

    table = []
    for image, predicted, truth, _ in details:
        hits, wrong, missed = tally(predicted, truth, options.conf)
        table.append({
            "file": image["file"], "split": image["split"], "sumber": image["sumber"],
            "kondisi": image["kondisi"], "kecerahan": image["kecerahan"], "blur": image["blur"],
            "objek": len(truth), "benar": hits, "terlewat": missed, "salah": wrong})
    save(root / "hasil_per_gambar.csv", table)

    print("  ".join(f"{name:>12s}" for name in rows[0]))
    for row in rows:
        note = f"  (kurang dari {MIN_IMAGES} gambar, belum bisa disimpulkan)" if row["gambar"] < MIN_IMAGES else ""
        print("  ".join(f"{value!s:>12s}" for value in row.values()) + note)
    print("\nTersimpan di hasil_gambar_utuh.csv dan hasil_per_gambar.csv")


if __name__ == "__main__":
    main()
