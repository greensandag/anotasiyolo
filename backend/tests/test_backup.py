import io
import json
import sqlite3
import zipfile

import pytest
from conftest import Workspace, wait_for
from fastapi.testclient import TestClient

from app import backup
from app.main import create_app


def back_up(client, full=False):
    job = wait_for(client, client.post("/api/backup", json={"full": full}).json()["id"])
    assert job["state"] == "done", job
    return client.get("/api/backup/file").content


def restore(client, content):
    return client.post("/api/restore", files={"file": ("cadangan.zip", content)})


@pytest.fixture
def filled(workspace, make_image, settings):
    label = workspace.add_class("lubang")
    workspace.upload(("a.jpg", make_image(1)), ("b.jpg", make_image(2)))
    image = workspace.images()[0]["id"]
    workspace.save(image, [{"class_id": label, "x": 5, "y": 5, "w": 20, "h": 20}])
    # Satu video yang sudah diekstrak dan satu yang belum.
    for number, extracted in ((1, True), (2, False)):
        folder = settings.project_dir(workspace.id) / "videos" / str(number)
        (folder / "frames").mkdir(parents=True) if extracted else folder.mkdir(parents=True)
        (folder / "video.mp4").write_bytes(b"v" * 5000)
        if extracted:
            (folder / "frames" / "0.jpg").write_bytes(b"f" * 10)
    (settings.project_dir(workspace.id) / "export.zip").write_bytes(b"x" * 9999)
    return workspace


def test_backup_restores_everything_after_a_disaster(filled, client, settings, make_image):
    content = back_up(client)
    image = filled.images()[0]["id"]
    client.delete(filled.url)
    other = Workspace(client, "Setelah cadangan")
    assert restore(client, content).status_code == 204
    projects = client.get("/api/projects").json()
    assert [p["name"] for p in projects] == ["Uji"]
    assert len(client.get(f"/api/images/{image}").json()["boxes"]) == 1
    assert client.get(f"/api/images/{image}/file").status_code == 200
    # Aplikasi tetap bisa dipakai menulis.
    filled.upload(("c.jpg", make_image(3)))
    assert filled.get()["images"] == 3
    # Data sebelum pemulihan disimpan, bukan dihapus.
    kept = list(settings.data_dir.glob("cadangan/sebelum-pulih-*/anotasiyolo.db"))
    assert len(kept) == 1
    names = sqlite3.connect(kept[0]).execute("SELECT name FROM project").fetchall()
    assert names == [("Setelah cadangan",)] and other.id
    assert not list(settings.data_dir.glob(".pulih-*"))


def test_original_videos_are_optional(filled, client):
    def names(full):
        with zipfile.ZipFile(io.BytesIO(back_up(client, full))) as archive:
            assert json.loads(archive.read("keterangan.json"))["lengkap"] is full
            return {name.split("/", 2)[-1] for name in archive.namelist() if "videos/" in name}

    assert names(False) == {"videos/1/frames/0.jpg", "videos/2/video.mp4"}
    assert names(True) == {"videos/1/frames/0.jpg", "videos/1/video.mp4", "videos/2/video.mp4"}
    info = client.get("/api/backup").json()
    assert info["size_full"] - info["size"] == 5000
    assert info["full"] is True and info["downloaded"]


def test_only_the_latest_backup_is_kept(filled, client, settings, monkeypatch):
    back_up(client)
    first = client.get("/api/backup").json()["file"]
    (settings.data_dir / "cadangan" / first).rename(
        settings.data_dir / "cadangan" / "anotasiyolo-cadangan-20200101-000000.zip")
    back_up(client)
    assert len(list(settings.data_dir.glob("cadangan/anotasiyolo-cadangan-*.zip"))) == 1


def make_zip(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return output.getvalue()


def test_bad_backups_change_nothing(filled, client, settings, tmp_path):
    good = zipfile.ZipFile(io.BytesIO(back_up(client)))
    newer = tmp_path / "baru.db"
    newer.write_bytes(good.read("anotasiyolo.db"))
    connection = sqlite3.connect(newer)
    connection.execute("UPDATE alembic_version SET version_num = '9999'")
    connection.commit()
    connection.close()  # Isi WAL baru masuk ke file utamanya di sini.
    note = good.read("keterangan.json")
    cases = {
        "bukan zip": (b"halo", "rusak atau bukan"),
        "zip lain": (make_zip({"a.txt": "x"}), "bukan cadangan"),
        "alamat keluar": (make_zip({"keterangan.json": note, "anotasiyolo.db": b"", "projects/../../x": "x"}), "tidak wajar"),
        "database rusak": (make_zip({"keterangan.json": note, "anotasiyolo.db": b"rusak" * 99}), "rusak"),
        "versi baru": (make_zip({"keterangan.json": note, "anotasiyolo.db": newer.read_bytes()}), "lebih baru"),
    }
    for name, (content, message) in cases.items():
        response = restore(client, content)
        assert response.status_code == 422 and message in response.json()["detail"], name
    assert filled.get()["objects"] == 1
    assert not list(settings.data_dir.glob(".pulih-*")) and not (settings.data_dir.parent / "x").exists()


def test_failed_swap_puts_the_data_back(filled, client, monkeypatch):
    content = back_up(client)

    def broken(*_):
        raise RuntimeError("gagal")

    monkeypatch.setattr(backup, "migrate", broken)
    assert restore(client, content).status_code == 422
    assert filled.get()["objects"] == 1


def test_restore_waits_for_running_work(client, monkeypatch):
    monkeypatch.setattr(client.app.state.jobs, "any_running", lambda: True)
    assert restore(client, b"").status_code == 409


def test_daily_copies(settings, make_image):
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        work = Workspace(client)
        work.add_class("a")
    folder = settings.data_dir / "cadangan" / "otomatis"
    [first] = folder.glob("*.db")
    first.rename(folder / "2020-01-01.db")
    for day in range(2, 10):
        (folder / f"2020-01-0{day}.db").write_bytes(b"x")
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        names = client.get("/api/backup").json()["automatic"]
        assert len(names) == 7 and names[-1] == "2020-01-04"
        today = names[0]
        client.delete(work.url)
        assert client.get("/api/projects").json() == []
        assert client.post("/api/restore/2020-01-05").status_code == 422
        assert client.post("/api/restore/tidak-ada").status_code == 422
        assert client.post(f"/api/restore/{today}").status_code == 204
        assert [p["name"] for p in client.get("/api/projects").json()] == ["Uji"]
