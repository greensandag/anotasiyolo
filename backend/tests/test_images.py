import io
import zipfile

import pytest
from PIL import Image as Pillow


def make_zip(entries):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return output.getvalue()


def test_every_format_is_accepted(workspace, make_image):
    formats = {"a.jpg": "JPEG", "b.png": "PNG", "c.webp": "WEBP", "d.bmp": "BMP", "e.tif": "TIFF"}
    files = [(name, make_image(i, image_format=kind)) for i, (name, kind) in enumerate(formats.items())]
    report = workspace.upload(*files)
    assert (report["added"], report["problem_count"]) == (5, 0)
    for image in workspace.images():
        for kind in ("file", "thumbnail"):
            response = workspace.client.get(f"/api/images/{image['id']}/{kind}")
            assert response.status_code == 200
            assert response.headers["content-type"] in (
                "image/jpeg", "image/png", "image/webp", "image/bmp", "image/x-ms-bmp"
            )


def test_bad_files_are_reported_not_fatal(workspace, make_image):
    deep = io.BytesIO()
    Pillow.new("I;16", (8, 8)).save(deep, "TIFF")
    pages = io.BytesIO()
    Pillow.new("L", (8, 8)).save(
        pages, "TIFF", save_all=True, append_images=[Pillow.new("L", (8, 8), 9)])
    report = workspace.upload(
        ("baik.jpg", make_image(1)), ("rusak.jpg", b"bukan gambar"), ("16bit.tif", deep.getvalue()),
        ("halaman.tif", pages.getvalue()), ("catatan.txt", b"x"),
        ("terpotong.jpg", make_image(2, (400, 400))[:700]),
    )
    assert report["added"] == 1
    assert {problem["file"] for problem in report["problems"]} == {
        "rusak.jpg", "16bit.tif", "halaman.tif", "catatan.txt", "terpotong.jpg"
    }


def test_duplicates_are_skipped(workspace, make_image):
    workspace.upload(("a.jpg", make_image(1)))
    report = workspace.upload(("nama-lain.jpg", make_image(1)), ("b.jpg", make_image(2)))
    assert (report["added"], report["duplicates"]) == (1, 1)


def test_zip_of_images(workspace, make_image):
    content = make_zip({
        "folder/a.jpg": make_image(1), "../b.png": make_image(2, image_format="PNG"),
        "__MACOSX/._a.jpg": b"x", "baca.txt": "x",
    })
    report = workspace.upload(("gambar.zip", content))
    assert (report["added"], report["problem_count"]) == (2, 0)
    assert workspace.upload(("rusak.zip", b"bukan zip"))["problem_count"] == 1


@pytest.mark.parametrize("orientation", range(2, 9))
def test_exif_orientation_is_baked_in(workspace, orientation):
    # Kuadran kiri atas dibuat merah pada tampilan yang benar.
    shown = Pillow.new("RGB", (80, 40), "white")
    shown.paste("red", (0, 0, 40, 20))
    undo = {2: 0, 3: 3, 4: 1, 5: 5, 6: 2, 7: 6, 8: 4}[orientation]
    raw = shown.transpose(Pillow.Transpose(undo))
    exif = Pillow.Exif()
    exif[0x0112] = orientation
    content = io.BytesIO()
    raw.save(content, "JPEG", quality=95, exif=exif)

    assert workspace.upload(("foto.jpg", content.getvalue()))["rotated"] == 1
    [image] = workspace.images()
    assert (image["width"], image["height"]) == (80, 40)
    stored = Pillow.open(io.BytesIO(workspace.client.get(f"/api/images/{image['id']}/file").content))
    assert stored.getexif().get(0x0112, 1) == 1
    red, green, _ = stored.getpixel((10, 10))
    assert red > 200 and green < 60
    assert min(stored.getpixel((70, 30))) > 200


def test_filters_and_paging(workspace, make_image):
    label = workspace.add_class("bangunan")
    workspace.upload(*[(f"{i}.jpg", make_image(i)) for i in range(5)])
    images = workspace.images()
    workspace.save(images[0]["id"], [{"class_id": label, "x": 1, "y": 1, "w": 5, "h": 5}])
    workspace.save(images[1]["id"], [], status="no_objects")
    assert [item["id"] for item in workspace.images(status="done")] == [images[0]["id"]]
    assert [item["objects"] for item in workspace.images(class_id=label)] == [1]
    assert len(workspace.images(status="unannotated")) == 3
    assert [item["id"] for item in workspace.images(offset=3, limit=2)] == [
        images[3]["id"], images[4]["id"]
    ]
    ids = workspace.client.get(f"{workspace.url}/image-ids", params={"status": "unannotated"}).json()
    assert ids == [item["id"] for item in images[2:]]


def test_deleting_images_and_project_removes_files(workspace, settings, make_image):
    workspace.upload(("a.jpg", make_image(1)), ("b.tif", make_image(2, image_format="TIFF")))
    images = workspace.images()
    workspace.client.get(f"/api/images/{images[1]['id']}/file")  # membuat pratinjau PNG
    folder = settings.project_dir(workspace.id)
    assert len([path for path in folder.rglob("*") if path.is_file()]) == 5
    deleted = workspace.client.post(f"{workspace.url}/images/delete", json={"ids": [images[1]["id"]]})
    assert deleted.json() == 1
    assert len([path for path in folder.rglob("*") if path.is_file()]) == 2
    assert workspace.client.delete(workspace.url).status_code == 204
    assert not folder.exists()


def test_cannot_delete_images_of_another_project(workspace, new_workspace, make_image):
    workspace.upload(("a.jpg", make_image(1)))
    [image] = workspace.images()
    other = new_workspace("Lain")
    assert other.client.post(f"{other.url}/images/delete", json={"ids": [image["id"]]}).json() == 0
    assert len(workspace.images()) == 1
