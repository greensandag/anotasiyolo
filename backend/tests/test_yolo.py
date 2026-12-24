import io
import random
import zipfile

import pytest
import yaml
from PIL import Image as Pillow

from app import exporter, yolo
from app.exporter import split_counts


def write_dataset(root, make_image, count=12, seed=1, names=("bangunan", "jalan", "ya")):
    """Dataset acak, termasuk box yang menempel di tepi dan ukuran gambar ganjil."""
    rng = random.Random(seed)
    expected = {}
    for number in range(count):
        split = ("train", "val", "test")[number % 3]
        stem = f"citra {number}"
        size = (rng.randint(33, 997), rng.randint(33, 997))
        lines = []
        for _ in range(rng.randint(0, 8)):
            w, h = rng.uniform(0.002, 1), rng.uniform(0.002, 1)
            x = rng.choice([w / 2, 1 - w / 2, rng.uniform(w / 2, 1 - w / 2)])
            y = rng.choice([h / 2, 1 - h / 2, rng.uniform(h / 2, 1 - h / 2)])
            lines.append(f"{rng.randrange(len(names))} {x:.6f} {y:.6f} {w:.6f} {h:.6f}")
        for kind in ("images", "labels"):
            (root / kind / split).mkdir(parents=True, exist_ok=True)
        (root / "images" / split / f"{stem}.jpg").write_bytes(make_image(number, size))
        (root / "labels" / split / f"{stem}.txt").write_text("\n".join(lines))
        expected[split, stem] = [[float(v) for v in line.split()] for line in lines]
    data = {"train": "images/train", "val": "images/val", "names": dict(enumerate(names))}
    (root / "data.yaml").write_text(yaml.safe_dump(data))
    return expected


def read_labels(root):
    return {
        (path.parent.name, path.stem): [
            [float(v) for v in line.split()] for line in path.read_text().splitlines()
        ]
        for path in root.glob("labels/*/*.txt")
    }


def import_folder(workspace, folder):
    return workspace.client.post(f"{workspace.url}/import/folder", json={"folder": str(folder)})


def zip_folder(root):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for path in root.rglob("*"):
            archive.write(path, path.relative_to(root.parent))
    return output.getvalue()


def test_round_trip_keeps_coordinates(workspace, tmp_path, make_image):
    source = tmp_path / "asal"
    expected = write_dataset(source, make_image, count=60)
    report = import_folder(workspace, source).json()
    assert (report["added"], report["problem_count"], report["clipped"]) == (60, 0, 0)

    target = tmp_path / "hasil"
    exported = workspace.export(split_mode="source", target="folder", folder=str(target)).json()
    assert exported["ok"], exported
    actual = read_labels(target)
    assert actual.keys() == expected.keys()
    for key, rows in expected.items():
        assert len(actual[key]) == len(rows)
        for before, after in zip(rows, actual[key], strict=True):
            assert before[0] == after[0]
            assert max(abs(a - b) for a, b in zip(before, after, strict=True)) <= 1e-5
    data = yaml.safe_load((target / "data.yaml").read_text(encoding="utf-8"))
    assert data == {
        "train": "images/train", "val": "images/val", "test": "images/test",
        "names": {0: "bangunan", 1: "jalan", 2: "ya"},
    }


def test_import_from_zip_with_roboflow_layout(workspace, tmp_path, make_image):
    root = tmp_path / "ds"
    for split in ("train", "valid"):
        (root / split / "images").mkdir(parents=True)
        (root / split / "labels").mkdir()
        (root / split / "images" / "a.jpg").write_bytes(make_image(ord(split[0])))
        (root / split / "labels" / "a.txt").write_text("0 0.5 0.5 0.2 0.2")
    (root / "data.yaml").write_text("train: ../train/images\nval: ../valid/images\nnames: ['x']")
    response = workspace.client.post(
        f"{workspace.url}/import/zip", files={"file": ("ds.zip", zip_folder(root))})
    assert (response.json()["added"], response.json()["labeled"]) == (2, 2)
    exported = workspace.export(split_mode="source").json()
    assert exported["splits"]["train"]["images"] == exported["splits"]["val"]["images"] == 1


