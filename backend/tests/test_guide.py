import csv
import io
import zipfile

import cv2
import numpy as np
import pytest
import yaml
from conftest import Workspace, wait_for
from sqlmodel import Session, select

from app.guide import intent_from_name, plot_from_name
from app.models import Annotation, Project, Video


@pytest.fixture
def corn(client):
    work = Workspace(client)
    assert client.post(f"{work.url}/guide").status_code == 200
    return work


def box(class_id, size=20, **extra):
    return {"class_id": class_id, "x": 5, "y": 5, "w": size, "h": size, **extra}


def plan(work):
    return work.client.get(f"{work.url}/plan").json()


def check(work, title):
    return next(item for item in plan(work)["checks"] if item["title"].startswith(title))


def set_splits(work, **splits):
    return work.client.patch(f"{work.url}/plan", json={"splits": splits})


def fill(work, make_image, plots, count=2):
    """Beberapa foto selesai untuk setiap petak."""
    label = work.get()["classes"][0]["id"]
    for index, name in enumerate(plots):
        work.upload(*[(f"{name}_{i}.jpg", make_image(index * 10 + i)) for i in range(count)])
    for image in work.images():
        if image["status"] == "unannotated":
            assert work.save(image["id"], [box(label)]).status_code == 200


def unpack(client, report):
    return zipfile.ZipFile(io.BytesIO(client.get(report["location"]).content))


@pytest.mark.parametrize(("name", "plot"), [
    ("L1_P03_20270110_senja_kabur_150cm.mp4", "L1_P03"),
    ("copy_l2_p1_siang.MOV", "L2_P01"),
    ("salinan L02_P001.mov", "L2_P01"),
    ("L1_P03.jpg", "L1_P03"),
    ("OCPC1527.MOV", None),
    ("XL1_P2.mov", None),
])
def test_plot_is_read_from_the_file_name(name, plot):
    assert plot_from_name(name) == plot


def test_recording_plan_is_read_from_the_file_name():
    assert intent_from_name("L1_P03_20270110_senja_kabur_150cm.mp4") == ("gelap", "kabur", 150)
    assert intent_from_name("L1_P03_20270110_siang_tajam_300cm.mp4") == ("terang", "tajam", 300)
    assert intent_from_name("video senja kabur.mp4") == (None, None, None)


def test_guide_adds_classes_once_and_keeps_existing_ones(workspace):
    workspace.add_class("lubang")
    workspace.add_class("kerusakan")
    for _ in range(2):
        body = workspace.client.post(f"{workspace.url}/guide").json()
    assert [item["name"] for item in body["classes"]] == ["lubang", "kerusakan", "tepi_rusak", "jendela"]
    assert [item["position"] for item in body["classes"]] == [0, 1, 2, 3]
    assert body["classes"][0]["description"].startswith("Jaringan daun hilang")
    assert body["min_side"] == 12


def test_guide_can_be_chosen_when_creating_a_project(client):
    body = client.post("/api/projects", json={"name": "Jagung", "guide": "jagung"}).json()
    assert [item["name"] for item in body["classes"]] == ["lubang", "tepi_rusak", "jendela"]
    plain = client.post("/api/projects", json={"name": "Lain"}).json()
    assert plain["classes"] == [] and plain["min_side"] == 0 and plain["guide"] is None


def test_guide_fills_plots_of_files_already_imported(workspace, make_image):
    workspace.upload(("L1_P01_a.jpg", make_image(1)), ("bebas.jpg", make_image(2)))
    assert [item["split_group"] for item in workspace.images()] == [None, None]
    workspace.client.post(f"{workspace.url}/guide")
    assert [item["split_group"] for item in workspace.images()] == ["L1_P01", None]
    workspace.upload(("L1_P02_a.jpg", make_image(3)))
    assert workspace.images()[-1]["split_group"] == "L1_P02"


