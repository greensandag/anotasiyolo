#!/usr/bin/env python3
"""Periksa zip aplikasi macOS tanpa Mac: arsitektur, macOS minimum, tanda tangan, dan pustaka yang hilang.

  python3 installer/periksa_mac.py AnotasiYOLO-x.y.z-Mac-Intel.zip

Butuh `lief`. Ini tidak menggantikan mencobanya di Mac.
"""

import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path

import lief

MAGIC = (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")


def check(archive: str) -> list[str]:
    problems = []
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run(["unzip", "-q", archive, "-d", folder], check=True)
        app = Path(folder) / "AnotasiYOLO.app"
        info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
        minimum = tuple(map(int, info["LSMinimumSystemVersion"].split(".")))
        main = app / "Contents/MacOS" / info["CFBundleExecutable"]
        python = app / "Contents/Resources/python/bin/python3.13"
        for path in (main, python):
            if not path.stat().st_mode & 0o111:
                problems.append(f"tidak bisa dijalankan: {path.name}")
        if not (app / "Contents/_CodeSignature/CodeResources").is_file():
            problems.append("bundel tidak bertanda tangan")
        # lief membebaskan isi file begitu objek induknya hilang, jadi induknya selalu disimpan.
        entry, host = lief.MachO.parse(str(main)), lief.MachO.parse(str(python))
        wanted = entry.at(0).header.cpu_type
        host_rpaths = [rpath.path for rpath in host.at(0).rpaths]
        count = 0
        for path in app.rglob("*"):
            if path.is_symlink() or not path.is_file() or path.open("rb").read(4) not in MAGIC:
                continue
            count += 1
            name = path.relative_to(app / "Contents")
            parsed = lief.MachO.parse(str(path))
            found = [parsed.at(i) for i in range(parsed.size) if parsed.at(i).header.cpu_type == wanted]
            if not found:
                problems.append(f"arsitektur salah: {name}")
                continue
            binary = found[0]
            if not binary.has_code_signature:
                problems.append(f"tanpa tanda tangan: {name}")
            version = (binary.build_version.minos if binary.has_build_version
                       else binary.version_min.version if binary.has_version_min else [0])
            if tuple(version)[:2] > minimum:
                problems.append(f"butuh macOS {version}: {name}")
            # @executable_path menunjuk ke Python, bukan ke titik masuk bundel.
            place = {"@loader_path": path.parent, "@executable_path": python.parent}

            def expand(text, place=place):
                for key, value in place.items():
                    if text.startswith(key):
                        return Path(str(value) + text[len(key):])
                return Path(text)

            # Pustaka juga mewarisi rpath milik Python yang memuatnya.
            search = [expand(r.path) for r in binary.rpaths] + [
                Path(r.replace("@loader_path", str(python.parent)).replace("@executable_path", str(python.parent)))
                for r in host_rpaths]
            for library in binary.libraries:
                text = library.name
                if library.command == lief.MachO.LoadCommand.TYPE.ID_DYLIB or text.startswith(("/usr/lib/", "/System/")):
                    continue
                options = [base / text[7:] for base in search] if text.startswith("@rpath/") else [expand(text)]
                if not any(option.exists() and folder in str(option.resolve()) for option in options):
                    if library.command != lief.MachO.LoadCommand.TYPE.LOAD_WEAK_DYLIB:
                        problems.append(f"{name} membutuhkan {text}")
        print(f"{Path(archive).name}: {count} biner diperiksa, macOS minimum {info['LSMinimumSystemVersion']}")
    return problems


if __name__ == "__main__":
    failures = [line for archive in sys.argv[1:] for line in check(archive)]
    print("\n".join(failures) or "Tidak ada masalah")
    sys.exit(bool(failures))
