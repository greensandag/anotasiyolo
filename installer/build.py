#!/usr/bin/env python3
"""Rakit installer Windows dan aplikasi macOS dari Linux, atau aplikasi macOS dari Mac.

  python3 installer/build.py win-64 osx-64 osx-arm64 --kerja /tmp/rakit --keluar /tmp/hasil

Butuh: Python 3.13 (untuk .pyc yang cocok), pip, `zstandard`, `makensis` (Windows),
serta `ziglang` dan, bila tidak merakit di Mac, `rcodesign` (`cargo install apple-codesign`).
frontend/dist harus sudah dibangun: python run.py.

Isi paket: Python dari conda-forge (python.json, diperiksa SHA-256-nya), pustaka dari PyPI
(pustaka.txt), dan aplikasi ini. Alamat pengganti (placeholder) di biner conda tidak diisi,
jadi modul yang membutuhkannya (curses, readline, tkinter) dibuang. Jalankan periksa_mac.py sesudahnya.
"""

import argparse
import hashlib
import io
import json
import os
import plistlib
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

import zstandard

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CACHE = Path(os.environ.get("ANOTASIYOLO_CACHE", Path.home() / ".cache" / "anotasiyolo-installer"))
VERSION = (ROOT / "backend/app/__init__.py").read_text().split('"')[1]
PYTHON = "3.13"
MAC_MINIMUM = "14.0"
# OpenCV 5.1 hanya untuk macOS 15 ke atas; 5.0 masih mendukung macOS 14.
TARGETS = {
    "win-64": {"tag": "win_amd64", "opencv": "5.1.0.95"},
    "osx-64": {"tag": "macosx_14_0_x86_64", "opencv": "5.0.0.93", "zig": "x86_64-macos.14.0", "name": "Mac-Intel"},
    "osx-arm64": {"tag": "macosx_14_0_arm64", "opencv": "5.0.0.93", "zig": "aarch64-macos.14.0", "name": "Mac-Apple-Silicon"},
}
UNUSED = ("test", "idlelib", "tkinter", "turtledemo", "ensurepip", "turtle.py", "pydoc_data")


def run(*command, **options):
    print("+", *(str(part) for part in command[:6]), "..." if len(command) > 6 else "", flush=True)
    subprocess.run([str(part) for part in command], check=True, **options)


def fetch(url: str, sha256: str) -> Path:
    path = CACHE / url.rsplit("/", 1)[1]
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=120) as answer:
            path.write_bytes(answer.read())
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha256:
        path.unlink()
        raise SystemExit(f"SHA-256 tidak cocok: {url}")
    return path


def unpack_conda(path: Path, target: Path) -> None:
    with zipfile.ZipFile(path) as package:
        for name in package.namelist():
            if name.endswith(".tar.zst") and name.startswith(("pkg-", "info-")):
                data = zstandard.ZstdDecompressor().stream_reader(package.open(name)).read()
                with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                    if name.startswith("info-"):
                        # Lisensinya wajib ikut dibagikan.
                        for member in archive.getmembers():
                            if member.isfile() and member.name.startswith("info/licenses/"):
                                member.name = f"licenses/{path.name.rsplit('-', 2)[0]}/{member.name[14:]}"
                                archive.extract(member, target, filter="data")
                    else:
                        archive.extractall(target, filter="tar")


def python_tree(platform: str, target: Path) -> Path:
    """Python lengkap dengan pustakanya. Kembalikan folder site-packages."""
    for package in json.loads((HERE / "python.json").read_text())[platform]:
        unpack_conda(fetch(package["url"], package["sha256"]), target)
    windows = platform.startswith("win")
    library = target / ("Lib" if windows else f"lib/python{PYTHON}")
    for name in UNUSED:
        path = library / name
        shutil.rmtree(path) if path.is_dir() else path.unlink(missing_ok=True)
    for pattern in ("include", "share", "etc", "conda-meta", "Tools", "libs", "Scripts", "man", "ssl", "lib/pkgconfig",
                    f"lib/python{PYTHON}/config-*", "Library/include", "Library/lib", "Library/share", "Library/ssl",
                    "Library/cmake", "Library/bin/*.pdb", "Library/bin/openssl.exe", "lib/*.a", "lib/cmake", "*.pdb", "lib/libpython3.dylib"):
        for path in target.glob(pattern):
            shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()
    for pattern in ("_tkinter*", "_test*", "_ctypes_test*", "xxlimited*", "readline*", "_curses*"):
        for path in target.glob(f"{'DLLs' if windows else f'lib/python{PYTHON}/lib-dynload'}/{pattern}"):
            path.unlink()
    for path in target.rglob("__pycache__"):
        shutil.rmtree(path)
    if not windows:
        for path in (target / "bin").iterdir():
            if path.name != f"python{PYTHON}":
                path.unlink()

    site = library / "site-packages"
    site.mkdir(exist_ok=True)
    options = TARGETS[platform]
    run(sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "--no-deps", "--no-compile",
        "--root-user-action", "ignore", "--only-binary=:all:", "--python-version", PYTHON, "--implementation", "cp", "--platform", options["tag"],
        "--target", site, "-r", HERE / "pustaka.txt", f"opencv-python=={options['opencv']}")
    for name in ("bin", "Scripts"):
        shutil.rmtree(site / name, ignore_errors=True)
    for path in [*site.glob("numpy/**/tests"), *site.glob("sqlalchemy/testing")]:
        shutil.rmtree(path, ignore_errors=True)
    # Supaya `-m app...` ditemukan dari folder mana pun, juga dalam mode terisolasi.
    up = "../../.." if windows else "../../../.."
    (site / "anotasiyolo.pth").write_text(f"{up}/backend\n", encoding="utf-8")
    return library