def test_class_description_can_be_edited(corn):
    label = corn.get()["classes"][0]
    body = corn.client.patch(f"/api/classes/{label['id']}", json={"description": " Batas baru "}).json()
    assert body["classes"][0]["description"] == "Batas baru"
    assert body["classes"][0]["name"] == "lubang"


def test_small_boxes_can_be_marked_uncertain_together(corn, make_image):
    corn.upload(("a.jpg", make_image(1)), ("b.jpg", make_image(2)))
    label = corn.get()["classes"][0]["id"]
    first, second = corn.images()
    corn.save(first["id"], [box(label, 11), {**box(label), "h": 11.9, "x": 30}, box(label, 12)])
    corn.save(second["id"], [box(label, 30)])
    assert not check(corn, "Kotak di bawah 12")["ok"]
    assert corn.client.post(f"{corn.url}/small-uncertain").json() == 2
    after = corn.client.get(f"/api/images/{first['id']}").json()
    assert [item["uncertain"] for item in after["boxes"]] == [True, True, False]
    assert after["version"] == 2 and after["status"] == "done"
    assert corn.client.get(f"/api/images/{second['id']}").json()["version"] == 1
    assert check(corn, "Kotak di bawah 12")["ok"]


def test_plan_counts_and_locking(corn, make_image):
    fill(corn, make_image, ["L1_P01", "L1_P02", "L2_P10", "L2_P09"])
    data = plan(corn)
    assert [item["name"] for item in data["plots"]] == ["L1_P01", "L1_P02", "L2_P09", "L2_P10"]
    assert data["plots"][0]["ready"] == data["plots"][0]["images"] == data["plots"][0]["objects"] == 2
    lock = f"{corn.url}/plan/lock"
    assert corn.client.put(lock, json={"locked": True}).status_code == 422
    set_splits(corn, L1_P01="train", L1_P02="val", L2_P09="test")
    assert corn.client.put(lock, json={"locked": True}).status_code == 422
    set_splits(corn, L2_P10="train")
    assert corn.client.put(lock, json={"locked": True}).json()["locked"]
    assert plan(corn)["class_counts"]["train"]["lubang"] == 4

    assert set_splits(corn, L2_P09="train").status_code == 409
    assert set_splits(corn, L2_P09=None).status_code == 409
    assert set_splits(corn, L2_P09="test", L3_P01="train").status_code == 200
    ids = [item["id"] for item in corn.images() if item["split_group"] == "L2_P09"]
    move = corn.client.post(f"{corn.url}/images/group", json={"ids": ids, "group": "L1_P01"})
    assert move.status_code == 409
    corn.client.put(lock, json={"locked": False})
    assert set_splits(corn, L2_P09="train").status_code == 200


def test_plan_reports_missing_conditions_in_test(corn, make_image):
    fill(corn, make_image, ["L1_P01"])
    set_splits(corn, L1_P01="test")
    result = check(corn, "Test memuat")
    # Gambar polos selalu terukur kabur.
    assert not result["ok"] and "terang-tajam" in result["detail"]


def test_export_follows_the_plan(corn, make_image, client):
    fill(corn, make_image, ["L1_P01", "L1_P02", "L1_P03"])
    corn.upload(("tanpa petak.jpg", make_image(99)))
    set_splits(corn, L1_P01="test", L1_P02="train")
    refused = corn.export(split_mode="plan")
    assert refused.status_code == 422 and "L1_P03" in refused.json()["detail"]
    set_splits(corn, L1_P03="val")
    report = corn.export(split_mode="plan").json()
    assert report["ok"], report
    assert any("belum dikunci" in text for text in report["warnings"])
    with unpack(client, report) as archive:
        files = [name for name in archive.namelist() if name.startswith("images/")]
    assert {name.split("/")[1]: name.split("/")[2][:6] for name in files} == {
        "test": "L1_P01", "train": "L1_P02", "val": "L1_P03"}
    # Foto selesai tanpa petak menghentikan ekspor, bukan dimasukkan diam-diam.
    loose = corn.images()[-1]
    corn.save(loose["id"], [box(corn.get()["classes"][0]["id"])])
    assert "tanpa petak.jpg" in corn.export(split_mode="plan").json()["detail"]


