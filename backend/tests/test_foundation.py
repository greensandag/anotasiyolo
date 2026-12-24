import base64
import sqlite3

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, select

from app import db
from app.config import Settings
from app.main import create_app
from app.models import Annotation, Image, LabelClass, Project


def seed(session):
    project = Project(name="Uji", task="detect")
    session.add(project)
    session.flush()
    label = LabelClass(project_id=project.id, name="bangunan", color="#ff0000", position=0)
    image = Image(
        project_id=project.id, file_name="a.jpg", stored_path="a.jpg", sha256="x", width=10, height=10
    )
    session.add_all([label, image])
    session.flush()
    session.add(Annotation(image_id=image.id, class_id=label.id, geometry={"x": 1.5}))
    session.commit()
    return project, label


def test_health_reports_migrated_database(client, settings):
    response = client.get("/health")
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "ok"
    assert body["database"]["revision"] == db.latest_revision()
    assert body["data_dir"] == str(settings.data_dir)
    assert settings.db_path.exists()


def test_health_is_503_when_schema_is_missing(client, engine):
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE alembic_version"))
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["database"]["ok"] is False


def test_foreign_host_is_rejected(client):
    assert client.get("/health", headers={"host": "jahat.example"}).status_code == 400


def test_request_from_other_site_is_rejected(client):
    body = {"name": "Penyusup"}
    blocked = client.post("/api/projects", json=body, headers={"origin": "https://jahat.example"})
    assert blocked.status_code == 403
    allowed = client.post("/api/projects", json=body, headers={"origin": "http://127.0.0.1:5173"})
    assert allowed.status_code == 201


def test_frontend_is_served_from_same_address(settings):
    settings.frontend_dist.mkdir()
    (settings.frontend_dist / "index.html").write_text("halaman", encoding="utf-8")
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        assert client.get("/").text == "halaman"
        assert client.get("/health").json()["status"] == "ok"


def test_migrations_match_models(engine):
    with engine.connect() as connection:
        context = MigrationContext.configure(connection)
        differences = [
            item for item in compare_metadata(context, SQLModel.metadata)
            # Alembic tidak bisa membaca ON DELETE pada kolom yang ditambahkan lewat ALTER TABLE.
            if not (item[0] in ("add_fk", "remove_fk") and item[1].column_keys == ["video_id"])
        ]
        assert differences == []
        keys = connection.execute(text("PRAGMA foreign_key_list(image)")).mappings().all()
        assert {(k["from"], k["table"], k["on_delete"]) for k in keys} == {
            ("project_id", "project", "CASCADE"), ("video_id", "video", "CASCADE")
        }


def test_deleting_project_removes_its_children(engine):
    with Session(engine) as session:
        project, _ = seed(session)
        # Kelas RESTRICT terhadap anotasi, jadi gambar harus dihapus lebih dulu.
        session.execute(text("DELETE FROM image"))
        session.delete(project)
        session.commit()
        for table in (LabelClass, Image, Annotation):
            assert session.exec(select(table)).all() == []


def test_class_in_use_cannot_be_deleted(engine):
    with Session(engine) as session:
        _, label = seed(session)
        session.delete(label)
        with pytest.raises(IntegrityError):
            session.commit()


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO project (name, task, created_at, updated_at) VALUES ('B', 'coco', '', '')",
        "UPDATE image SET status = 'entah'",
        "UPDATE image SET width = 0",
        "INSERT INTO image (project_id, file_name, stored_path, sha256, width, height, status,"
        " created_at, updated_at) VALUES (1, 'b', 'b', 'x', 1, 1, 'done', '', '')",
    ],
    ids=["task", "status", "ukuran", "duplikat"],
)
def test_database_rejects_invalid_rows(engine, statement):
    with Session(engine) as session:
        seed(session)
        with pytest.raises(IntegrityError):
            session.execute(text(statement))


def test_restart_keeps_data(settings):
    for _ in range(2):
        with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
            with Session(client.app.state.engine) as session:
                if not session.exec(select(Project)).first():
                    seed(session)
                assert len(session.exec(select(Annotation)).all()) == 1
    assert list(settings.data_dir.glob("*.bak")) == []


def test_upgrade_backs_up_existing_database(settings, monkeypatch):
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        engine = client.app.state.engine
        with Session(engine) as session:
            seed(session)
        monkeypatch.setattr(db, "latest_revision", lambda: "berikutnya")
        db.migrate(engine, settings.db_path)
    [backup] = settings.data_dir.glob("*.bak")
    connection = sqlite3.connect(backup)
    assert connection.execute("SELECT COUNT(*) FROM annotation").fetchone() == (1,)
    connection.close()


def test_public_server_needs_a_password(tmp_path):
    def settings(password):
        return Settings(data_dir=tmp_path / "d", frontend_dist=tmp_path / "x",
                        public_hosts=("uji.example.com",), password=password)

    with pytest.raises(ValueError, match="PASSWORD"):
        settings("pendek")
    with TestClient(create_app(settings("rahasia-panjang-é")), base_url="https://uji.example.com") as client:
        denied = client.get("/api/projects")
        assert denied.status_code == 401 and denied.headers["www-authenticate"].startswith("Basic")
        assert client.get("/health").status_code == 401
        for wrong in (("a", "salah"), ("a", "")):
            assert client.get("/api/projects", auth=wrong).status_code == 401
        for header in ("Basic !!!", "Basic", "Bearer rahasia-panjang"):
            assert client.get("/api/projects", headers={"Authorization": header}).status_code == 401
        token = {"Authorization": "Basic " + base64.b64encode("x:rahasia-panjang-é".encode()).decode()}
        assert client.get("/api/projects", headers=token).status_code == 200
        same = {**token, "Origin": "https://uji.example.com"}
        assert client.post("/api/projects", json={"name": "A"}, headers=same).status_code == 201
        other = {**token, "Origin": "https://lain.example.com"}
        assert client.post("/api/projects", json={"name": "B"}, headers=other).status_code == 403
        assert client.get("/api/projects", headers={**token, "Host": "lain.example.com"}).status_code == 400
