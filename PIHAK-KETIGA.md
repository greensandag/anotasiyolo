# Perangkat lunak pihak ketiga

Installer AnotasiYOLO memuat perangkat lunak berikut tanpa perubahan. Teks lisensinya ikut di dalam paket: folder `python/licenses` untuk Python dan pustaka sistemnya, dan folder `*.dist-info` di `site-packages` untuk pustaka Python.

| Komponen | Lisensi | Sumber |
|---|---|---|
| Python | PSF | https://github.com/python/cpython |
| OpenSSL, SQLite, libffi, xz, bzip2, zlib, expat, mpdecimal | Apache-2.0, domain publik, MIT, 0BSD, BSD | lewat https://conda-forge.org |
| PyAV | BSD-3-Clause | https://github.com/PyAV-Org/PyAV |
| FFmpeg, di dalam PyAV | LGPL-3.0 atau lebih baru | https://github.com/PyAV-Org/pyav-ffmpeg |
| x264 dan x265, di dalam PyAV | GPL-2.0 atau lebih baru | https://code.videolan.org/videolan/x264, https://bitbucket.org/multicoreware/x265_git |
| Codec lain di dalam PyAV (dav1d, SVT-AV1, libvpx, Opus, LAME, dan lainnya) | BSD, LGPL, atau lisensinya masing-masing | https://github.com/PyAV-Org/pyav-ffmpeg |
| OpenCV, opencv-python | Apache-2.0, MIT | https://github.com/opencv/opencv-python |
| NumPy | BSD-3-Clause | https://github.com/numpy/numpy |
| Pillow | MIT-CMU | https://github.com/python-pillow/Pillow |
| FastAPI, Starlette, Uvicorn, Pydantic, SQLModel, SQLAlchemy, Alembic, dan lainnya | MIT atau BSD | `installer/pustaka.txt` |
| React, Konva, Zustand, dan lainnya | MIT | `frontend/package-lock.json` |

FFmpeg dan OpenCV disertakan sebagai file pustaka terpisah, sehingga bisa diganti dengan versi lain.

Kode AnotasiYOLO sendiri berlisensi MIT. Karena x264 dan x265 ikut di dalamnya, **installer secara keseluruhan** harus dibagikan ulang menurut ketentuan GPL. Kode sumber dan resep perakitannya ada di tautan di atas dan di folder `installer/`.

Ultralytics tidak disertakan. Pustaka itu berlisensi AGPL-3.0 dan hanya dipakai bila Anda memasangnya sendiri, atau saat menjalankan skrip evaluasi di dalam dataset hasil ekspor.
