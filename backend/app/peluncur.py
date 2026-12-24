"""Peluncur untuk versi terpasang (installer/), tanpa terminal dan tanpa memasang apa pun.

  python -m app.peluncur            nyalakan server bila belum menyala, buka browser, lalu selesai
  python -m app.peluncur --tutup    tutup server; dipakai installer sebelum mengganti file

Server berjalan sebagai proses terpisah. Peluncurnya selalu selesai, supaya klik berikutnya di macOS
menjalankannya lagi, bukan hanya mengaktifkan aplikasi yang sudah berjalan.
"""

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

from . import __version__

NAME = "AnotasiYOLO"
HOST = "127.0.0.1"
PORTS = range(8000, 8010)
# Pembukaan pertama bisa lama: antivirus memeriksa setiap pustaka.
START_SECONDS = 120


def data_dir() -> Path:
    """Di luar folder aplikasi, supaya pembaruan dan penghapusan aplikasi tidak menyentuh data."""
    if chosen := os.environ.get("ANOTASIYOLO_DATA_DIR"):
        base = Path(chosen).expanduser()
    elif os.name == "nt":
        # Sengaja bukan folder program, yang dihapus saat aplikasi dicopot.
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / f"{NAME} Data"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / NAME
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "anotasiyolo"
    return base.resolve()


def health(port: int, folder: Path) -> dict | None:
    """Keadaan server AnotasiYOLO dengan folder data ini. None jika port itu kosong atau milik yang lain."""
    # Tanpa proxy: pengaturan proxy kantor atau kampus tidak berlaku untuk komputer ini sendiri.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://{HOST}:{port}/health", timeout=3) as answer:
            found = json.load(answer)
    except urllib.error.HTTPError as error:
        try:
            found = json.load(error)  # 503: databasenya bermasalah, tetapi servernya milik kita.
        except ValueError:
            return None
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) and found.get("data_dir") == str(folder) else None


def occupied(port: int) -> bool:
    with socket.socket() as probe:
        if os.name == "nt":
            # Menyambung ke port kosong di Windows baru ditolak setelah lama; mencoba memakainya langsung terjawab.
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                probe.bind((HOST, port))
            except OSError:
                return True
            return False
        probe.settimeout(0.5)
        return probe.connect_ex((HOST, port)) == 0


def find_server(folder: Path) -> tuple[int, dict] | None:
    for port in PORTS:
        if occupied(port) and (found := health(port, folder)):
            return port, found
    return None


def close_server(port: int, folder: Path) -> str:
    """Kembalikan pesan jika server menolak ditutup, misalnya karena sedang mengekspor."""
    request = urllib.request.Request(f"http://{HOST}:{port}/api/shutdown", method="POST")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        opener.open(request, timeout=5).close()
    except urllib.error.HTTPError as error:
        try:
            return str(json.load(error)["detail"])
        except (ValueError, KeyError, TypeError):
            return f"{NAME} tidak bisa ditutup"
    except OSError:
        pass
    for _ in range(60):
        if not occupied(port) and idle(folder):
            time.sleep(1)  # Prosesnya masih perlu sesaat untuk melepas file di Windows.
            return ""
        time.sleep(0.25)
    return f"{NAME} tidak kunjung tertutup"


def tell(message: str) -> None:
    """Tampilkan pesan galat. Tidak ada terminal untuk mencetaknya."""
    print(message, file=sys.stderr) if sys.stderr else None
    if os.environ.get("ANOTASIYOLO_DIAM"):
        return
    if os.name == "nt":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, NAME, 0x10)
    elif sys.platform == "darwin":
        # Pesan dikirim sebagai argumen, bukan disisipkan ke skripnya.
        script = ("on run argv\ndisplay dialog (item 1 of argv) with title (item 2 of argv) "
                  "buttons {\"Tutup\"} default button 1 with icon stop\nend run")
        subprocess.run(["osascript", "-e", script, message, NAME], check=False)


