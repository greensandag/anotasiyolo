"""Pemilih frame, catatan lapangan, dan evaluasi gambar utuh."""

import csv
import importlib.util
import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from conftest import wait_for

import app.evaluasi_gambar_utuh as whole
from app.picker import TWIN, similarity
from app.tiling import clip_to_tile, tiles_of

SIZE = (320, 240)


def texture(seed, width, height, scale=12):
    rng = np.random.default_rng(seed)
    small = rng.integers(20, 235, (height // scale + 2, width // scale + 2, 3), dtype=np.uint8)
    return cv2.resize(small, (width, height), interpolation=cv2.INTER_CUBIC)


@pytest.fixture
def make_flight(tmp_path):
    """Video dari daftar posisi kamera di atas ladang bertekstur."""

    def build(positions, name="L1_P01_20270110_siang_tajam_150cm.avi", seed=1):
        field = texture(seed, 3000, 400)
        path = tmp_path / name
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 20, SIZE)
        for x in positions:
            writer.write(field[60 : 60 + SIZE[1], int(x) : int(x) + SIZE[0]].copy())
        writer.release()
        return path

    return build


def upload(work, path):
    response = work.client.post(f"{work.url}/videos", files={"file": (path.name, path.read_bytes())})
    assert response.status_code == 201, response.text
    return response.json()


def extract(work, video, **options):
    job = wait_for(work.client, work.client.post(f"/api/videos/{video['id']}/extract", json=options).json()["id"])
    assert job["state"] == "done", job
    return job["message"], next(v for v in work.client.get(f"{work.url}/videos").json() if v["id"] == video["id"])


def frames_of(work, video):
    return sorted(
        work.client.get(f"/api/images/{i['id']}").json()["timestamp_ms"] for i in work.images(video_id=video["id"]))


def test_hovering_gives_few_frames(workspace, make_flight):
    """Drone melayang 8 detik: semuanya gambar yang sama."""
    result, video = extract(workspace, upload(workspace, make_flight([100] * 160)), frames=10)
    assert video["frames"] == 1 and video["picked"] and video["sample_fps"] is not None
    assert "kembar" in result


def test_moving_gives_all_frames_spread_out(workspace, make_flight):
    _, video = extract(workspace, upload(workspace, make_flight(np.linspace(0, 2600, 200))), frames=8)
    assert video["frames"] == 8
    times = frames_of(workspace, video)
    assert min(np.diff(times)) > 400 and times[0] < 2000 and times[-1] > 8000


def test_hover_then_move_takes_frames_from_the_movement(workspace, make_flight):
    path = make_flight([100] * 160 + list(np.linspace(100, 2600, 160)))
    _, video = extract(workspace, upload(workspace, path), frames=6)
    times = frames_of(workspace, video)
    assert len(times) >= 5 and sum(t < 7900 for t in times) == 1


def test_similarity_survives_a_shift_but_not_a_new_place():
    field = cv2.cvtColor(texture(4, 400, 80, 6), cv2.COLOR_BGR2GRAY)
    here = field[:54, :96]
    assert similarity(here, field[4:58, 10:106]) > TWIN + 0.2
    assert similarity(here, field[:54, 200:296]) < TWIN
    flat = np.full((54, 96), 50, np.uint8)
    assert similarity(flat, flat) == 1 and similarity(flat, here) == 0


@pytest.mark.parametrize("options", [{}, {"fps": 2, "frames": 5}, {"frames": 0}, {"fps": 0}])
def test_extract_needs_exactly_one_way(workspace, make_flight, options):
    video = upload(workspace, make_flight([0] * 10))
    assert workspace.client.post(f"/api/videos/{video['id']}/extract", json=options).status_code == 422


def test_notes_are_saved_cleared_and_checked(workspace, make_flight):
    video = upload(workspace, make_flight([0] * 10))
    url = f"/api/videos/{video['id']}"
    assert video["notes"] is None and video["named_distance"] == 150
    saved = workspace.client.patch(url, json={"notes": {"distance_cm": 150, "shutter": 1000, "wind": "lemah"}}).json()
    assert (saved["notes"]["shutter"], saved["notes"]["iso"]) == (1000, None)
    # Mengubah hal lain tidak menghapus catatan.
    assert workspace.client.patch(url, json={"robustness": True}).json()["notes"]["wind"] == "lemah"
    assert workspace.client.patch(url, json={"notes": {"text": "  "}}).json()["notes"] is None
    for bad in ({"iso": 0}, {"wind": "badai"}, {"speed": -1}, {"shutter": 1.5}):
        assert workspace.client.patch(url, json={"notes": bad}).status_code == 422


def test_export_contains_notes_and_whole_images(workspace, make_flight, tmp_path):
    label = workspace.add_class("lubang")
    names = ("DJI_0001.avi", "DJI_0001.avi", "c.avi")
    videos = []
    for seed, name in enumerate(names):
        video = upload(workspace, make_flight(np.linspace(0, 1500, 60), name, seed))
        videos.append(extract(workspace, video, frames=3)[1])
    workspace.client.patch(f"/api/videos/{videos[1]['id']}", json={
        "notes": {"distance_cm": 150, "speed": 0.5, "shutter": 1000, "iso": 400, "wind": "sedang", "text": "daun basah"}})
    for image in workspace.images():
        # Di tengah gambar, jadi terpotong tepi tile 160 piksel.
        workspace.save(image["id"], [{"class_id": label, "x": 100, "y": 90, "w": 120, "h": 60, "track": 1}])
    dataset = tmp_path / "hasil"
    report = workspace.export(
        train=34, val=33, test=33, tile=160, overlap=20, target="folder", folder=str(dataset)).json()
    assert report["ok"], report

    with (dataset / "catatan_video.csv").open(encoding="utf-8-sig") as file:
        rows = {row["sumber"]: row for row in csv.DictReader(file)}
    assert set(rows) == {"DJI_0001.avi", "DJI_0001.avi (2)", "c.avi"}
    noted = rows["DJI_0001.avi (2)"]
    assert (noted["shutter_1_per"], noted["iso"], noted["angin"], noted["catatan"]) == (
        "1000", "400", "sedang", "daun basah")
    assert noted["pengambilan_frame"] == "otomatis" and noted["frame"] == noted["objek"] == "3"
    assert rows["c.avi"]["iso"] == "" and float(noted["kecerahan"]) > 0

    images = json.loads((dataset / "gambar_utuh.json").read_text(encoding="utf-8"))
    assert {image["split"] for image in images} == {"val", "test"} and len(images) == 6
    for image in images:
        assert image["sumber"] in rows and image["kotak"] == [[0, 100, 90, 120, 60]]
        assert (image["lebar"], image["tinggi"]) == SIZE and len(image["tile"]) > 1
        for tile in image["tile"]:
            assert (dataset / "images" / image["split"] / tile["file"]).is_file()
    assert (dataset / "evaluasi_gambar_utuh.py").is_file()


# --- Penggabungan tile ---


def as_seen(boxes, tiles, rng=None):
    """Yang dilaporkan model sempurna di setiap tile: bagian objek yang terlihat."""
    found = []
    for tile in tiles:
        rows = []
        for index, x, y, w, h in boxes:
            if clipped := clip_to_tile((x, y, w, h), tile):
                (left, top, width, height), visible = clipped
                noise = rng.normal(0, 1, 4) if rng else np.zeros(4)
                if visible > 0.1:
                    rows.append([tile.x + left + noise[0], tile.y + top + noise[1],
                                 tile.x + left + width + noise[2], tile.y + top + height + noise[3],
                                 0.5 + visible / 3, index])
        found.append(np.array(rows, float).reshape(-1, 6))
    return found


@pytest.mark.parametrize("noisy", [False, True])
def test_merge_restores_every_object_once(noisy):
    width, height = 3840, 2160
    tiles = tiles_of(width, height, 640, 0.2)
    rng = np.random.default_rng(7)
    boxes = []
    while len(boxes) < 150:
        w, h = rng.uniform(15, 300, 2)
        box = (int(rng.integers(3)), rng.uniform(0, width - w), rng.uniform(0, height - h), w, h)
        corners = np.array([[box[1], box[2], box[1] + w, box[2] + h]])
        if all(whole.overlap(corners, np.array([[b[1], b[2], b[1] + b[3], b[2] + b[4]]]))[0, 0] == 0 for b in boxes):
            boxes.append(box)
    merged = whole.merge(tiles, as_seen(boxes, tiles, rng if noisy else None), width, height)
    assert len(merged) == len(boxes)
    truth = np.array(boxes)
    truth[:, 3:] += truth[:, 1:3]
    assert whole.tally(merged, truth, 0) == (150, 0, 0)
    assert whole.iou(truth[:, 1:], merged[:, :4]).max(axis=1).min() > (0.75 if noisy else 0.999)


def test_weak_guesses_do_not_take_the_partner_of_a_sure_box():
    """Ditemukan dengan model sungguhan: tebakan 0,01 di dalam kotak membuat objeknya terhitung dua kali."""
    tiles = [(0, 0, 100, 100), (60, 0, 100, 100)]
    left = np.array([[50, 20, 100, 60, 0.9, 0]], float)
    right = np.array([[60, 20, 120, 60, 0.9, 0], [60, 20, 100, 60, 0.01, 0]], float)
    merged = whole.merge(tiles, [left, right], 160, 100)
    assert (merged[:, 4] > 0.25).sum() == 1
    assert merged[0, :4].tolist() == [50, 20, 120, 60]


def test_merge_joins_an_object_larger_than_a_tile():
    tiles = tiles_of(1500, 640, 640, 0.2)
    merged = whole.merge(tiles, as_seen([(0, 200, 300, 1100, 80)], tiles), 1500, 640)
    assert merged[:, :4].round().tolist() == [[200, 300, 1300, 380]]


def test_merge_keeps_boxes_from_one_tile_and_other_classes():
    near = np.array([[10, 10, 50, 50, 0.9, 0], [12, 12, 52, 52, 0.8, 0]], float)
    assert len(whole.merge([(0, 0, 100, 100)], [near], 100, 100)) == 2
    other = np.array([[60, 10, 90, 40, 0.9, 1]], float)
    same_place = np.array([[60, 10, 90, 40, 0.7, 0]], float)
    assert len(whole.merge([(0, 0, 100, 100), (50, 0, 100, 100)], [other, same_place], 150, 100)) == 2
    assert whole.merge([(0, 0, 9, 9)], [np.zeros((0, 6))], 9, 9).shape == (0, 6)


def test_script_imports_nothing_from_the_app():
    """Skripnya disalin ke dataset dan harus berjalan sendiri."""
    path = Path(whole.__file__)
    assert "from ." not in path.read_text(encoding="utf-8")
    spec = importlib.util.spec_from_file_location("sendiri", path)
    spec.loader.exec_module(importlib.util.module_from_spec(spec))
