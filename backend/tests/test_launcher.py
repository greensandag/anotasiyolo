"""Peluncur versi terpasang, dijalankan sebagai proses sungguhan."""

import http.server
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from app import __version__, peluncur

BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def folder(tmp_path):
    # Spasi dan huruf non-ASCII umum di nama pengguna.
    folder = (tmp_path / "Data Pengguna é").resolve()
    yield folder
    if found := peluncur.find_server(folder):
        peluncur.close_server(found[0], folder)


def launch(folder, *options):
    return subprocess.run(
        [sys.executable, "-m", "app.peluncur", *options], cwd=BACKEND, capture_output=True, text=True, timeout=150,
        env={**os.environ, "ANOTASIYOLO_DATA_DIR": str(folder), "ANOTASIYOLO_DIAM": "1"})


def test_opens_once_and_closes(folder):
    first = launch(folder, "--tanpa-browser")
    assert first.returncode == 0, first.stderr
    port, health = peluncur.find_server(folder)
    assert health["version"] == __version__ and health["status"] == "ok"
    # Klik kedua memakai server yang sama.
    assert launch(folder, "--tanpa-browser").returncode == 0
    assert [p for p in peluncur.PORTS if peluncur.occupied(p) and peluncur.health(p, folder)] == [port]
    assert launch(folder, "--tutup").returncode == 0
    assert peluncur.find_server(folder) is None
    # Menutup yang sudah tertutup bukan kesalahan.
    assert launch(folder, "--tutup").returncode == 0
    assert (folder / "anotasiyolo.db").is_file()


def test_closing_right_after_opening_leaves_no_launcher(folder):
    """Ditemukan di Windows asli: peluncurnya terus mencari server yang sudah ditutup."""
    process = subprocess.Popen(
        [sys.executable, "-m", "app.peluncur", "--tanpa-browser"], cwd=BACKEND,
        env={**os.environ, "ANOTASIYOLO_DATA_DIR": str(folder), "ANOTASIYOLO_DIAM": "1"})
    until = time.monotonic() + 60
    while not (found := peluncur.find_server(folder)) and time.monotonic() < until:
        time.sleep(0.02)
    assert peluncur.close_server(found[0], folder) == ""
    assert process.wait(timeout=20) == 0


def test_two_quick_clicks_start_one_server(folder):
    results = []
    threads = [threading.Thread(target=lambda: results.append(launch(folder, "--tanpa-browser"))) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert [result.returncode for result in results] == [0, 0, 0], [r.stderr for r in results]
    assert sum(bool(peluncur.occupied(p) and peluncur.health(p, folder)) for p in peluncur.PORTS) == 1


def test_uses_another_port_when_taken(folder):
    class Other(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data_dir": "milik lain"}')

        def log_message(self, *_):
            pass

    try:
        other = http.server.ThreadingHTTPServer((peluncur.HOST, peluncur.PORTS[0]), Other)
    except OSError:
        pytest.skip("port 8000 sudah dipakai di komputer ini")
    threading.Thread(target=other.serve_forever, daemon=True).start()
    try:
        assert launch(folder, "--tanpa-browser").returncode == 0
        assert peluncur.find_server(folder)[0] != peluncur.PORTS[0]
    finally:
        other.shutdown()
        other.server_close()


def test_reports_a_broken_start(folder):
    folder.mkdir(parents=True)
    (folder / "anotasiyolo.db").write_bytes(b"bukan database" * 100)
    result = launch(folder, "--tanpa-browser")
    assert result.returncode == 1 and "server.log" in result.stderr
    assert "not a database" in (folder / "log" / "server.log").read_text(encoding="utf-8")
