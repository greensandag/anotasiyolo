import pytest


@pytest.fixture
def image(workspace, make_image):
    workspace.upload(("a.jpg", make_image(1)))
    return workspace.images()[0]["id"]


def box(class_id, x=1, y=2, w=10, h=12):
    return {"class_id": class_id, "x": x, "y": y, "w": w, "h": h, "track": None, "keyframe": True,
            "uncertain": False}


def read(workspace, image):
    return workspace.client.get(f"/api/images/{image}").json()


def test_boxes_are_saved_and_clipped(workspace, image):
    label = workspace.add_class("jalan")
    response = workspace.save(image, [box(label), box(label, x=-5, y=40, w=10, h=50)])
    assert (response.json()["version"], response.json()["status"]) == (1, "done")
    assert read(workspace, image)["boxes"] == [box(label), box(label, x=0, y=40, w=5, h=8)]


def test_stale_save_is_refused(workspace, image):
    label = workspace.add_class("jalan")
    assert workspace.save(image, [box(label)], version=0).status_code == 200
    assert workspace.save(image, [], version=0).status_code == 409
    assert len(read(workspace, image)["boxes"]) == 1


@pytest.mark.parametrize("bad", [{"w": 0}, {"x": 500}, {"w": -4}])
def test_invalid_box_is_refused_and_nothing_changes(workspace, image, bad):
    label = workspace.add_class("jalan")
    workspace.save(image, [box(label)])
    assert workspace.save(image, [box(label, **bad)]).status_code == 422
    assert read(workspace, image)["boxes"] == [box(label)]
    assert read(workspace, image)["version"] == 1


def test_class_of_other_project_is_refused(workspace, new_workspace, image):
    foreign = new_workspace("Lain").add_class("jalan")
    assert workspace.save(image, [box(foreign)]).status_code == 422


@pytest.mark.parametrize(
    ("status", "filled", "expected"),
    [
        ("done", False, "in_progress"), ("no_objects", True, "in_progress"),
        ("unannotated", True, "in_progress"), ("no_objects", False, "no_objects"),
        ("needs_review", True, "needs_review"), ("done", True, "done"),
    ],
)
def test_status_never_contradicts_content(workspace, image, status, filled, expected):
    label = workspace.add_class("jalan")
    boxes = [box(label)] if filled else []
    assert workspace.save(image, boxes, status=status).json()["status"] == expected


def test_class_order_stays_contiguous(workspace):
    first, second, third = (workspace.add_class(name) for name in "abc")
    workspace.client.put(f"{workspace.url}/classes/order", json={"ids": [third, first, second]})
    workspace.client.delete(f"/api/classes/{first}")
    assert [(c["name"], c["position"]) for c in workspace.get()["classes"]] == [("c", 0), ("b", 1)]
    stale = workspace.client.put(f"{workspace.url}/classes/order", json={"ids": [third]})
    assert stale.status_code == 409


def test_merge_moves_objects(workspace, image):
    first, second = workspace.add_class("rumah"), workspace.add_class("Rumah")
    workspace.save(image, [box(first), box(second)])
    body = workspace.client.post(f"/api/classes/{second}/merge", json={"into": first}).json()
    assert [(c["name"], c["objects"]) for c in body["classes"]] == [("rumah", 2)]
    # Editor yang masih memegang versi lama harus ditolak.
    assert workspace.save(image, [], version=1).status_code == 409


def test_deleting_used_class_needs_confirmation(workspace, image):
    label = workspace.add_class("rumah")
    workspace.save(image, [box(label)])
    assert workspace.client.delete(f"/api/classes/{label}").status_code == 409
    assert workspace.client.delete(f"/api/classes/{label}?with_objects=true").status_code == 200
    assert read(workspace, image)["boxes"] == []
    assert read(workspace, image)["status"] == "in_progress"


def test_names_must_be_unique_and_filled(workspace, client):
    workspace.add_class("rumah")
    assert client.post(f"{workspace.url}/classes", json={"name": " rumah "}).status_code == 409
    assert client.post(f"{workspace.url}/classes", json={"name": "  "}).status_code == 422
    assert client.post("/api/projects", json={"name": "Uji"}).status_code == 409
    assert client.patch(workspace.url, json={"name": "Uji"}).status_code == 200
    assert client.post("/api/projects", json={"name": "B", "task": "segment"}).status_code == 422
