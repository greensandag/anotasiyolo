# AnotasiYOLO

Baca `docs/SPEC.md` sebelum mengerjakan apa pun. Untuk perubahan skema, baca juga `docs/DATABASE.md`.

## Perintah

- `python run.py`: pasang kebutuhan, bangun, jalankan di http://127.0.0.1:8000
- `python run.py dev`: muat ulang otomatis di http://127.0.0.1:5173
- `python run.py test`: pytest, typecheck, Vitest
- `python run.py test --e2e`: ditambah Playwright
- `python run.py setup-ai`: pasang Ultralytics (opsional)
- `ANOTASIYOLO_WEIGHTS=/lokasi/yolo26n.pt python run.py test`: ikut menjalankan training 1 epoch (butuh setup-ai)

## Susunan

- `run.py`: peluncur, hanya pustaka standar
- `backend/app/`: `main.py` (API), `models.py` (tabel), `db.py` (koneksi, migrasi), `config.py` (lokasi file)
- `backend/app/api.py` (endpoint), `images.py` (baca dan simpan gambar), `yolo.py` (format label), `importer.py`, `exporter.py`, `videos.py` (baca dan ekstrak), `hdr.py` (warna), `tracks.py` (keyframe, interpolasi), `tracking.py` (aliran optik), `jobs.py`, `quality.py` (kecerahan, blur), `tiling.py`, `agreement.py` (uji konsistensi), `assist.py` (usulan posisi, titik mirip lubang), `backup.py` (cadangan), `guide.py` (pedoman jagung, petak, kesiapan data), `picker.py` (pemilih frame), `evaluasi_per_kondisi.py` dan `evaluasi_gambar_utuh.py` (disalin ke setiap ekspor; jangan mengimpor dari `app`)
- `backend/migrations/versions/`: riwayat skema
- `backend/app/peluncur.py`: titik masuk versi terpasang. `installer/`: perakit paket Windows dan macOS, versi pustakanya, dan `periksa_mac.py`
- `frontend/src/pages/`: daftar proyek, galeri, kelas, ekspor, status
- `frontend/src/editor/`: `store.ts` (data, undo, autosave), `draft.ts` (cadangan di browser), `Canvas.tsx` (Konva), `Editor.tsx` (tata letak, pintasan), `TimelinePanel.tsx`, `TrackPanel.tsx`
- `frontend/src/guide/`: isi pedoman pelabelan dan gambarnya
- `frontend/src/index.css`: warna tema
- `data/`: data pengguna, tidak masuk Git. Jangan pernah dihapus atau dipakai untuk tes.

## Aturan kerja

- Kerjakan satu tahap saja, lalu berhenti dan laporkan hasil tes apa adanya.
- Teks antarmuka berbahasa Indonesia. Nama di kode berbahasa Inggris.
- Endpoint baru memakai awalan `/api`.
- Tes memakai folder data sementara lewat `Settings(data_dir=...)` atau `ANOTASIYOLO_DATA_DIR`.
- Jangan menulis `path` di `data.yaml` (alasannya di SPEC bagian 5).

## Hal yang mudah rusak

- `settle_status` (api.py) dan `settleStatus` (geometry.ts) harus tetap sama.
- Setiap perubahan anotasi di editor lewat `commit()` di store, supaya undo, draf, dan autosave ikut berjalan.
- Zoom dan geser tampilan mengubah Konva langsung, bukan state React. Ini yang menjaga 500 box tetap lancar.
- Validator `validate_export` sengaja terpisah dari kode penulis label. Jangan digabung.

- Box hasil interpolasi tidak pernah diedit langsung di server; `rebuild()` di tracks.py menghitungnya ulang dari keyframe.
- Paket OpenCV harus `opencv-python`, sama dengan Ultralytics. Varian headless akan saling menimpa.
- Pelacakan disetel dengan satu video ladang jagung asli (iPhone, HDR, kamera berjalan). Setiap perubahan harus diuji untuk lubang daun dan untuk objek yang bergerak sendiri; memperbaiki satu mudah merusak yang lain.

- Pencarian ulang dengan pencocokan template pernah dicoba untuk daun yang tertiup baling-baling drone, lalu dibatalkan: hanya menambah sekitar 0,1 detik, tetapi lebih banyak label salah.

- `VideoNotes` (guide.py) dan `VideoNotes` di api.ts harus sama.
- `merge()` di evaluasi_gambar_utuh.py menentukan angka yang dilaporkan di disertasi. Setelah mengubahnya, bandingkan lagi dengan `YOLO.val()` pada ekspor tanpa tile.

- Target uji label ditulis di dua tempat: `MIN_*` di guide.py dan `TARGETS` di AgreementTab.tsx.
- Setiap jalan yang mengubah `split_group` harus lewat `clean_group()` dan `require_free_group()`.

- Proyek latihan ditandai `guide = 'latihan'`; `/api/practice` mengosongkan proyek itu saja. Letak sasaran di PracticePanel.tsx diukur pada `backend/app/latihan/daun-rusak.jpg`, jadi ubah keduanya bersamaan.
- Gambar tanpa kotak hanya boleh menjadi "tanpa objek" lewat tindakan yang jelas (N atau tombolnya), tidak pernah lewat Enter.

- `Tracker` (tracking.py) menulis label, jadi batasnya ketat. `Carrier` (assist.py) hanya mengusulkan, jadi lebih longgar. Jangan ditukar.
- Endpoint pemulihan mengganti `app.state.engine`; jangan menyimpan engine di variabel modul.

- ID gambar negatif di frontend berarti gambar uji konsistensi. Selalu bentuk alamatnya lewat `resourceOf()`.

## Status

| Tahap | Status |
|---|---|
| 0 Fondasi | selesai |
| 1 Gambar dan bounding box | selesai |
| 2 Task lainnya | ditunda; pengguna memakai bounding box saja |
| 3 Video | selesai |
| 4 Anotasi berbantuan AI | belum |
| 5 Versi dataset dan statistik | sebagian: tile dan kondisi gambar selesai |
| 6 Pasangan bi-temporal (opsional) | belum |

Di luar tahap: pedoman kerusakan daun jagung dan rencana petak (0.6.0), selesai.

Installer dirakit, dipasang, dan dipakai di Windows, Mac Intel, dan Mac Apple Silicon sungguhan oleh `.github/workflows/rilis.yml`. Tes lengkap di Windows baru dijalankan lewat Wine 9 (pakai `WINEDLLOVERRIDES="ucrtbase=n,b"`).