def test_plan_export_needs_train_and_val(corn, make_image):
    fill(corn, make_image, ["L1_P01", "L1_P02"])
    set_splits(corn, L1_P01="train", L1_P02="test")
    assert "val" in corn.export(split_mode="plan").json()["detail"]


def add_video(work, tmp_path, name, frames=4):
    path = tmp_path / name
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for number in range(frames):
        writer.write(np.full((48, 64, 3), 40 * number + len(name), np.uint8))
    writer.release()
    video = work.client.post(f"{work.url}/videos", files={"file": (name, path.read_bytes())}).json()
    job = work.client.post(f"/api/videos/{video['id']}/extract", json={"fps": 100}).json()
    assert wait_for(work.client, job["id"])["state"] == "done"
    return video


def finish(work, video):
    work.client.post(f"/api/videos/{video['id']}/finish")


def test_robustness_video_is_exported_apart(corn, make_image, client, tmp_path):
    fill(corn, make_image, ["L1_P01", "L1_P02", "L1_P03"])
    set_splits(corn, L1_P01="train", L1_P02="val", L1_P03="test")
    video = add_video(corn, tmp_path, "L1_P03_20270110_siang_tajam_300cm.avi")
    assert video["split_group"] == "L1_P03"
    client.patch(f"/api/videos/{video['id']}", json={"robustness": True})
    finish(corn, video)
    row = next(item for item in plan(corn)["plots"] if item["name"] == "L1_P03")
    assert (row["videos"], row["robustness"], row["images"]) == (0, 1, 2)
    report = corn.export(split_mode="plan").json()
    assert report["ok"], report
    assert report["splits"]["ketahanan"]["images"] == 4
    assert report["splits"]["test"]["images"] == 2
    with unpack(client, report) as archive:
        names = archive.namelist()
        assert sum(name.startswith("images/ketahanan/") for name in names) == 4
        assert sum(name.startswith("labels/ketahanan/") for name in names) == 4
        assert "ketahanan" not in archive.read("data.yaml").decode()
        assert yaml.safe_load(archive.read("data-ketahanan.yaml"))["test"] == "images/ketahanan"
        table = list(csv.DictReader(io.StringIO(archive.read("kualitas_gambar.csv").decode("utf-8-sig"))))
    assert sum(item["split"] == "ketahanan" for item in table) == 4
    # Pembagian acak tidak boleh mencampurnya ke train.
    other = corn.export().json()
    assert "ketahanan" not in other["splits"]
    assert sum(split["images"] for split in other["splits"].values()) == 6
    assert any("uji ketahanan" in text for text in other["warnings"])

    set_splits(corn, L1_P03="train", L1_P01="test")
    assert not check(corn, "Uji ketahanan")["ok"]
    assert "uji ketahanan" in corn.export(split_mode="plan").json()["detail"]


def test_locked_plan_keeps_videos_in_their_plot(corn, make_image, client, tmp_path):
    fill(corn, make_image, ["L1_P01", "L1_P02"])
    video = add_video(corn, tmp_path, "L1_P03_siang.avi")
    set_splits(corn, L1_P01="train", L1_P02="val", L1_P03="test")
    assert client.put(f"{corn.url}/plan/lock", json={"locked": True}).status_code == 200
    assert client.patch(f"/api/videos/{video['id']}", json={"split_group": "L1_P01"}).status_code == 409
    assert client.patch(f"/api/videos/{video['id']}", json={"split_group": "L1_P03"}).status_code == 200


def test_different_heights_are_reported(corn, tmp_path, client):
    add_video(corn, tmp_path, "L1_P01_siang_150cm.avi", frames=3)
    other = add_video(corn, tmp_path, "L1_P02_siang_300cm.avi", frames=5)
    assert "150 cm, 300 cm" in check(corn, "Ketinggian")["detail"]
    client.patch(f"/api/videos/{other['id']}", json={"robustness": True})
    assert check(corn, "Ketinggian")["ok"]