def app_files(target: Path) -> None:
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store")
    shutil.copytree(ROOT / "backend/app", target / "backend/app", ignore=ignore)
    shutil.copytree(ROOT / "backend/migrations", target / "backend/migrations", ignore=ignore)
    shutil.copytree(ROOT / "frontend/dist", target / "frontend/dist", ignore=ignore)
    for name in ("LICENSE", "PIHAK-KETIGA.md"):
        shutil.copy(ROOT / name, target / "backend" / name)


def compile_all(*folders: Path) -> None:
    """Folder aplikasi tidak boleh ditulisi saat berjalan, jadi .pyc dibuat sekarang."""
    if sys.version_info[:2] != (3, 13):
        raise SystemExit("Jalankan dengan Python 3.13, versi yang sama dengan isi paket")
    # Kode 1 berarti ada file contoh yang memang bukan Python sah.
    subprocess.run([sys.executable, "-m", "compileall", "-q", "-j", "0", "--invalidation-mode", "unchecked-hash",
                    *map(str, folders)], check=False, stdout=subprocess.DEVNULL)


def build_windows(work: Path, output: Path) -> Path:
    library = python_tree("win-64", work / "python")
    app_files(work)
    shutil.copy(HERE / "ikon.ico", work / "ikon.ico")
    compile_all(library, work / "backend")
    size = sum(path.stat().st_size for path in work.rglob("*") if path.is_file()) // 1024
    result = output / f"AnotasiYOLO-{VERSION}-Windows.exe"
    run("makensis", "-V2", "-INPUTCHARSET", "UTF8", f"-DVERSI={VERSION}", f"-DSUMBER={work}", f"-DHASIL={result}",
        f"-DUKURAN={size}", HERE / "windows.nsi")
    return result


def sign(bundle: Path) -> None:
    if sys.platform != "darwin":
        run(os.environ.get("RCODESIGN", "rcodesign"), "sign", bundle, stdout=subprocess.DEVNULL)
        return
    binaries = [path for path in (bundle / "Contents/Resources").rglob("*")
                if path.is_file() and not path.is_symlink()
                and path.open("rb").read(4) in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")]
    for path in [*binaries, bundle]:
        subprocess.run(["codesign", "--force", "--sign", "-", str(path)], check=True, stderr=subprocess.DEVNULL)
    run("codesign", "--verify", "--strict", "--deep", bundle)


def build_mac(platform: str, work: Path, output: Path) -> Path:
    bundle = work / "AnotasiYOLO.app"
    resources = bundle / "Contents/Resources"
    (bundle / "Contents/MacOS").mkdir(parents=True)
    library = python_tree(platform, resources / "python")
    app_files(resources)
    shutil.copy(HERE / "ikon.icns", resources / "ikon.icns")
    compile_all(library, resources / "backend")
    (bundle / "Contents/Info.plist").write_bytes(plistlib.dumps({
        "CFBundleName": "AnotasiYOLO", "CFBundleDisplayName": "AnotasiYOLO",
        "CFBundleIdentifier": "local.anotasiyolo", "CFBundleExecutable": "AnotasiYOLO",
        "CFBundleIconFile": "ikon", "CFBundlePackageType": "APPL", "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleShortVersionString": VERSION, "CFBundleVersion": VERSION,
        "LSMinimumSystemVersion": MAC_MINIMUM, "NSHighResolutionCapable": True,
        # Tampilannya di browser, jadi tidak perlu ikon yang tertinggal di Dock.
        "LSUIElement": True,
    }))
    options = TARGETS[platform]
    run(sys.executable, "-m", "ziglang", "cc", "-target", options["zig"], "-Os", "-s", "-Wall", "-Werror",
        "-o", bundle / "Contents/MacOS/AnotasiYOLO", HERE / "mac.c")
    # Ad hoc: menjaga keutuhan isi, tetapi bukan pengganti sertifikat Apple Developer.
    sign(bundle)
    result = output / f"AnotasiYOLO-{VERSION}-{options['name']}.zip"
    result.unlink(missing_ok=True)
    run("zip", "-qry", "-9", result, bundle.name, cwd=work)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("platform", nargs="+", choices=TARGETS)
    parser.add_argument("--keluar", type=Path, required=True)
    parser.add_argument("--kerja", type=Path, required=True, help="folder kerja; isinya dihapus dulu")
    options = parser.parse_args()
    if not (ROOT / "frontend/dist/index.html").is_file():
        raise SystemExit("frontend/dist belum dibangun")
    options.keluar.mkdir(parents=True, exist_ok=True)
    for platform in options.platform:
        work = options.kerja.resolve() / platform
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        build = build_windows if platform == "win-64" else lambda *paths, p=platform: build_mac(p, *paths)
        result = build(work, options.keluar.resolve())
        print(f"{result}  {result.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
