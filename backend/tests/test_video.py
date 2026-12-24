import io
import shutil
import subprocess
import time
import zipfile

import cv2
import numpy as np
import pytest
from sqlmodel import Session, select

from app.hdr import TRANSFER_HLG, TRANSFER_PQ, to_sdr
from app.models import Annotation, Image, Video
from app.tracking import Tracker, iou, lerp, pick_keyframes

SIZE = (320, 240)


def texture(rng, width, height, scale=6):
    small = rng.integers(30, 220, (height // scale + 2, width // scale + 2, 3), dtype=np.uint8)
    return cv2.resize(small, (width, height), interpolation=cv2.INTER_CUBIC)


def true_box(ms):
    """Posisi hama buatan pada waktu tertentu: bergerak berbelok dan membesar perlahan."""
    t = ms / 1000
    size = 36 + 3 * t
    return (30 + 38 * t, 90 + 45 * np.sin(t), size, size * 0.75)


def scene(ms, assets, hidden_from=None):
    leaf, bug = assets
    # Kamera ikut bergoyang, seperti video genggam.
    offset = int(10 + 6 * np.sin(ms / 400))
    frame = leaf[offset : offset + SIZE[1], offset : offset + SIZE[0]].copy()
    if hidden_from is None or ms < hidden_from:
        x, y, w, h = true_box(ms)
        matrix = np.float32([[w / bug.shape[1], 0, x], [0, h / bug.shape[0], y]])
        mask = cv2.warpAffine(np.full(bug.shape[:2], 255, np.uint8), matrix, SIZE)
        frame = np.where(mask[..., None] > 127, cv2.warpAffine(bug, matrix, SIZE), frame)
    return frame


@pytest.fixture(scope="session")
def assets():
    rng = np.random.default_rng(5)
    return texture(rng, 400, 320, 9), texture(rng, 80, 60, 5)


@pytest.fixture
def make_video(tmp_path, assets):
    def build(name="hama.avi", seconds=6.0, fps=30, seed=0, **options):
        path = tmp_path / name
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, SIZE)
        assert writer.isOpened()
        for number in range(int(seconds * fps)):
            frame = scene(number * 1000 / fps, assets, **options)
            if seed:
                frame = cv2.add(frame, np.full_like(frame, seed))
            writer.write(frame)
        writer.release()
        return path

    return build


class VideoSpace:
    def __init__(self, workspace, path, fps=5.0):
        self.workspace, self.client = workspace, workspace.client
        with path.open("rb") as file:
            response = self.client.post(f"{workspace.url}/videos", files={"file": (path.name, file)})
        assert response.status_code == 201, response.text
        self.info = response.json()
        self.url = f"/api/videos/{self.info['id']}"
        if fps:
            assert self.wait(self.client.post(f"{self.url}/extract", json={"fps": fps}))["state"] == "done"

    def wait(self, response):
        assert response.status_code == 202, response.text
        return self.wait_id(response.json()["id"])

    def wait_id(self, job_id):
        for _ in range(600):
            job = self.client.get(f"/api/jobs/{job_id}").json()
            if job["state"] != "running":
                return job
            time.sleep(0.05)
        raise AssertionError("Pekerjaan tidak selesai")

    @property
    def timeline(self):
        return self.client.get(f"{self.url}/timeline").json()

    @property
    def ids(self):
        return [frame["id"] for frame in self.timeline["frames"]]

    def boxes(self, index):
        boxes = self.client.get(f"/api/images/{self.ids[index]}").json()["boxes"]
        return {box["track"]: box for box in boxes}

    def put(self, index, boxes, status="in_progress"):
        response = self.workspace.save(self.ids[index], boxes, status=status)
        assert response.status_code == 200, response.text
        return response.json()

    def box(self, track, x, y=20, w=20, h=20, keyframe=True):
        label = self.workspace.get()["classes"][0]["id"]
        return {"class_id": label, "x": x, "y": y, "w": w, "h": h, "track": track, "keyframe": keyframe}

    def filled(self, track):
        return [i for i in range(len(self.ids)) if track in self.boxes(i)]


@pytest.fixture
def clip(workspace, make_video):
    """2 detik, 5 frame per detik: 10 frame."""
    workspace.add_class("ulat")
    return VideoSpace(workspace, make_video(seconds=2))


def test_frames_match_their_time(workspace, make_video, assets, settings):
    video = VideoSpace(workspace, make_video())
    assert video.info["duration_ms"] == pytest.approx(6000)
    frames = video.timeline["frames"]
    assert len(frames) == 30
    for index, frame in enumerate(frames):
        assert frame["timestamp_ms"] == pytest.approx(index * 200, abs=1)
        stored = cv2.imdecode(np.frombuffer(
            video.client.get(f"/api/images/{frame['id']}/file").content, np.uint8), cv2.IMREAD_COLOR)
        # Dari semua frame asli di sekitarnya, yang paling mirip harus frame yang benar.
        nearby = range(max(0, index * 6 - 3), index * 6 + 4)
        errors = {n: cv2.absdiff(stored, scene(n * 1000 / 30, assets)).mean() for n in nearby}
        assert min(errors, key=errors.get) == index * 6
    names = [image["file_name"] for image in workspace.images(video_id=video.info["id"])]
    assert names[:2] == ["hama_000000.jpg", "hama_000006.jpg"]
    assert not list(settings.data_dir.glob("projects/*/videos/*/frames-*"))


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="butuh ffmpeg untuk membuat video uji")
@pytest.mark.parametrize("suffix", ["mp4", "mov", "mkv"])
def test_variable_frame_rate_and_rotation(workspace, make_video, tmp_path, suffix):
    """Seperti video ponsel: H.264, frame rate berubah-ubah, dan metadata putaran."""
    source, middle, target = make_video(seconds=3), tmp_path / "vfr.mp4", tmp_path / f"ponsel.{suffix}"
    base = ["ffmpeg", "-v", "error", "-y"]
    # Satu detik di tengah kehilangan 2 dari 3 frame.
    drop = "select='not(between(t,1,2))+not(mod(n,3))'"
    subprocess.run([*base, "-i", source, "-vf", drop, "-fps_mode", "vfr", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", middle], check=True)
    subprocess.run([*base, "-display_rotation", "90", "-i", middle, "-c", "copy", target], check=True)
    video = VideoSpace(workspace, target)
    frames = video.timeline["frames"]
    assert [round(frame["timestamp_ms"] / 200) for frame in frames] == list(range(15))
    assert all(0 <= f["timestamp_ms"] - i * 200 < 101 for i, f in enumerate(frames))
    if suffix != "mkv":
        assert (video.info["width"], video.info["height"]) == (240, 320)
    [image] = workspace.images(limit=1)
    assert (image["width"], image["height"]) == (video.info["width"], video.info["height"])


def test_static_video_and_reimport(workspace, tmp_path):
    path = tmp_path / "diam.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, SIZE)
    for _ in range(20):
        writer.write(np.full((SIZE[1], SIZE[0], 3), 90, np.uint8))
    writer.release()
    assert len(VideoSpace(workspace, path).ids) == 10
    with path.open("rb") as file:
        again = workspace.client.post(f"{workspace.url}/videos", files={"file": ("lain.avi", file)})
    assert again.status_code == 409


def test_bad_video_is_refused(workspace, settings):
    for name, status in (("rusak.mp4", 422), ("catatan.txt", 422)):
        response = workspace.client.post(f"{workspace.url}/videos", files={"file": (name, b"x" * 999)})
        assert response.status_code == status
    assert workspace.get()["videos"] == 0
    assert not list(settings.data_dir.glob("projects/*/videos/*"))


def test_cancelled_extraction_leaves_nothing(workspace, make_video, settings, monkeypatch):
    video = VideoSpace(workspace, make_video(), fps=None)
    from app import videos

    original = videos.encode
    monkeypatch.setattr(videos, "encode", lambda *a: time.sleep(0.05) or original(*a))
    started = video.client.post(f"{video.url}/extract", json={"fps": 30})
    assert video.client.post(f"{video.url}/extract", json={"fps": 1}).status_code == 409
    assert video.client.delete(video.url).status_code == 409
    assert video.client.delete(workspace.url).status_code == 409
    time.sleep(0.3)
    video.client.post(f"/api/jobs/{started.json()['id']}/cancel")
    assert video.wait(started)["state"] == "cancelled"
    assert workspace.images() == []
    assert not list(settings.data_dir.rglob("*.jpg"))
    assert video.client.delete(video.url).status_code == 204
    assert not list(settings.data_dir.glob("projects/*/videos/*"))


def test_interpolation_follows_time(clip):
    clip.put(2, [clip.box(7, 10)])
    result = clip.put(6, [clip.box(7, 90, w=40)])
    assert result["status"] == "in_progress"
    assert clip.filled(7) == [2, 3, 4, 5, 6]
    assert [round(clip.boxes(i)[7]["x"], 6) for i in range(2, 7)] == [10, 30, 50, 70, 90]
    assert clip.boxes(4)[7]["w"] == 30
    assert [clip.boxes(i)[7]["keyframe"] for i in range(2, 7)] == [True, False, False, False, True]


def test_editing_an_interpolated_frame_makes_a_keyframe(clip):
    clip.put(0, [clip.box(7, 0)])
    clip.put(8, [clip.box(7, 80)])
    clip.workspace.client.post(f"{clip.url}/finish")
    clip.put(4, [clip.box(7, 100)], status="done")
    assert [clip.boxes(i)[7]["x"] for i in (2, 4, 6)] == [50, 100, 90]
    statuses = [frame["status"] for frame in clip.timeline["frames"]]
    # Yang isinya berubah harus ditinjau lagi; keyframe yang tetap sama tidak terganggu.
    assert statuses == ["done", *["needs_review"] * 3, "done", *["needs_review"] * 3, "done", "no_objects"]


def test_saving_unchanged_interpolation_changes_nothing(clip):
    clip.put(0, [clip.box(7, 0)])
    clip.put(4, [clip.box(7, 40)])
    before = [clip.client.get(f"/api/images/{i}").json()["version"] for i in clip.ids]
    clip.put(2, list(clip.boxes(2).values()))
    after = [clip.client.get(f"/api/images/{i}").json()["version"] for i in clip.ids]
    assert [b - a for a, b in zip(before, after, strict=True)] == [0, 0, 1, *[0] * 7]
    assert clip.boxes(2)[7]["keyframe"] is False


def test_deleting_in_the_middle_leaves_only_that_frame_empty(clip):
    clip.put(0, [clip.box(7, 0)])
    clip.put(8, [clip.box(7, 80)])
    original = clip.boxes(4)
    clip.put(4, [])
    assert clip.filled(7) == [0, 1, 2, 3, 5, 6, 7, 8]
    assert [clip.boxes(i)[7]["x"] for i in (3, 5)] == [30, 50]
    clip.put(4, list(original.values()))  # undo
    assert clip.filled(7) == list(range(9))


def test_undoing_a_continuation_removes_the_fill(clip):
    clip.put(0, [clip.box(7, 0)])
    clip.put(5, [clip.box(7, 50)])
    clip.put(5, [])
    assert clip.filled(7) == [0]


def test_end_and_resume(clip):
    clip.put(0, [clip.box(7, 0)])
    clip.put(9, [clip.box(7, 90)])
    ended = clip.client.post(f"{clip.url}/tracks/7/end", json={"image_id": clip.ids[4]})
    assert ended.status_code == 204
    assert clip.filled(7) == [0, 1, 2, 3]
    assert clip.timeline["tracks"][0]["open"] is False
    clip.put(7, [clip.box(7, 70)])
    assert clip.filled(7) == [0, 1, 2, 3, 7]
    early = clip.client.post(f"{clip.url}/tracks/7/end", json={"image_id": clip.ids[0]})
    assert early.status_code == 422


def test_split_and_merge(clip):
    clip.put(0, [clip.box(7, 0)])
    clip.put(6, [clip.box(7, 60)])
    split = {"image_id": clip.ids[3], "new_track": 8}
    assert clip.client.post(f"{clip.url}/tracks/7/split", json=split).status_code == 204
    assert (clip.filled(7), clip.filled(8)) == ([0, 1, 2], [3, 4, 5, 6])
    assert [clip.boxes(i)[8]["x"] for i in range(3, 7)] == [30, 40, 50, 60]
    assert clip.client.post(f"{clip.url}/tracks/8/merge", json={"into": 7}).status_code == 204
    assert (clip.filled(7), clip.filled(8)) == (list(range(7)), [])
    clip.put(0, [*clip.boxes(0).values(), clip.box(9, 100)])
    assert clip.client.post(f"{clip.url}/tracks/9/merge", json={"into": 7}).status_code == 422


def test_class_changes_across_the_whole_track(clip):
    other = clip.workspace.add_class("kutu")
    clip.put(0, [clip.box(7, 0)])
    clip.put(4, [clip.box(7, 40)])
    clip.put(2, [{**clip.boxes(2)[7], "class_id": other}])
    assert {clip.boxes(i)[7]["class_id"] for i in range(5)} == {other}


def test_deleting_a_track(clip):
    clip.put(0, [clip.box(7, 0), clip.box(8, 200)])
    clip.put(4, [clip.box(7, 40)])
    assert clip.client.delete(f"{clip.url}/tracks/7").status_code == 204
    assert (clip.filled(7), clip.filled(8)) == ([], [0])


def test_video_boxes_need_their_own_track(clip):
    for boxes in ([{**clip.box(7, 0), "track": None}], [clip.box(7, 0), clip.box(7, 50)]):
        assert clip.workspace.save(clip.ids[0], boxes).status_code == 422


def test_finish_marks_every_frame(clip):
    clip.put(0, [clip.box(7, 0)])
    clip.put(4, [clip.box(7, 40)])
    body = clip.client.post(f"{clip.url}/finish").json()
    assert body["status_counts"] == {"done": 5, "no_objects": 5}
    assert body["objects"] == 1


def test_tracker_follows_the_object(workspace, make_video):
    workspace.add_class("ulat")
    video = VideoSpace(workspace, make_video())
    x, y, w, h = true_box(0)
    video.put(0, [video.box(7, x, y, w, h)])
    job = video.wait(video.client.post(
        f"{video.url}/tracks/7/follow", json={"image_id": video.ids[0], "frames": 25}))
    assert job["message"] == "Diikuti 25 frame"
    frames = video.timeline["frames"]
    overlaps = []
    for index in range(1, 26):
        box = video.boxes(index)[7]
        overlaps.append(iou(tuple(box[k] for k in "xywh"), true_box(frames[index]["timestamp_ms"])))
    assert min(overlaps) > 0.6 and np.mean(overlaps) > 0.8, overlaps
    assert len(video.timeline["tracks"][0]["keyframes"]) < 13
    assert {frame["status"] for frame in frames[1:26]} == {"needs_review"}


def test_tracker_stops_when_the_object_disappears(workspace, make_video):
    workspace.add_class("ulat")
    video = VideoSpace(workspace, make_video(hidden_from=2500))
    video.put(0, [video.box(7, *true_box(0))])
    job = video.wait(video.client.post(
        f"{video.url}/tracks/7/follow", json={"image_id": video.ids[0], "frames": 25}))
    assert "berhenti" in job["message"]
    assert 9 <= max(video.filled(7)) <= 13


def test_tracker_respects_the_next_keyframe(workspace, make_video):
    workspace.add_class("ulat")
    video = VideoSpace(workspace, make_video())
    video.put(0, [video.box(7, *true_box(0))])
    video.put(5, [video.box(7, 200, 100)])
    video.wait(video.client.post(
        f"{video.url}/tracks/7/follow", json={"image_id": video.ids[0], "frames": 25}))
    assert video.boxes(5)[7]["x"] == 200
    assert max(video.filled(7)) == 5
    assert iou(tuple(video.boxes(3)[7][k] for k in "xywh"), true_box(600)) > 0.6


def test_keyframe_selection_keeps_the_path():
    times = list(range(40))
    boxes = [(t * 3.0, 50 + 30 * np.sin(t / 6), 30.0, 30.0) for t in times]
    chosen = pick_keyframes(times, boxes)
    assert len(chosen) < 20
    for first, last in zip(chosen, chosen[1:], strict=False):
        for t in range(first, last + 1):
            assert iou(lerp(boxes[first], boxes[last], (t - first) / (last - first)), boxes[t]) >= 0.9


def test_tracker_gives_up_on_flat_area():
    flat = np.full((100, 100, 3), 120, np.uint8)
    noise = np.random.default_rng(1).integers(0, 255, (100, 100, 3), dtype=np.uint8)
    assert Tracker(flat, (30, 30, 20, 20)).update(noise) is None


def split_of_files(workspace):
    report = workspace.export().json()
    assert report["ok"], report
    content = workspace.client.get(report["location"]).content
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = [n.split("/") for n in archive.namelist() if n.startswith("images/")]
    return report, {name: split for _, split, name in names}


def test_no_video_is_divided_between_splits(workspace, make_video, make_image):
    workspace.add_class("ulat")
    for number, seconds in enumerate([4, 1, 1, 2, 1, 1]):
        video = VideoSpace(workspace, make_video(f"v{number}.avi", seconds=seconds, seed=number + 1))
        video.client.post(f"{video.url}/finish")
        # Video 4 dan 5 direkam di petak yang sama.
        if number >= 4:
            video.client.patch(video.url, json={"split_group": "petak A"})
    workspace.upload(*[(f"foto{i}.jpg", make_image(i)) for i in range(6)])
    photos = workspace.images(video_id=0)
    for photo in photos:
        workspace.save(photo["id"], [], status="no_objects")
    grouped = workspace.client.post(
        f"{workspace.url}/images/group", json={"ids": [p["id"] for p in photos[:3]], "group": "petak A"})
    assert grouped.json() == 3
    for _ in range(2):
        report, split = split_of_files(workspace)
        assert all(report["splits"][name]["images"] for name in ("train", "val", "test"))
        owners = {}
        for name, where in split.items():
            owner = "A" if name[:2] in ("v4", "v5") or name in (
                "foto0.jpg", "foto1.jpg", "foto2.jpg") else name.split("_")[0]
            owners.setdefault(owner, set()).add(where)
        assert all(len(where) == 1 for where in owners.values()), owners


def test_single_video_cannot_be_exported(clip):
    clip.client.post(f"{clip.url}/finish")
    response = clip.workspace.export()
    assert response.status_code == 422
    assert "satu video" in response.json()["detail"]


def test_deleting_video_removes_everything(clip, engine, settings):
    clip.put(0, [clip.box(7, 0)])
    assert clip.client.delete(clip.url).status_code == 204
    with Session(engine) as session:
        for table in (Video, Image, Annotation):
            assert session.exec(select(table)).all() == []
    assert not list(settings.data_dir.rglob("*.jpg"))


def test_tracker_follows_a_hole_whose_background_moves():
    """Isi lubang adalah latar yang bergerak berbeda dari daunnya."""
    rng = np.random.default_rng(4)
    leaf = texture(rng, 700, 500, 12)
    # Tanah di balik daun lebih gelap dan kabur. Latar setajam daunnya tidak bisa dibedakan
    # dari hama yang bergerak sendiri.
    ground = (cv2.GaussianBlur(texture(rng, 700, 500, 20), (0, 0), 6) * 0.4).astype(np.uint8)
    hole = np.zeros((500, 700), np.uint8)
    cv2.ellipse(hole, (300, 200), (30, 20), 0, 0, 360, 255, -1)
    tracker = None
    for k in range(40):
        view = (slice(60, 360), slice(40 + 4 * k, 440 + 4 * k))
        behind = (slice(20 + 3 * k, 320 + 3 * k), slice(150, 550))
        frame = np.where(hole[view][..., None] > 0, ground[behind], leaf[view])
        truth = (300 - 30 - 40 - 4 * k, 200 - 20 - 60, 60, 40)
        if truth[0] < 0:
            break
        if tracker is None:
            tracker = Tracker(frame, truth)
            continue
        box = tracker.update(frame)
        assert box is not None and iou(box, truth) > 0.7, k
    assert k > 30


@pytest.mark.parametrize("transfer", [TRANSFER_HLG, TRANSFER_PQ])
def test_hdr_highlights_keep_their_detail(transfer):
    ramp = np.linspace(0, 65535 if transfer == TRANSFER_HLG else 49000, 256).astype(np.uint16)
    gray = to_sdr(np.repeat(ramp[None, :, None], 3, axis=2), transfer)[0]
    assert (np.ptp(gray.astype(int), axis=1) <= 2).all()  # abu-abu tetap abu-abu
    levels = gray[:, 0].astype(int)
    assert (np.diff(levels) >= 0).all() and levels[0] == 0 and levels[-1] >= 250
    assert levels[-1] - levels[-32] >= 8  # bagian terang tidak rata


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="butuh ffmpeg untuk membuat video uji")
def test_iphone_hdr_video_has_natural_colours(workspace, tmp_path):
    path = tmp_path / "hdr.mov"
    # Daun kering: krem terang dalam sinyal HLG BT.2020, seperti rekaman iPhone.
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0xD9BFA0:s=320x240:r=30:d=1",
         "-vf", "scale=out_color_matrix=bt2020nc:out_range=tv,format=yuv420p10le", "-c:v", "libx265",
         "-x265-params", "log-level=none:colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc",
         "-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc",
         "-tag:v", "hvc1", path], check=True)
    video = VideoSpace(workspace, path, fps=2)
    content = video.client.get(f"/api/images/{video.ids[0]}/file").content
    blue, green, red = cv2.imdecode(np.frombuffer(content, np.uint8), 1)[120, 160].astype(int)
    assert 215 <= red <= 240 and 180 <= green <= 200 and 135 <= blue <= 165


def test_ignored_area_applies_to_the_whole_video(clip):
    clip.client.put(f"/api/images/{clip.ids[3]}/ignore-areas", json={"areas": [[0, 200, 320, 40]]})
    for image in (clip.ids[0], clip.ids[9]):
        assert clip.client.get(f"/api/images/{image}").json()["ignore_areas"] == [[0, 200, 320, 40]]
    for job in clip.client.get(f"{clip.workspace.url}/jobs").json():
        clip.wait_id(job["id"])
    assert clip.workspace.get()["unmeasured"] == 0


def test_uncertainty_only_spreads_between_two_uncertain_keyframes(clip):
    clip.put(0, [clip.box(7, 0)])
    clip.put(4, [{**clip.box(7, 40), "uncertain": True}])
    clip.put(8, [{**clip.box(7, 80), "uncertain": True}])
    assert [clip.boxes(i)[7]["uncertain"] for i in range(9)] == [False] * 4 + [True] * 5
    clip.put(4, [clip.box(7, 40)])
    assert [clip.boxes(i)[7]["uncertain"] for i in range(9)] == [False] * 8 + [True]
