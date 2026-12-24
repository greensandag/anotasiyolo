#!/usr/bin/env python3
"""Uji paket yang sudah terpasang: buka seperti pemakai, kerjakan alur singkat, lalu tutup.

  python3 installer/uji_asap.py /Applications/AnotasiYOLO.app
  python installer/uji_asap.py "%LOCALAPPDATA%\\Programs\\AnotasiYOLO"

Jalankan hanya di komputer uji: proyek percobaannya masuk ke folder data yang sebenarnya.
"""

import base64
import json
import os
import platform
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from io import BytesIO
from pathlib import Path

BASE = "http://127.0.0.1:8000"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def png(shade: int, size: int = 64) -> bytes:
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\0" + bytes((x * 4 + shade) % 256 for x in range(size)) for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def call(method: str, path: str, body=None, file: tuple[str, bytes] | None = None):
    headers, data = {}, None
    if body is not None:
        headers["Content-Type"], data = "application/json", json.dumps(body).encode()
    if file:
        mark = uuid.uuid4().hex
        headers["Content-Type"] = f"multipart/form-data; boundary={mark}"
        data = (f'--{mark}\r\nContent-Disposition: form-data; name="files"; filename="{file[0]}"\r\n\r\n'.encode()
                + file[1] + f"\r\n--{mark}--\r\n".encode())
    with OPENER.open(urllib.request.Request(BASE + path, data, headers, method=method), timeout=120) as answer:
        return answer.read()


def alive() -> dict | None:
    try:
        return json.loads(call("GET", "/health"))
    except OSError:
        return None


def main(target: str) -> None:
    if alive():
        raise SystemExit("Port 8000 sudah dipakai")
    path = Path(os.path.expandvars(target))
    if platform.system() == "Darwin":
        subprocess.run(["open", str(path)], check=True)
    else:
        subprocess.Popen([path / "python/pythonw.exe", "-I", "-B", "-m", "app.peluncur"], cwd="/")
    started = time.monotonic()
    while not (health := alive()):
        if time.monotonic() - started > 150:
            raise SystemExit("Aplikasi tidak kunjung terbuka")
        time.sleep(0.5)
    print(f"terbuka setelah {time.monotonic() - started:.0f} detik:", health)
    assert health["status"] == "ok"
    assert b"<html" in call("GET", "/")

    project = json.loads(call("POST", "/api/projects", {"name": f"Uji {uuid.uuid4().hex[:6]}"}))
    url = f"/api/projects/{project['id']}"
    label = json.loads(call("POST", f"{url}/classes", {"name": "lubang"}))["classes"][0]["id"]
    for number in range(4):
        call("POST", f"{url}/images", file=(f"{number}.png", png(number * 40)))
    for image in json.loads(call("GET", f"{url}/images"))["items"]:
        call("PUT", f"/api/images/{image['id']}/annotations", {
            "version": 0, "status": "done", "boxes": [{"class_id": label, "x": 10, "y": 10, "w": 20, "h": 20}]})
    job = json.loads(call("POST", f"{url}/export", {"train": 50, "val": 50, "test": 0}))
    while job["state"] == "running":
        time.sleep(0.3)
        job = json.loads(call("GET", f"/api/jobs/{job['id']}"))
    assert job["state"] == "done" and job["result"]["ok"], job
    with zipfile.ZipFile(BytesIO(call("GET", f"{url}/export.zip"))) as dataset:
        assert "data.yaml" in dataset.namelist()
    # Pustaka video dimuat saat file yang bukan video ditolak dengan sopan.
    try:
        mark = "x"
        data = (f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="a.mp4"\r\n\r\n'.encode()
                + base64.b64decode("AAAA") + f"\r\n--{mark}--\r\n".encode())
        OPENER.open(urllib.request.Request(
            f"{BASE}{url}/videos", data, {"Content-Type": f"multipart/form-data; boundary={mark}"}), timeout=60)
        raise SystemExit("Video rusak seharusnya ditolak")
    except urllib.error.HTTPError as error:
        assert error.code == 422, error
    call("POST", "/api/shutdown")
    for _ in range(40):
        if not alive():
            print("Lulus")
            return
        time.sleep(0.5)
    raise SystemExit("Aplikasi tidak tertutup")


if __name__ == "__main__":
    main(sys.argv[1])