def test_errors_are_reported_per_line(workspace, tmp_path, make_image):
    root = tmp_path / "ds"
    (root / "images").mkdir(parents=True)
    (root / "labels").mkdir()
    for number, stem in enumerate(["a", "b", "c", "d"]):
        (root / "images" / f"{stem}.jpg").write_bytes(make_image(number))
    (root / "labels" / "a.txt").write_text(
        "0 0.5 0.5 0.2 0.2\n7 0.5 0.5 0.2 0.2\n\n0 1.5 0.5 0.2 0.2\n0 0.5 0.5 0\n"
        "0 0.1 0.1 0.2 0.1 0.2 0.2\nx 0.5 0.5 0.2 0.2\n0 0.5 0.5 0 0.2\n0 nan 0.5 0.2 0.2\n"
    )
    (root / "labels" / "b.txt").write_text("")
    (root / "labels" / "d.txt").write_text("0 0.05 0.5 0.3 0.2")
    (root / "labels" / "yatim.txt").write_text("0 0.5 0.5 0.2 0.2")
    (root / "data.yaml").write_text("names: [rumah]")
    report = import_folder(workspace, root).json()
    assert [problem["line"] for problem in report["problems"]] == [2, 4, 5, 6, 7, 8, 9]
    assert "poligon" in report["problems"][3]["message"]
    assert (report["missing_labels"], report["orphan_labels"], report["clipped"]) == (1, 1, 1)
    status = {image["file_name"]: image["status"] for image in workspace.images()}
    assert status == {
        "a.jpg": "needs_review", "b.jpg": "no_objects", "c.jpg": "unannotated", "d.jpg": "done"
    }


def test_import_never_overwrites_work(workspace, tmp_path, make_image):
    label = workspace.add_class("jalan")
    write_dataset(tmp_path / "ds", make_image, count=3)
    workspace.upload(("milik saya.jpg", next((tmp_path / "ds/images/train").iterdir()).read_bytes()))
    [mine] = workspace.images()
    workspace.save(mine["id"], [{"class_id": label, "x": 1, "y": 1, "w": 3, "h": 3}])
    report = import_folder(workspace, tmp_path / "ds").json()
    assert report["classes_added"] == ["bangunan", "ya"]
    boxes = workspace.client.get(f"/api/images/{mine['id']}").json()["boxes"]
    assert [(box["class_id"], box["w"]) for box in boxes] == [(label, 3)]


@pytest.mark.parametrize(
    "content", ["names: [a, a]", "names: {1: a}", "train: x", "- a", "names: [a]\nkpt_shape: [1, 3]", "a: ["]
)
def test_unusable_yaml_is_explained(workspace, tmp_path, content):
    (tmp_path / "data.yaml").write_text(content)
    response = import_folder(workspace, tmp_path)
    assert response.status_code == 422 and isinstance(response.json()["detail"], str)


@pytest.fixture
def filled(workspace, make_image):
    """20 selesai, 2 tanpa objek, lalu masing-masing 1 yang tidak boleh ikut."""
    label = workspace.add_class("jalan")
    workspace.upload(*[(f"{i}.jpg", make_image(i)) for i in range(25)])
    images = [image["id"] for image in workspace.images()]
    boxes = [{"class_id": label, "x": 1, "y": 1, "w": 9, "h": 9}]
    for image in images[:20]:
        workspace.save(image, boxes)
    for image in images[20:22]:
        workspace.save(image, [], status="no_objects")
    workspace.save(images[22], boxes, status="in_progress")
    workspace.save(images[23], boxes, status="needs_review")
    return workspace


def test_only_finished_images_are_exported(filled, tmp_path):
    target = tmp_path / "hasil"
    report = filled.export(target="folder", folder=str(target)).json()
    assert report["ok"]
    assert {name: split["images"] for name, split in report["splits"].items()} == {
        "train": 16, "val": 4, "test": 2}
    assert report["skipped"] == {"in_progress": 1, "needs_review": 1, "unannotated": 1}
    labels = read_labels(target)
    assert {stem for _, stem in labels} == {str(i) for i in range(22)}
    assert sum(not rows for rows in labels.values()) == 2
    assert sorted(path.name for path in tmp_path.iterdir()) == ["data 100%", "hasil"]


def test_split_depends_only_on_seed(filled, tmp_path):
    results = []
    for index, seed in enumerate([42, 42, 43]):
        filled.export(target="folder", folder=str(tmp_path / str(index)), seed=seed)
        results.append(read_labels(tmp_path / str(index)))
    assert results[0] == results[1]
    assert results[0].keys() != results[2].keys()


