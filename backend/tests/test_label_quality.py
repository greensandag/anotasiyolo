import csv
import io

import cv2
import numpy as np
import pytest
from conftest import wait_for
from PIL import Image as Pillow

from app.agreement import compare, f1, interval, kappa, summarize
from app.quality import mask_of, measure
from app.tiling import scan_cells, scan_complete


def png(array):
    output = io.BytesIO()
    Pillow.fromarray(array).save(output, "PNG")
    return output.getvalue()


def picture(number, size=(300, 400)):
    rng = np.random.default_rng(number)
    small = rng.integers(130, 250, (size[0] // 10, size[1] // 10, 3), dtype=np.uint8)
    return cv2.resize(small, size[::-1], interpolation=cv2.INTER_NEAREST)


def box(label, x, y, w, h, **extra):
    return {"class_id": label, "x": x, "y": y, "w": w, "h": h, **extra}


def wait_measured(workspace):
    for job in workspace.client.get(f"{workspace.url}/jobs").json():
        wait_for(workspace.client, job["id"])
    assert workspace.get()["unmeasured"] == 0


def exported(workspace, tmp_path, name="o", **options):
    target = tmp_path / name
    report = workspace.export(target="folder", folder=str(target), **options).json()
    assert report["ok"], report
    result = {}
    for path in target.glob("images/*/*"):
        label = target / "labels" / path.parent.name / f"{path.stem}.txt"
        result[path.name] = (np.asarray(Pillow.open(path)).astype(int), label.read_text().splitlines())
    return report, result


# --- Area abaikan ---


def test_ignored_area_is_covered_and_not_measured(workspace, tmp_path):
    label = workspace.add_class("lubang")
    files = []
    for number in range(4):
        image = picture(number)
        image[240:] = 5  # badan drone yang gelap di tepi bawah
        files.append((f"{number}.png", png(image)))
    workspace.upload(*files)
    before = workspace.images()[0]
    for image in workspace.images():
        workspace.save(image["id"], [box(label, 50, 50, 30, 30), box(label, 100, 250, 20, 20)])
        response = workspace.client.put(
            f"/api/images/{image['id']}/ignore-areas", json={"areas": [[0, 240, 900, 900]]})
        assert response.json() == [[0, 240, 400, 60]]
    wait_measured(workspace)
    after = workspace.images()[0]
    assert after["brightness"] > before["brightness"] + 25
    clean = cv2.cvtColor(picture(0)[:240], cv2.COLOR_RGB2GRAY)
    assert after["brightness"] == pytest.approx(clean.mean(), abs=1)

    report, files = exported(workspace, tmp_path)
    assert any("4 objek di dalam area abaikan" in warning for warning in report["warnings"])
    for pixels, lines in files.values():
        assert len(lines) == 1
        assert (pixels[240:] == 114).all()
        assert (pixels[:240] != 114).any(axis=2).mean() > 0.99


def test_tiles_that_are_mostly_ignored_are_left_out(workspace, tmp_path):
    label = workspace.add_class("lubang")
    workspace.upload(*[(f"{n}.png", png(picture(n, (400, 400)))) for n in range(2)])
    for image in workspace.images():
        workspace.save(image["id"], [box(label, 50, 50, 30, 30)])
        workspace.client.put(f"/api/images/{image['id']}/ignore-areas", json={"areas": [[0, 200, 400, 200]]})
    wait_measured(workspace)
    report, files = exported(
        workspace, tmp_path, tile=200, overlap=0, empty_tiles=1000, train=50, val=50, test=0)
    assert len(files) == 4 and all("_y0" in name for name in files)
    assert any("4 tile yang hampir seluruhnya" in warning for warning in report["warnings"])


def test_blur_ignores_the_edge_of_the_area():
    smooth = cv2.GaussianBlur(cv2.cvtColor(picture(3), cv2.COLOR_RGB2GRAY), (0, 0), 5)
    with_body = smooth.copy()
    with_body[200:] = 0
    mask = mask_of([[0, 200, 400, 100]], 400, 300)
    assert measure(with_body, mask).blur == pytest.approx(measure(smooth[:190]).blur, abs=0.03)
    assert measure(with_body).blur < measure(with_body, mask).blur
    assert measure(smooth, np.ones_like(smooth, bool)) == (0, 1)


# --- Ragu ---


def test_uncertain_objects_are_covered_not_labelled(workspace, tmp_path):
    label = workspace.add_class("lubang")
    workspace.upload(*[(f"{n}.png", png(picture(n))) for n in range(2)])
    for image in workspace.images():
        workspace.save(image["id"], [
            box(label, 100, 100, 40, 40), box(label, 120, 100, 60, 40, uncertain=True)])
    report, files = exported(workspace, tmp_path, train=50, val=50, test=0)
    assert any("2 objek bertanda ragu" in warning for warning in report["warnings"])
    for name, (pixels, lines) in files.items():
        assert len(lines) == 1
        original = picture(int(name[0])).astype(int)
        # Objek yang pasti tetap utuh walau berhimpit dengan yang ragu.
        assert (pixels[100:140, 100:140] == original[100:140, 100:140]).all()
        assert (pixels[100:140, 140:180] == 114).all()
        pixels = pixels.copy()
        pixels[100:140, 140:180] = original[100:140, 140:180]
        assert (pixels == original).all()


def test_cut_off_pieces_are_covered(workspace, tmp_path):
    label = workspace.add_class("lubang")
    workspace.upload(*[(f"{n}.png", png(picture(n, (200, 400)))) for n in range(2)])
    for image in workspace.images():
        workspace.save(image["id"], [box(label, 165, 80, 40, 40)])
    _, files = exported(
        workspace, tmp_path, tile=200, overlap=0, empty_tiles=1000, train=50, val=50, test=0)
    pixels, lines = next(value for name, value in files.items() if "_x200_" in name)
    assert lines == [] and (pixels[80:120, :5] == 114).all() and (pixels[80:120, 6:] != 114).any()


def test_image_with_only_uncertain_objects_becomes_a_covered_negative(workspace, tmp_path):
    label = workspace.add_class("lubang")
    workspace.upload(*[(f"{n}.png", png(picture(n))) for n in range(2)])
    for image in workspace.images():
        saved = workspace.save(image["id"], [box(label, 10, 10, 40, 40, uncertain=True)]).json()
        assert saved["status"] == "done"
    _, files = exported(workspace, tmp_path, train=50, val=50, test=0)
    assert all(lines == [] and (pixels[10:50, 10:50] == 114).all() for pixels, lines in files.values())


# --- Mode sisir ---


def test_scan_progress(workspace):
    workspace.upload(("a.png", png(picture(1))))
    [image] = workspace.images()
    cells = scan_cells(400, 300, 200)
    assert len(cells) == 6
    covered = np.zeros((300, 400), int)
    for x, y, w, h in cells:
        covered[y : y + h, x : x + w] += 1
    assert (covered == 1).all()
    url = f"/api/images/{image['id']}/scan"
    assert workspace.client.put(url, json={"size": 200, "done": [0, 1, 2]}).status_code == 204
    assert workspace.images()[0]["scanned"] is False
    workspace.client.put(url, json={"size": 200, "done": [5, 4, 3, 2, 1, 0, 0]})
    assert workspace.images()[0]["scanned"] is True
    detail = workspace.client.get(f"/api/images/{image['id']}").json()
    assert detail["scan"] == {"size": 200, "done": [0, 1, 2, 3, 4, 5]}
    assert not scan_complete(None, 10, 10)


# --- Uji konsistensi ---


def test_comparison_of_two_labellings():
    first = [box(1, 0, 0, 10, 10), box(1, 50, 0, 10, 10), box(2, 100, 0, 10, 10), box(1, 200, 0, 9, 9)]
    second = [box(1, 1, 0, 10, 10), box(1, 100, 0, 10, 10), box(1, 300, 0, 9, 9, uncertain=True),
              box(1, 200, 0, 9, 9, uncertain=True)]
    result = compare(first, second)
    # Cocok 2, terlewat 1; dua objek ragu tidak dihitung, termasuk pasangannya di label pertama.
    assert (result["matched"], result["only_first"], result["only_second"]) == (2, 1, 0)
    assert result["classes"] == [(2, 1), (1, 1)] or result["classes"] == [(1, 1), (2, 1)]
    assert f1([result]) == pytest.approx(0.8)


def test_kappa_and_interval():
    pairs = [(1, 1)] * 20 + [(1, 2)] * 5 + [(2, 1)] * 10 + [(2, 2)] * 15
    assert kappa(pairs) == pytest.approx(0.4)  # contoh baku Cohen's kappa
    assert kappa([(1, 1)] * 5) is None
    same = {"matched": 3, "only_first": 0, "only_second": 0, "overlaps": [1], "classes": []}
    mixed = {"matched": 1, "only_first": 2, "only_second": 0, "overlaps": [1], "classes": []}
    low, high = interval([same, mixed] * 10)
    assert low < f1([same, mixed] * 10) < high
    assert interval([same] * 4) == (1, 1)
    assert summarize([])["f1"] is None


@pytest.fixture
def round_(workspace):
    label = workspace.add_class("lubang")
    workspace.upload(*[(f"{n}.png", png(picture(n))) for n in range(20)])
    for image in workspace.images():
        workspace.save(image["id"], [box(label, 50, 50, 40, 40)])
    response = workspace.client.post(
        f"{workspace.url}/rounds", json={"annotator": "Peneliti", "percent": 25})
    assert response.status_code == 201
    return workspace, label, response.json()


def test_first_labels_stay_hidden_until_finished(round_):
    workspace, label, data = round_
    assert len(data["items"]) == 5 and data["overall"]["f1"] is None
    assert all(not item["finished"] and item["first"] == [] for item in data["items"])
    relabel = f"/api/relabels/{data['items'][0]['id']}"
    detail = workspace.client.get(relabel).json()
    assert detail["boxes"] == [] and detail["id"] == -data["items"][0]["id"]
    assert workspace.client.get(f"{relabel}/file").status_code == 200

    def save(version, boxes, status):
        return workspace.client.put(
            f"{relabel}/annotations", json={"version": version, "status": status, "boxes": boxes})

    assert save(0, [box(label, 55, 50, 40, 40)], "in_progress").json()["version"] == 1
    assert save(0, [], "in_progress").status_code == 409
    [current] = workspace.client.get(f"{workspace.url}/rounds").json()
    assert current["items"][0]["first"] == []
    save(1, [box(label, 55, 50, 40, 40), box(label, 200, 200, 20, 20)], "done")
    [current] = workspace.client.get(f"{workspace.url}/rounds").json()
    item = current["items"][0]
    assert (item["matched"], item["only_first"], item["only_second"]) == (1, 0, 1)
    assert len(item["first"]) == 1 and len(item["second"]) == 2
    assert current["overall"]["f1"] == pytest.approx(2 / 3)
    assert current["overall"]["mean_iou"] == pytest.approx(35 / 45)
    # Anotasi aslinya tidak tersentuh.
    original = workspace.client.get(f"/api/images/{item['image_id']}").json()
    assert [b["x"] for b in original["boxes"]] == [50] and original["version"] == 1


def test_later_corrections_do_not_change_the_result(round_):
    workspace, label, data = round_
    item = data["items"][0]
    workspace.save(item["image_id"], [])
    workspace.client.put(f"/api/relabels/{item['id']}/annotations", json={
        "version": 0, "status": "done", "boxes": [box(label, 50, 50, 40, 40)]})
    [current] = workspace.client.get(f"{workspace.url}/rounds").json()
    assert current["overall"]["f1"] == 1


def test_round_survives_class_changes_and_exports_csv(round_):
    workspace, label, data = round_
    other = workspace.add_class("sobekan")
    item = data["items"][0]
    workspace.client.put(f"/api/relabels/{item['id']}/annotations", json={
        "version": 0, "status": "done", "boxes": [box(other, 50, 50, 40, 40)]})
    [current] = workspace.client.get(f"{workspace.url}/rounds").json()
    assert (current["overall"]["class_agreement"], current["overall"]["kappa"]) == (0, 0)
    workspace.client.post(f"/api/classes/{other}/merge", json={"into": label})
    [current] = workspace.client.get(f"{workspace.url}/rounds").json()
    assert current["overall"]["class_agreement"] == 1
    text = workspace.client.get(f"{workspace.url}/rounds/1.csv").content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[1][2:] == ["1", "0", "0"]
    assert next(row for row in rows if row and row[0] == "semua")[5] == "1.0"
    assert workspace.client.delete(f"{workspace.url}/rounds/1").status_code == 204
    assert workspace.client.get(f"{workspace.url}/rounds").json() == []


def test_sample_covers_every_condition(workspace):
    label = workspace.add_class("x")
    pictures = [picture(n) for n in range(20)]
    pictures[3] = (pictures[3] * 0.2).astype(np.uint8)
    workspace.upload(*[(f"{n}.png", png(image)) for n, image in enumerate(pictures)])
    for image in workspace.images():
        workspace.save(image["id"], [box(label, 5, 5, 9, 9)])
    data = workspace.client.post(f"{workspace.url}/rounds", json={"annotator": "A"}).json()
    assert "3.png" in {item["file_name"] for item in data["items"]}
    empty = workspace.client.post("/api/projects", json={"name": "Kosong"}).json()["id"]
    assert workspace.client.post(f"/api/projects/{empty}/rounds", json={"annotator": "A"}).status_code == 422
