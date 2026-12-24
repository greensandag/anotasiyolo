import csv
import io

import cv2
import numpy as np
import pytest
import yaml
from conftest import wait_for
from PIL import Image as Pillow
from sqlalchemy import text

from app.quality import measure, measure_box
from app.tiling import clip_to_tile, tiles_of


@pytest.fixture(scope="module")
def scene():
    """Garis, tepi, dan tekstur, seperti daun di atas tanah."""
    rng = np.random.default_rng(3)
    image = cv2.resize(rng.integers(40, 200, (60, 60), dtype=np.uint8), (480, 480),
                       interpolation=cv2.INTER_NEAREST)
    for _ in range(40):
        a, b = rng.integers(0, 480, (2, 2))
        cv2.line(image, tuple(map(int, a)), tuple(map(int, b)), int(rng.integers(0, 255)), 2)
    return image


def png(gray):
    return cv2.imencode(".png", gray)[1].tobytes()


def motion(gray, length, vertical=False):
    kernel = np.zeros((length, length), np.float32)
    kernel[(slice(None), length // 2) if vertical else length // 2] = 1 / length
    return cv2.filter2D(gray, -1, kernel)


def test_blur_grows_with_blurring(scene):
    values = [measure(scene).blur, *(measure(cv2.GaussianBlur(scene, (0, 0), s)).blur for s in (1, 2, 4, 8))]
    assert values == sorted(values)
    assert values[0] < 0.4 < 0.7 < values[-1]


@pytest.mark.parametrize("vertical", [False, True])
def test_motion_blur_is_seen_in_both_directions(scene, vertical):
    assert measure(motion(scene, 21, vertical)).blur > measure(scene).blur + 0.2


def test_darkness_is_not_mistaken_for_blur(scene):
    dark = (scene * 0.3).astype(np.uint8)
    assert measure(dark).blur == pytest.approx(measure(scene).blur, abs=0.03)
    assert measure(dark).brightness < measure(scene).brightness * 0.35


def test_flat_image_counts_as_blurred():
    assert measure(np.full((50, 50), 120, np.uint8)) == (120, 1)


def test_box_quality_is_local(scene):
    half = scene.copy()
    half[:, 240:] = cv2.GaussianBlur(scene, (0, 0), 6)[:, 240:] // 3
    sharp, blurred = measure_box(half, 80, 200, 20, 20), measure_box(half, 380, 200, 20, 20)
    assert blurred.blur > sharp.blur + 0.2 and blurred.brightness < sharp.brightness / 2
    assert measure_box(half, 0, 0, 1, 1).blur <= 1  # box sangat kecil di sudut tetap terukur


def test_conditions_filter_and_thresholds(workspace, scene):
    dark, soft = (scene * 0.3).astype(np.uint8), cv2.GaussianBlur(scene, (0, 0), 6)
    workspace.upload(("a.png", png(scene)), ("b.png", png(soft)), ("c.png", png(dark)),
                     ("d.png", png((soft * 0.3).astype(np.uint8))))
    names = {
        state: [image["file_name"] for image in workspace.images(condition=state)]
        for state in ("terang-tajam", "terang-kabur", "gelap-tajam", "gelap-kabur")
    }
    assert list(names.values()) == [["a.png"], ["b.png"], ["c.png"], ["d.png"]]
    workspace.client.patch(workspace.url, json={"dark_below": 0, "blur_above": 1})
    assert len(workspace.images(condition="terang-tajam")) == 4
    points = workspace.client.get(f"{workspace.url}/quality").json()
    assert len(points["ids"]) == 4


def test_old_images_can_be_measured_later(workspace, engine, scene):
    workspace.upload(("a.png", png(scene)))
    expected = workspace.images()[0]["blur"]
    with engine.begin() as connection:
        connection.execute(text("UPDATE image SET blur = NULL, brightness = NULL"))
    assert workspace.get()["unmeasured"] == 1
    job = workspace.client.post(f"{workspace.url}/quality").json()
    assert wait_for(workspace.client, job["id"])["message"] == "1 gambar diukur"
    assert (workspace.get()["unmeasured"], workspace.images()[0]["blur"]) == (0, expected)


def test_box_quality_endpoint(workspace, scene):
    label = workspace.add_class("x")
    half = scene.copy()
    half[:, 240:] = cv2.GaussianBlur(scene, (0, 0), 6)[:, 240:] // 3
    workspace.upload(("a.png", png(half)))
    [image] = workspace.images()
    box = {"class_id": label, "y": 200, "w": 30, "h": 30}
    workspace.save(image["id"], [{**box, "x": 60}, {**box, "x": 390}])
    result = workspace.client.get(f"/api/images/{image['id']}/box-quality").json()
    # Cahaya dinilai dari gambarnya, blur dari box-nya.
    light = "gelap" if image["brightness"] < 90 else "terang"
    assert [item["condition"] for item in result] == [f"{light}-tajam", f"{light}-kabur"]
    assert result[1]["brightness"] < result[0]["brightness"] / 2


@pytest.mark.parametrize(("size", "tile", "overlap"), [
    ((3840, 2160), 640, 0.2), ((1920, 1080), 640, 0), ((641, 640), 640, 0.5), ((500, 2000), 640, 0.2),
])
def test_tiles_cover_everything(size, tile, overlap):
    width, height = size
    tiles = tiles_of(width, height, tile, overlap)
    covered = np.zeros((height, width), np.uint8)
    for x, y, w, h in tiles:
        assert (w, h) == (min(tile, width), min(tile, height))
        assert 0 <= x <= width - w and 0 <= y <= height - h
        covered[y : y + h, x : x + w] = 1
    assert covered.all()
    # Objek yang tidak lebih besar dari bagian tumpang tindih selalu utuh di salah satu tile.
    side = round(tile * overlap) - 1
    if side > 0:
        rng = np.random.default_rng(1)
        for _ in range(200):
            box = (rng.uniform(0, width - side), rng.uniform(0, height - side), side, side)
            assert max(c[1] for t in tiles if (c := clip_to_tile(box, t))) > 0.999


def test_tiled_labels_match_pixels(workspace, tmp_path):
    """Setiap piksel merah di tile harus berada di dalam labelnya, dan sebaliknya."""
    label = workspace.add_class("merah")
    rng = np.random.default_rng(8)
    boxes = [(100, 100, 30, 20), (395, 300, 40, 30), (780, 590, 20, 10), (0, 0, 25, 25), (600, 380, 50, 50)]
    files = []
    for number in range(6):
        picture = np.full((600, 800, 3), 60 + number, np.uint8)
        picture[::7] = rng.integers(0, 100)
        picture[..., 0] = 0
        for x, y, w, h in boxes:
            picture[y : y + h, x : x + w] = (255, 0, 0)
        output = io.BytesIO()
        Pillow.fromarray(picture).save(output, "PNG")
        files.append((f"{number}.png", output.getvalue()))
    workspace.upload(*files)
    for image in workspace.images():
        workspace.save(image["id"], [
            {"class_id": label, "x": x, "y": y, "w": w, "h": h} for x, y, w, h in boxes])
    target = tmp_path / "o"
    report = workspace.export(
        tile=256, overlap=20, min_visible=1, empty_tiles=50, target="folder", folder=str(target)).json()
    assert report["ok"], report
    seen = 0
    for path in target.glob("images/*/*.png"):
        picture = np.asarray(Pillow.open(path))
        assert picture.shape == (256, 256, 3)
        red = picture[..., 0] == 255
        drawn = np.zeros_like(red)
        lines = (target / "labels" / path.parent.name / f"{path.stem}.txt").read_text().splitlines()
        for line in lines:
            x, y, w, h = (float(v) * 256 for v in line.split()[1:])
            drawn[round(y - h / 2) : round(y + h / 2), round(x - w / 2) : round(x + w / 2)] = True
        assert (red == drawn).all(), path.name
        seen += len(lines)
    assert seen >= 30
    # Val dan test memuat semua tile; hanya train yang dikurangi.
    per_image = len(tiles_of(800, 600, 256, 0.2))
    files_per_split = {s: len(list((target / "images" / s).iterdir())) for s in ("train", "val", "test")}
    assert files_per_split["val"] == files_per_split["test"] == per_image
    assert files_per_split["train"] < 4 * per_image
    assert any("tile kosong" in warning for warning in report["warnings"])


def test_barely_visible_objects_are_not_labelled(workspace, tmp_path, make_image):
    label = workspace.add_class("x")
    workspace.upload(("a.jpg", make_image(1, (400, 200))), ("b.jpg", make_image(2, (400, 200))))
    for image in workspace.images():
        # Tile 200 piksel tanpa tumpang tindih: 5 dari 40 piksel berada di tile kedua.
        workspace.save(image["id"], [{"class_id": label, "x": 165, "y": 80, "w": 40, "h": 40}])
    options = {"tile": 200, "overlap": 0, "empty_tiles": 100, "target": "folder", "test": 0,
               "train": 50, "val": 50}
    report = workspace.export(**options, min_visible=30, folder=str(tmp_path / "a")).json()
    assert sum(split["objects"] for split in report["splits"].values()) == 2
    assert any("tidak dilabeli" in warning for warning in report["warnings"])
    report = workspace.export(**options, min_visible=10, folder=str(tmp_path / "b")).json()
    assert sum(split["objects"] for split in report["splits"].values()) == 4


def test_export_describes_conditions(workspace, tmp_path, scene):
    label = workspace.add_class("lubang")
    files = []
    for number in range(20):
        picture = cv2.GaussianBlur(scene, (0, 0), 6) if number % 2 else scene
        files.append((f"{number}.png", png(np.roll(picture, number, axis=0))))
    workspace.upload(*files)
    for image in workspace.images():
        workspace.save(image["id"], [{"class_id": label, "x": 100, "y": 90, "w": 40, "h": 30}])
    target = tmp_path / "o"
    report = workspace.export(
        train=40, val=10, test=50, target="folder", folder=str(target)).json()
    test = report["conditions"]["test"]
    assert test["terang-tajam"] + test["terang-kabur"] == 10 and test["gelap-tajam"] == 0
    assert any("gelap-tajam" in warning for warning in report["warnings"])
    listed = (target / "test-terang-kabur.txt").read_text().splitlines()
    assert len(listed) == test["terang-kabur"]
    assert all((target / line).is_file() for line in listed)
    data = yaml.safe_load((target / "data-terang-kabur.yaml").read_text())
    assert data["test"] == "test-terang-kabur.txt" and "path" not in data
    with (target / "kualitas_box.csv").open(encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == 20 and {row["kelas"] for row in rows} == {"lubang"}
    with (target / "kualitas_gambar.csv").open(encoding="utf-8-sig") as file:
        stored = {row["file"]: float(row["blur"]) for row in csv.DictReader(file)}
    assert stored == {image["file_name"]: image["blur"] for image in workspace.images()}


def test_cancelled_export_leaves_nothing(workspace, make_image, settings):
    label = workspace.add_class("x")
    workspace.upload(*[(f"{i}.jpg", make_image(i, (1500, 1500))) for i in range(12)])
    for image in workspace.images():
        workspace.save(image["id"], [{"class_id": label, "x": 9, "y": 9, "w": 90, "h": 90}])
    started = workspace.client.post(f"{workspace.url}/export", json={"tile": 200}).json()
    assert workspace.client.post(f"{workspace.url}/export", json={}).status_code == 409
    assert workspace.client.delete(workspace.url).status_code == 409
    workspace.client.post(f"/api/jobs/{started['id']}/cancel")
    assert wait_for(workspace.client, started["id"])["state"] == "cancelled"
    folder = settings.project_dir(workspace.id)
    assert sorted(path.name for path in folder.iterdir()) == ["images", "thumbs"]