def test_zip_download(filled):
    report = filled.export().json()
    response = filled.client.get(report["location"])
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.testzip() is None
        names = archive.namelist()
    assert "data.yaml" in names
    assert len([name for name in names if name.startswith(("images/", "labels/"))]) == 44


def test_export_never_touches_existing_files(filled, tmp_path):
    (tmp_path / "isi").mkdir()
    (tmp_path / "isi" / "penting.txt").write_text("x")
    for folder in (str(tmp_path / "isi"), "relatif", "", str(tmp_path / "tidak/ada")):
        assert filled.export(target="folder", folder=folder).status_code == 422
    assert [path.name for path in (tmp_path / "isi").iterdir()] == ["penting.txt"]


def test_failed_validation_leaves_nothing_behind(filled, tmp_path, monkeypatch):
    monkeypatch.setattr(exporter.yolo, "format_line", lambda *_: "0 0.5 0.5 1.7 0.5")
    report = filled.export(target="folder", folder=str(tmp_path / "hasil")).json()
    assert not report["ok"] and "di luar rentang" in report["errors"][0]
    assert [path.name for path in tmp_path.iterdir()] == ["data 100%"]


def test_same_stem_and_unsafe_names_do_not_collide(workspace, make_image, tmp_path):
    label = workspace.add_class("x")
    workspace.upload(("a.jpg", make_image(1)), ("A.png", make_image(2, image_format="PNG")),
                     ("sub/a.jpg", make_image(3)), ("con.jpg", make_image(4)))
    for image in workspace.images():
        workspace.save(image["id"], [{"class_id": label, "x": 1, "y": 1, "w": 3, "h": 3}])
    assert workspace.export(target="folder", folder=str(tmp_path / "o")).json()["ok"]
    assert {stem for _, stem in read_labels(tmp_path / "o")} == {"a", "A_2", "a_3", "con_"}


def test_label_matches_pixels_after_rotation(workspace, tmp_path):
    """Kotak merah pada foto berorientasi EXIF harus tepat di dalam labelnya."""
    label = workspace.add_class("merah")
    files = []
    for number in range(2):
        shown = Pillow.new("RGB", (100, 60), "white")
        shown.paste("red", (20, 10, 50, 40 + number))
        exif = Pillow.Exif()
        exif[0x0112] = 6
        content = io.BytesIO()
        shown.transpose(Pillow.Transpose.ROTATE_90).save(content, "PNG", exif=exif)
        files.append((f"{number}.png", content.getvalue()))
    workspace.upload(*files)
    for number, image in enumerate(workspace.images()):
        workspace.save(
            image["id"], [{"class_id": label, "x": 20, "y": 10, "w": 30, "h": 30 + number}])
    workspace.export(target="folder", folder=str(tmp_path / "o"))
    for (split, stem), [[_, x, y, w, h]] in read_labels(tmp_path / "o").items():
        image = Pillow.open(tmp_path / "o/images" / split / f"{stem}.png").convert("RGB")
        width, height = image.size
        edges = (round((x - w / 2) * width), round((y - h / 2) * height),
                 round((x + w / 2) * width), round((y + h / 2) * height))
        assert image.crop(edges).getcolors() == [(900 + 30 * int(stem), (255, 0, 0))]


@pytest.mark.parametrize("total", [2, 3, 5, 10, 101])
def test_split_counts(total):
    counts = split_counts(total, {"train": 70, "val": 20, "test": 10})
    assert sum(counts.values()) == total
    assert counts["train"] and counts["val"]
    assert total < 3 or counts["test"]


def test_validator_finds_damage(tmp_path):
    for split in ("train", "val"):
        for kind in ("images", "labels"):
            (tmp_path / kind / split).mkdir(parents=True)
        (tmp_path / "images" / split / "a.jpg").write_bytes(b"")
        (tmp_path / "labels" / split / "a.txt").write_text("0 0.5 0.5 0.1 0.1\n")
    yolo.write_yaml(tmp_path, ["x"], ["train", "val"])
    assert yolo.validate_export(tmp_path) == []
    (tmp_path / "labels/train/a.txt").write_text("0 0.5 0.5 0.1 0.1\n0 0.5 0.5 0.1 0.1\n1 0 0 1 1\n")
    (tmp_path / "labels/val/a.txt").unlink()
    (tmp_path / "labels/val/b.txt").write_text("")
    assert len(yolo.validate_export(tmp_path)) == 4
