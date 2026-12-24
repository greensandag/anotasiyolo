import signal
import threading

import pytest

from app import api


def test_practice_can_be_repeated_without_touching_other_projects(client, workspace, make_image):
    label = workspace.add_class("lubang")
    workspace.upload(("a.jpg", make_image(1)))
    mine = workspace.images()[0]["id"]
    box = {"class_id": label, "x": 5, "y": 5, "w": 20, "h": 20}
    workspace.save(mine, [box])
    client.post("/api/projects", json={"name": "Latihan melabeli"})

    first = client.post("/api/practice").json()
    assert first["guide"] == "latihan" and first["images"] == 2 and first["min_side"] == 12
    assert first["name"] == "Latihan melabeli 2"
    assert [item["name"] for item in first["classes"]] == ["lubang", "tepi_rusak", "jendela"]
    image = first["next_image"]
    saved = client.put(f"/api/images/{image}/annotations", json={
        "version": 0, "status": "done", "boxes": [{**box, "class_id": first["classes"][0]["id"]}]})
    assert saved.status_code == 200
    again = client.post("/api/practice").json()
    assert again["id"] == first["id"] and again["objects"] == 0 and again["images"] == 2
    names = [i["file_name"] for i in client.get(f"/api/projects/{again['id']}/images").json()["items"]]
    assert names == ["daun-rusak.jpg", "daun-kuning.jpg"]
    assert len(client.get(f"/api/images/{mine}").json()["boxes"]) == 1


def test_next_image_is_the_first_unfinished_one(workspace, make_image):
    label = workspace.add_class("a")
    workspace.upload(*[(f"{i}.jpg", make_image(i)) for i in range(3)])
    ids = [item["id"] for item in workspace.images()]
    assert workspace.get()["next_image"] == ids[0]
    workspace.save(ids[0], [{"class_id": label, "x": 5, "y": 5, "w": 20, "h": 20}])
    workspace.save(ids[1], [], "no_objects")
    assert workspace.get()["next_image"] == ids[2]
    unfinished = workspace.client.get(f"{workspace.url}/image-ids", params={"unfinished": True}).json()
    assert unfinished == [ids[2]]
    workspace.save(ids[2], [], "no_objects")
    assert workspace.get()["next_image"] is None


def test_shutdown_sends_an_interrupt(client, monkeypatch):
    called, done = [], threading.Event()
    monkeypatch.setattr(api.signal, "raise_signal", lambda number: (called.append(number), done.set()))
    assert client.post("/api/shutdown", headers={"origin": "https://jahat.example"}).status_code == 403
    assert client.post("/api/shutdown").status_code == 202
    assert done.wait(3) and called == [signal.SIGINT]


@pytest.mark.parametrize("busy", [True])
def test_shutdown_waits_for_running_work(client, monkeypatch, busy):
    monkeypatch.setattr(client.app.state.jobs, "any_running", lambda: busy)
    assert client.post("/api/shutdown").status_code == 409
