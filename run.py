#!/usr/bin/env python3
"""Jalankan AnotasiYOLO.

  python run.py           pasang kebutuhan bila perlu, lalu buka aplikasi
  python run.py dev       mode pengembangan (muat ulang otomatis)
  python run.py test      tes backend dan frontend
  python run.py test --e2e   ditambah tes browser (Playwright)
  python run.py setup-ai  pasang Ultralytics (opsional, unduhan besar karena PyTorch)

Hanya memakai pustaka standar supaya bisa berjalan sebelum apa pun dipasang.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
STAMPS = ROOT / ".setup-stamps"
VENV = BACKEND / ".venv"
VENV_PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
HOST = "127.0.0.1"
DEV_PORT = 5173
MIN_NODE = (22, 12)


def run(*command, cwd):
    result = subprocess.run([str(part) for part in command], cwd=cwd)
    if result.returncode:
        sys.exit(f"\nGagal menjalankan: {' '.join(str(part) for part in command)}")


def fingerprint(paths):
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(ROOT).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def step(name, inputs, output, action):
    """Jalankan action hanya jika masukannya berubah atau keluarannya belum ada."""
    stamp = STAMPS / name
    current = fingerprint(inputs)
    if output.exists() and stamp.exists() and stamp.read_text() == current:
        return
    stamp.unlink(missing_ok=True)
    action()
    STAMPS.mkdir(exist_ok=True)
    stamp.write_text(current)


def find_node():
    node, npm = shutil.which("node"), shutil.which("npm")
    if not node or not npm:
        sys.exit("Node.js belum terpasang. Unduh versi LTS dari https://nodejs.org lalu coba lagi.")
    text = subprocess.run([node, "--version"], capture_output=True, text=True).stdout
    found = tuple(int(part) for part in re.findall(r"\d+", text)[:2])
    if found < MIN_NODE:
        sys.exit(f"Node.js {text.strip()} terlalu lama. Dibutuhkan versi {MIN_NODE[0]}.{MIN_NODE[1]}+.")
    return node, npm


def setup_backend():
    def install():
        print("Memasang kebutuhan backend...")
        if not VENV_PYTHON.exists():
            run(sys.executable, "-m", "venv", VENV, cwd=BACKEND)
        run(VENV_PYTHON, "-m", "pip", "install", "-q", "--disable-pip-version-check",
            "-e", ".[dev]", cwd=BACKEND)

    step("backend", [BACKEND / "pyproject.toml"], VENV_PYTHON, install)


def setup_frontend(npm):
    def install():
        print("Memasang kebutuhan frontend...")
        run(npm, "ci", "--no-audit", "--no-fund", cwd=FRONTEND)

    step("frontend", [FRONTEND / "package-lock.json"], FRONTEND / "node_modules", install)


def build_frontend():
    def build():
        print("Membangun antarmuka...")
        run(npm, "run", "build", cwd=FRONTEND)

    inputs = [path for path in (FRONTEND / "src").rglob("*")
              if path.is_file() and not path.name.startswith(".")]  # .DS_Store bukan masukan
    inputs += [FRONTEND / name for name in
               ("index.html", "package-lock.json", "vite.config.ts", "tsconfig.json")]
    # Sidiknya disimpan di dalam dist, supaya paket yang sudah dibangun tidak membutuhkan Node.js.
    marker, current = FRONTEND / "dist" / ".sidik", fingerprint(inputs)
    if marker.exists() and marker.read_text() == current:
        return
    node, npm = find_node()
    setup_frontend(npm)
    build()
    marker.write_text(current)


def already_running(port):
    """Aplikasi ini sudah terbuka di port itu, misalnya karena peluncurnya diklik dua kali."""
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/health", timeout=2) as answer:
            return json.load(answer).get("data_dir") == str(data_dir())
    except (OSError, ValueError, AttributeError):
        return False


def data_dir():
    return Path(os.environ.get("ANOTASIYOLO_DATA_DIR") or ROOT / "data").expanduser().resolve()


def require_free_port(port):
    with socket.socket() as probe:
        if probe.connect_ex((HOST, port)) == 0:
            sys.exit(f"Port {port} sedang dipakai. Tutup program itu atau pakai --port lain.")


def open_when_ready(url, health):
    def wait():
        for _ in range(120):
            try:
                with urllib.request.urlopen(health, timeout=1):
                    webbrowser.open(url)
                    return
            except OSError:
                time.sleep(0.25)

    threading.Thread(target=wait, daemon=True).start()


def supervise(processes):
    """Tunggu sampai salah satu proses selesai, lalu hentikan sisanya."""
    try:
        while all(process.poll() is None for process in processes):
            time.sleep(0.2)
        # -2 dan 130: dihentikan lewat Ctrl+C atau tombol Tutup aplikasi.
        return max(0 if process.returncode in (-2, 130, None) else process.returncode for process in processes)
    except KeyboardInterrupt:
        return 0
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", default="start", choices=["start", "dev", "test", "setup-ai"])
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true", help="jangan membuka browser")
    parser.add_argument("--e2e", action="store_true", help="sertakan tes browser")
    options = parser.parse_args()

    if sys.version_info < (3, 11):
        sys.exit("Dibutuhkan Python 3.11 atau lebih baru.")
    if options.mode == "setup-ai":
        setup_backend()
        print("Memasang Ultralytics dan PyTorch. Ini bisa memakan beberapa menit...")
        run(VENV_PYTHON, "-m", "pip", "install", "--disable-pip-version-check", "-e", ".[ai]",
            cwd=BACKEND)
        print("\nSelesai. Jalankan lagi: python run.py")
        return 0
    if options.mode == "start" and already_running(options.port):
        print(f"AnotasiYOLO sudah berjalan di http://{HOST}:{options.port}")
        if not options.no_browser:
            webbrowser.open(f"http://{HOST}:{options.port}")
        return 0
    if options.mode != "test":
        require_free_port(options.port)
    setup_backend()
    if options.mode != "start":
        node, npm = find_node()
        setup_frontend(npm)

    if options.mode == "test":
        run(VENV_PYTHON, "-m", "pytest", "-q", cwd=BACKEND)
        run(npm, "run", "typecheck", cwd=FRONTEND)
        run(npm, "test", cwd=FRONTEND)
        if options.e2e:
            build_frontend()
            if not os.environ.get("PLAYWRIGHT_CHROMIUM_PATH"):
                run(npm, "exec", "playwright", "install", "chromium", cwd=FRONTEND)
            run(npm, "run", "e2e", cwd=FRONTEND)
        return 0

    server = [str(VENV_PYTHON), "-m", "uvicorn", "app.main:create_app", "--factory",
              "--host", HOST, "--port", str(options.port)]
    health = f"http://{HOST}:{options.port}/health"
    if options.mode == "dev":
        require_free_port(DEV_PORT)
        url = f"http://{HOST}:{DEV_PORT}"
        vite = [node, str(FRONTEND / "node_modules" / "vite" / "bin" / "vite.js"),
                "--host", HOST, "--port", str(DEV_PORT), "--strictPort"]
        environment = {**os.environ, "ANOTASIYOLO_API": f"http://{HOST}:{options.port}"}
        processes = [
            subprocess.Popen([*server, "--reload", "--reload-dir", "app"], cwd=BACKEND),
            subprocess.Popen(vite, cwd=FRONTEND, env=environment),
        ]
    else:
        build_frontend()
        url = f"http://{HOST}:{options.port}"
        processes = [subprocess.Popen([*server, "--log-level", "warning"], cwd=BACKEND)]

    print(f"\nAnotasiYOLO: {url}\nTekan Ctrl+C untuk berhenti.\n", flush=True)
    if not options.no_browser:
        open_when_ready(url, health)
    return supervise(processes)


if __name__ == "__main__":
    sys.exit(main())
