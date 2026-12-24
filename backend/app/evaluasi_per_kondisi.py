"""Hitung mAP model untuk setiap kondisi gambar di split test.

Pakai, dari folder dataset ini:
  python evaluasi_per_kondisi.py --model runs/detect/train/weights/best.pt --imgsz 640

Hasilnya dicetak dan disimpan ke hasil_per_kondisi.csv. Kalau dataset ini berisi tile,
mAP di sini adalah mAP per tile, bukan per gambar utuh.
"""

import argparse
import csv
from pathlib import Path

CONDITIONS = ("terang-tajam", "terang-kabur", "gelap-tajam", "gelap-kabur")
# Video dari ketinggian lain, jika ada di dataset ini.
ROBUSTNESS = "ketahanan"
MIN_IMAGES = 30


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", required=True, help="file .pt hasil training")
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--device", default=None)
    parser.add_argument("--split", default="test", choices=["test", "val"])
    options = parser.parse_args()

    from ultralytics import YOLO

    root = Path(__file__).resolve().parent
    rows = []
    for condition in ("semua", *CONDITIONS, ROBUSTNESS):
        suffix = "" if condition == "semua" else f"-{condition}"
        data = root / f"data{suffix}.yaml"
        listing = root / f"{options.split}{suffix}.txt"
        if condition in ("semua", ROBUSTNESS):
            folder = root / "images" / (options.split if condition == "semua" else ROBUSTNESS)
            count = len(list(folder.iterdir())) if folder.is_dir() else 0
        else:
            count = len(listing.read_text(encoding="utf-8").split("\n")) - 1 if listing.exists() else 0
        if not count and condition == ROBUSTNESS:
            continue
        if not count:
            print(f"{condition}: tidak ada gambar, dilewati")
            continue
        # Model dimuat ulang supaya setiap kondisi dinilai dari keadaan yang sama.
        metrics = YOLO(options.model).val(
            data=str(data), split=options.split, imgsz=options.imgsz, batch=options.batch,
            device=options.device, plots=False, verbose=False, workers=0,
            project=str(root / "evaluasi"), name=condition, exist_ok=True,
        )
        box = metrics.box
        rows.append({
            "kondisi": condition, "gambar": count,
            "objek": int(sum(metrics.nt_per_class)) if metrics.nt_per_class is not None else 0,
            "precision": round(float(box.mp), 4), "recall": round(float(box.mr), 4),
            "mAP50": round(float(box.map50), 4), "mAP50-95": round(float(box.map), 4),
        })
    if not rows:
        raise SystemExit(f"Split {options.split} kosong")
    with (root / "hasil_per_kondisi.csv").open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print()
    print("  ".join(f"{name:>12s}" for name in rows[0]))
    for row in rows:
        note = f"  (kurang dari {MIN_IMAGES} gambar, belum bisa disimpulkan)" if row["gambar"] < MIN_IMAGES else ""
        print("  ".join(f"{value!s:>12s}" for value in row.values()) + note)
    print("\nTersimpan di hasil_per_kondisi.csv")


if __name__ == "__main__":
    main()