def log_path(folder: Path) -> Path:
    return folder / "log" / "server.log"


def spawn(port: int, folder: Path) -> subprocess.Popen:
    log = log_path(folder)
    log.parent.mkdir(parents=True, exist_ok=True)
    if log.exists() and log.stat().st_size > 2_000_000:
        log.replace(log.with_suffix(".lama.log"))
    options: dict = (
        {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
        if os.name == "nt" else {"start_new_session": True})
    with log.open("ab") as output:
        return subprocess.Popen(
            [sys.executable, "-X", "utf8", *(["-I", "-B"] if sys.flags.isolated else []),
             "-m", "app.peluncur", "--server", str(port)],
            cwd=Path(__file__).resolve().parents[1], stdin=subprocess.DEVNULL, stdout=output, stderr=output,
            env={**os.environ, "ANOTASIYOLO_DATA_DIR": str(folder)}, **options)


def hold_lock(folder: Path):
    """Dua server tidak boleh memakai satu folder data, misalnya karena ikonnya diklik dua kali beruntun."""
    folder.mkdir(parents=True, exist_ok=True)
    file = (folder / ".server.lock").open("a+")
    try:
        if os.name == "nt":
            import msvcrt

            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        file.close()
        return None
    return file


def idle(folder: Path) -> bool:
    """Tidak ada server yang memakai folder data ini."""
    if lock := hold_lock(folder):
        lock.close()
        return True
    return False


def serve(port: int) -> int:
    folder = data_dir()
    lock = hold_lock(folder)
    if lock is None:
        return 0  # Server lain sedang menyala; peluncurnya akan menemukannya.
    import uvicorn

    print(f"--- {time.strftime('%Y-%m-%d %H:%M:%S')} {NAME} {__version__}, port {port}", flush=True)
    try:
        uvicorn.run("app.main:create_app", factory=True, host=HOST, port=port, log_level="warning")
    except KeyboardInterrupt:
        pass  # Tombol Tutup aplikasi.
    finally:
        lock.close()
    return 0


def start(browser: bool) -> int:
    folder = data_dir()
    found = find_server(folder)
    if found and found[1].get("version") != __version__:
        # Baru diperbarui, tetapi versi lamanya masih menyala.
        if problem := close_server(found[0], folder):
            tell(f"Versi baru belum bisa dibuka. {problem}.")
            return 1
        found = None
    if found is None:
        port = next((port for port in PORTS if not occupied(port)), None)
        if port is None:
            tell(f"Port {PORTS[0]} sampai {PORTS[-1]} sedang dipakai program lain. Tutup salah satunya, lalu coba lagi.")
            return 1
        try:
            server = spawn(port, folder)
        except OSError as error:
            tell(f"{NAME} tidak bisa menulis ke {folder}: {error.strerror or error}")
            return 1
        until = time.monotonic() + START_SECONDS
        # Dicari di semua port: peluncur lain bisa lebih dulu menyalakannya di port berbeda.
        while not (found := find_server(folder)):
            if server.poll() == 0 and idle(folder):
                return 0  # Sudah terbuka, lalu langsung ditutup pemakainya.
            if time.monotonic() > until or server.poll():
                tell(f"{NAME} gagal dibuka. Kirimkan file ini kepada pembuatnya:\n{log_path(folder)}")
                return 1
            time.sleep(0.25)
    if browser:
        webbrowser.open(f"http://{HOST}:{found[0]}/")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", type=int, metavar="PORT", help="dipakai peluncur sendiri")
    parser.add_argument("--tutup", action="store_true")
    parser.add_argument("--tanpa-browser", action="store_true")
    options = parser.parse_args()
    if options.server:
        return serve(options.server)
    if options.tutup:
        found = find_server(data_dir())
        if found and (problem := close_server(found[0], data_dir())):
            tell(f"{problem}.")
            return 1
        return 0
    return start(not options.tanpa_browser)


if __name__ == "__main__":
    sys.exit(main())
