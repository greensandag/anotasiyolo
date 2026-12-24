import io
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image as Pillow

from app.config import Settings
from app.main import create_app


@pytest.fixture
def settings(tmp_path):
    # Spasi dan '%' sengaja dipakai: keduanya umum di folder pengguna.
    return Settings(data_dir=tmp_path / "data 100%", frontend_dist=tmp_path / "dist")


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        yield client


@pytest.fixture
def engine(client):
    return client.app.state.engine


@pytest.fixture
def make_image():
    """Gambar kecil yang isinya berbeda untuk setiap nomor."""

    def build(number=0, size=(64, 48), image_format="JPEG", **options):
        color = (number * 37 % 256, number * 91 % 256, number // 7 % 256)
        output = io.BytesIO()
        Pillow.new("RGB", size, color).save(output, image_format, **options)
        return output.getvalue()

    return build


def wait_for(client, job_id):
    for _ in range(4000):
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["state"] != "running":
            return job
        time.sleep(0.01)
    raise AssertionError("Pekerjaan tidak selesai")


class Workspace:
    """Pintasan API untuk satu proyek."""

    def __init__(self, client, name="Uji"):
        self.client = client
        self.id = client.post("/api/projects", json={"name": name}).json()["id"]
        self.url = f"/api/projects/{self.id}"

    def get(self):
        return self.client.get(self.url).json()

    def add_class(self, name):
        body = self.client.post(f"{self.url}/classes", json={"name": name}).json()
        return next(item["id"] for item in body["classes"] if item["name"] == name)

    def upload(self, *files):
        response = self.client.post(f"{self.url}/images", files=[("files", file) for file in files])
        assert response.status_code == 200, response.text
        return response.json()

    def images(self, **params):
        return self.client.get(f"{self.url}/images", params=params).json()["items"]

    def save(self, image_id, boxes, status="done", version=None):
        if version is None:
            version = self.client.get(f"/api/images/{image_id}").json()["version"]
        return self.client.put(
            f"/api/images/{image_id}/annotations",
            json={"version": version, "status": status, "boxes": boxes},
        )

    def export(self, **options):
        """Tunggu ekspor selesai. Jawaban galat dikembalikan apa adanya."""
        response = self.client.post(f"{self.url}/export", json=options)
        if response.status_code != 202:
            return response
        job = wait_for(self.client, response.json()["id"])
        assert job["state"] == "done", job
        return SimpleNamespace(status_code=200, json=lambda: job["result"])


@pytest.fixture
def workspace(client):
    return Workspace(client)


@pytest.fixture
def new_workspace(client):
    return lambda name: Workspace(client, name)
