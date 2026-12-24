import cv2
import numpy as np
import pytest
from conftest import wait_for

from app.assist import Cache, find_spots, snap, Spot


def field(shift=(0, 0), holes=((300, 200), (380, 240), (330, 300)), seed=1):
    """Daun hijau bertekstur di atas tanah yang diam. Daunnya bergeser, tanahnya tidak."""
    rng = np.random.default_rng(seed)
    soil = cv2.resize(rng.integers(40, 90, (80, 107, 1), dtype=np.uint8), (640, 480))
    image = np.dstack([soil * 0.8, soil * 0.85, soil * 1.0]).astype(np.uint8)
    leaf = cv2.resize(rng.integers(0, 24, (120, 160), dtype=np.uint8), (640, 480)).astype(np.float32)
    green = np.dstack([50 + leaf, 140 + leaf, 70 + leaf]).astype(np.uint8)
    mask = np.zeros((480, 640), np.uint8)
    cv2.ellipse(mask, (340, 240), (230, 130), 15, 0, 360, 255, -1)
    for x, y in holes:
        cv2.ellipse(mask, (x, y), (11, 15), 0, 0, 360, 0, -1)
    move = np.float32([[1, 0, shift[0]], [0, 1, shift[1]]])
    green, mask = (cv2.warpAffine(part, move, (640, 480)) for part in (green, mask))
    image[mask > 0] = green[mask > 0]
    return image


def centers(spots):
    return [(s.box[0] + s.box[2] / 2, s.box[1] + s.box[3] / 2) for s in spots]


def near(found, x, y, limit=4):
    return any(abs(a - x) < limit and abs(b - y) < limit for a, b in found)


def test_holes_are_found_and_gaps_are_not():
    spots = [s for s in find_spots(field()) if s.score >= 0.45]
    assert all(near(centers(spots), *hole) for hole in ((300, 200), (380, 240), (330, 300)))
    assert len(spots) <= 4
    assert not [s for s in find_spots(field(holes=())) if s.score >= 0.45 and near([(340, 240)], *centers([s])[0], 150)]


def test_spots_in_ignored_areas_are_skipped():
    found = centers(find_spots(field(), [[280, 170, 50, 60]]))
    assert not near(found, 300, 200) and near(found, 380, 240)


@pytest.mark.parametrize("image", [np.zeros((20, 20, 3), np.uint8), np.full((200, 300, 3), 90, np.uint8)])
def test_plain_images_have_no_spots(image):
    assert find_spots(image) == []


def test_snapping_prefers_close_and_similar_holes():
    spots = [Spot((100, 100, 20, 20), 0.6), Spot((150, 100, 20, 20), 0.6), Spot((104, 100, 90, 90), 2.0)]
    assert snap((108, 104, 22, 20), spots) == (100, 100, 20, 20)
    assert snap((400, 400, 20, 20), spots) is None


def test_cache_keeps_the_latest_results():
    cache, calls = Cache(2), []
    for key in "aabca":
        cache.get(key, lambda key=key: calls.append(key))
    assert calls == ["a", "b", "c", "a"]


@pytest.fixture
def flight(workspace, tmp_path):
    """Video 3 detik: daun bergeser 60 piksel per detik di atas tanah yang diam."""
    path = tmp_path / "terbang.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, (640, 480))
    for number in range(90):
        writer.write(field((-60 + 2 * number, number * 0.5)))
    writer.release()
    client = workspace.client
    video = client.post(f"{workspace.url}/videos", files={"file": (path.name, path.read_bytes())}).json()
    wait_for(client, client.post(f"/api/videos/{video['id']}/extract", json={"fps": 1}).json()["id"])
    return video, workspace.images(video_id=video["id"])


def test_boxes_are_suggested_where_the_leaf_went(workspace, flight):
    video, frames = flight
    hole, edge = workspace.add_class("lubang"), workspace.add_class("tepi_rusak")

    def box(class_id, x, y, track, **extra):
        return {"class_id": class_id, "x": x, "y": y, "w": 26, "h": 32, "track": track, "keyframe": True, **extra}

    # Digambar sedikit meleset; untuk lubang, usulannya merapat ke bentuk aslinya.
    workspace.save(frames[0]["id"], [
        box(hole, 300 - 60 - 17, 200 - 14, 1), box(edge, 380 - 60 - 13, 240 - 16, 2),
        box(hole, 330 - 60 - 13, 300 - 16, 3)], "in_progress")
    url = f"/api/images/{frames[1]['id']}/carry"
    found = {item["track"]: item for item in workspace.client.get(url).json()}
    assert set(found) == {1, 2, 3}
    for track, x, y in ((1, 300, 215), (2, 380, 255), (3, 330, 315)):
        left, top, w, h = found[track]["box"]
        assert abs(left + w / 2 - x) < 6 and abs(top + h / 2 - y) < 6, found[track]
    assert [found[t]["snapped"] for t in (1, 2, 3)] == [True, False, True]

    # Yang sudah diteruskan, dan yang sudah diakhiri, tidak diusulkan lagi.
    workspace.save(frames[1]["id"], [box(hole, 290, 200, 1)], "in_progress")
    workspace.client.post(f"/api/videos/{video['id']}/tracks/3/end", json={"image_id": frames[1]["id"]})
    assert [item["track"] for item in workspace.client.get(url).json()] == [2]
    assert workspace.client.get(f"/api/images/{frames[0]['id']}/carry").json() == []
    # Hanya dari frame tepat sebelumnya.
    assert [i["track"] for i in workspace.client.get(f"/api/images/{frames[2]['id']}/carry").json()] == [1]


def test_missing_video_leaves_suggestions_empty(workspace, flight, settings):
    video, frames = flight
    label = workspace.add_class("lubang")
    workspace.save(frames[0]["id"], [
        {"class_id": label, "x": 230, "y": 190, "w": 26, "h": 32, "track": 1, "keyframe": True}], "in_progress")
    for path in settings.data_dir.glob("projects/*/videos/*/video.*"):
        path.unlink()
    item = workspace.client.get(f"/api/images/{frames[1]['id']}/carry").json()[0]
    assert item["box"] is None
    job = workspace.client.post(
        f"/api/videos/{video['id']}/tracks/1/follow", json={"image_id": frames[0]["id"]}).json()
    assert "video asli tidak ada" in wait_for(workspace.client, job["id"])["message"]


def test_spots_endpoint(workspace):
    workspace.upload(("daun.png", cv2.imencode(".png", field())[1].tobytes()))
    image = workspace.images()[0]["id"]
    spots = workspace.client.get(f"/api/images/{image}/spots").json()
    assert 3 <= len(spots) <= 6
    assert spots[0]["score"] >= spots[-1]["score"] >= 0.45
    assert workspace.client.get(f"/api/images/{image}/carry").json() == []
