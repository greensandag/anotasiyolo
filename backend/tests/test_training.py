"""Training sungguhan. Hanya berjalan jika Ultralytics terpasang dan bobotnya diberikan:

ANOTASIYOLO_WEIGHTS=/lokasi/yolo26n.pt python run.py test
"""

import csv
import os
import subprocess
import sys
from importlib.util import find_spec

import cv2
import numpy as np
import pytest
from conftest import wait_for

WEIGHTS = os.environ.get("ANOTASIYOLO_WEIGHTS")

pytestmark = pytest.mark.skipif(
    not WEIGHTS or find_spec("ultralytics") is None, reason="butuh ultralytics dan bobot YOLO26"
)


def test_export_trains_one_epoch(workspace, tmp_path, make_image):
    label = workspace.add_class("kotak")
    workspace.upload(*[(f"{i}.jpg", make_image(i, (320, 240))) for i in range(12)])
    for number, image in enumerate(workspace.images()):
        boxes = [] if number == 0 else [{"class_id": label, "x": 40, "y": 30, "w": 90, "h": 70}]
        workspace.save(image["id"], boxes, status="done" if boxes else "no_objects")
    dataset = tmp_path / "dataset hasil"
    report = workspace.export(target="folder", folder=str(dataset)).json()
    assert [check["state"] for check in report["checks"]] == ["ok", "ok"], report

    # Dijalankan dari folder lain untuk memastikan data.yaml tidak bergantung pada lokasi.
    code = (
        "import sys; from ultralytics import YOLO\n"
        "if __name__ == '__main__':\n"
        " YOLO(sys.argv[1]).train(data=sys.argv[2], epochs=1, imgsz=160, batch=4, workers=0,"
        " device='cpu', project=sys.argv[3], plots=False)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code, WEIGHTS, str(dataset / "data.yaml"), str(tmp_path / "runs")],
        cwd=tmp_path, capture_output=True, text=True,
        env={**os.environ, "YOLO_OFFLINE": "true", "YOLO_AUTOINSTALL": "false",
             "YOLO_CONFIG_DIR": str(tmp_path)},
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output[-3000:]
    assert list(tmp_path.glob("runs/**/last.pt"))
    assert "corrupt" not in output.replace("0 corrupt", ""), output[-3000:]


def test_evaluation_per_condition(workspace, tmp_path):
    """Skrip yang disertakan di dataset menghasilkan mAP untuk setiap kondisi yang ada."""
    label = workspace.add_class("lubang")
    files = []
    for number in range(24):
        gray = (np.random.default_rng(number).random((200, 200, 3)) * 200 + 30).astype(np.uint8)
        if number % 2:
            gray = cv2.GaussianBlur(gray, (0, 0), 4)
        if number % 4 > 1:
            gray = (gray * 0.3).astype(np.uint8)
        files.append((f"{number}.png", cv2.imencode(".png", gray)[1].tobytes()))
    workspace.upload(*files)
    for image in workspace.images():
        workspace.save(image["id"], [{"class_id": label, "x": 40, "y": 30, "w": 90, "h": 70}])
    dataset = tmp_path / "dataset"
    options = {"train": 30, "val": 20, "test": 50, "target": "folder", "folder": str(dataset)}
    report = workspace.export(**options).json()
    assert report["ok"], report
    present = {state for state, count in report["conditions"]["test"].items() if count}
    assert len(present) >= 3
    result = subprocess.run(
        [sys.executable, str(dataset / "evaluasi_per_kondisi.py"), "--model", WEIGHTS,
         "--imgsz", "160", "--device", "cpu"],
        cwd=tmp_path, capture_output=True, text=True,
        env={**os.environ, "YOLO_OFFLINE": "true", "YOLO_CONFIG_DIR": str(tmp_path)},
    )
    assert result.returncode == 0, (result.stdout + result.stderr)[-3000:]
    with (dataset / "hasil_per_kondisi.csv").open(encoding="utf-8-sig") as file:
        rows = {row["kondisi"]: row for row in csv.DictReader(file)}
    assert set(rows) == {"semua", *present}
    counts = {state: int(row["gambar"]) for state, row in rows.items()}
    assert counts.pop("semua") == sum(counts.values()) == 12
    assert all(int(row["objek"]) == int(row["gambar"]) for row in rows.values())


def test_robustness_videos_are_evaluated_apart(client, workspace, tmp_path, make_image):
    client.post(f"{workspace.url}/guide")
    label = workspace.get()["classes"][0]["id"]
    for index, plot in enumerate(("L1_P01", "L1_P02", "L1_P03")):
        workspace.upload(*[(f"{plot}_{i}.jpg", make_image(index * 10 + i, (200, 200))) for i in range(4)])
    path = tmp_path / "L1_P03_300cm.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (200, 200))
    for number in range(3):
        writer.write(np.full((200, 200, 3), 60 * number + 20, np.uint8))
    writer.release()
    video = client.post(f"{workspace.url}/videos", files={"file": (path.name, path.read_bytes())}).json()
    wait_for(client, client.post(f"/api/videos/{video['id']}/extract", json={"fps": 10}).json()["id"])
    client.patch(f"/api/videos/{video['id']}", json={"robustness": True})
    for image in workspace.images():
        track = {"track": 1} if image["video_id"] else {}
        saved = workspace.save(
            image["id"], [{"class_id": label, "x": 40, "y": 30, "w": 90, "h": 70, **track}])
        assert saved.status_code == 200, saved.text
    client.post(f"/api/videos/{video['id']}/finish")
    client.patch(f"{workspace.url}/plan", json={
        "splits": {"L1_P01": "train", "L1_P02": "val", "L1_P03": "test"}})
    dataset = tmp_path / "dataset"
    report = workspace.export(split_mode="plan", target="folder", folder=str(dataset)).json()
    assert report["ok"], report
    result = subprocess.run(
        [sys.executable, str(dataset / "evaluasi_per_kondisi.py"), "--model", WEIGHTS,
         "--imgsz", "160", "--device", "cpu"],
        cwd=tmp_path, capture_output=True, text=True,
        env={**os.environ, "YOLO_OFFLINE": "true", "YOLO_CONFIG_DIR": str(tmp_path)},
    )
    assert result.returncode == 0, (result.stdout + result.stderr)[-3000:]
    with (dataset / "hasil_per_kondisi.csv").open(encoding="utf-8-sig") as file:
        rows = {row["kondisi"]: int(row["gambar"]) for row in csv.DictReader(file)}
    assert rows["semua"] == 4 and rows["ketahanan"] == 3

    # Pada gambar yang tidak dipotong, kedua skrip harus sepakat.
    result = subprocess.run(
        [sys.executable, str(dataset / "evaluasi_gambar_utuh.py"), "--model", WEIGHTS,
         "--imgsz", "160", "--device", "cpu"],
        cwd=tmp_path, capture_output=True, text=True,
        env={**os.environ, "YOLO_OFFLINE": "true", "YOLO_CONFIG_DIR": str(tmp_path)},
    )
    assert result.returncode == 0, (result.stdout + result.stderr)[-3000:]
    with (dataset / "hasil_gambar_utuh.csv").open(encoding="utf-8-sig") as file:
        whole = {row["kondisi"]: int(row["gambar"]) for row in csv.DictReader(file)}
    assert whole == rows