def test_interpolated_boxes_follow_the_size_rule(corn, tmp_path, client, engine):
    label = corn.get()["classes"][0]["id"]
    video = add_video(corn, tmp_path, "L1_P01_siang.avi", frames=5)
    frames = corn.images(video_id=video["id"])

    def track(number, first, last, **extra):
        for frame, size in ((frames[0], first), (frames[-1], last)):
            boxes = client.get(f"/api/images/{frame['id']}").json()["boxes"]
            new = {**box(label, size), "track": number, "keyframe": True, **extra}
            assert corn.save(frame["id"], [*boxes, new], "in_progress").status_code == 200
        with Session(engine) as session:
            rows = session.exec(
                select(Annotation).where(Annotation.track == number).order_by(Annotation.image_id)).all()
            return [row.uncertain for row in rows]

    # Mengecil sampai di bawah 12 piksel: hanya bagian kecilnya yang ragu.
    shrinking = track(1, 20, 9, uncertain=False)
    assert shrinking[0] is False
    assert shrinking == [False] * 5  # kotak kecil di ujung dibiarkan pasti oleh pengguna
    with Session(engine) as session:
        last = session.exec(select(Annotation).where(
            Annotation.track == 1, Annotation.image_id == frames[-1]["id"])).one()
        geometry = last.geometry
    detail = client.get(f"/api/images/{frames[-1]['id']}").json()
    corn.save(frames[-1]["id"], [
        {**item, "uncertain": True} if item["track"] == 1 else item for item in detail["boxes"]], "in_progress")
    with Session(engine) as session:
        rows = session.exec(
            select(Annotation).where(Annotation.track == 1).order_by(Annotation.image_id)).all()
        assert rows[-1].geometry == geometry
        assert [row.uncertain for row in rows] == [min(r.geometry["w"], r.geometry["h"]) < 12 for r in rows]
        assert any(row.uncertain for row in rows[1:-1]) and not all(row.uncertain for row in rows)


def test_agreement_is_judged_against_the_targets(corn, make_image, client):
    fill(corn, make_image, ["L1_P01", "L1_P02"])
    assert "Belum ada" in check(corn, "Uji label")["detail"]
    client.post(f"{corn.url}/rounds", json={"annotator": "B", "percent": 100})
    items = client.get(f"{corn.url}/rounds").json()[0]["items"]
    assert "Belum ada" in check(corn, "Uji label")["detail"]
    label = corn.get()["classes"][0]["id"]
    for item in items:
        client.put(f"/api/relabels/{item['id']}/annotations",
                   json={"version": 0, "status": "done", "boxes": [box(label)]})
    result = check(corn, "Uji label")
    assert result["ok"] and "F1 1,00" in result["detail"]


def test_old_projects_stay_unchanged(workspace, engine):
    with Session(engine) as session:
        project = session.get(Project, workspace.id)
        assert (project.guide, project.min_side, project.splits, project.splits_locked) == (None, 0, None, False)
        assert session.exec(select(Video)).all() == []
    assert workspace.client.get(f"{workspace.url}/plan").json()["plots"] == []


def test_plot_spelling_does_not_split_a_plot(corn, make_image, tmp_path, client):
    video = add_video(corn, tmp_path, "l1_p3 siang.avi")
    assert video["split_group"] == "L1_P03"
    moved = client.patch(f"/api/videos/{video['id']}", json={"split_group": "l01_p4"}).json()
    assert moved["split_group"] == "L1_P04"
    corn.upload(("a.jpg", make_image(1)))
    photo = next(item for item in corn.images() if item["video_id"] is None)
    client.post(f"{corn.url}/images/group", json={"ids": [photo["id"]], "group": "L1_P4"})
    assert [item["name"] for item in plan(corn)["plots"]] == ["L1_P04"]
