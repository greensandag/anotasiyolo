# Database

SQLite di `data/anotasiyolo.db`. Sumber kebenaran skema: `backend/app/models.py`.

```mermaid
erDiagram
    project ||--o{ label_class : memiliki
    project ||--o{ image : memiliki
    project ||--o{ video : memiliki
    video ||--o{ image : "frame"
    image ||--o{ annotation : memiliki
    label_class ||--o{ annotation : dipakai
```

## Tabel saat ini

**project**: `name` (unik), `task` (salah satu dari enam task), `dark_below` dan `blur_above` (batas kondisi), `guide` (pedoman yang dipakai, `jagung` atau kosong), `min_side` (sisi pendek minimal kotak pasti, 0 berarti tanpa batas), `splits` (JSON, misalnya `{"L1_P03": "test"}`), `splits_locked`.

**label_class**: `name` (unik per proyek), `color`, `position`, `description` (batas kelas). `position` menentukan indeks kelas di file label dan harus berurutan mulai dari 0. Aplikasi yang menjaga urutannya saat kelas diubah.

**image**: `file_name` (nama asli), `stored_path` (relatif terhadap folder data), `sha256` (unik per proyek, untuk mendeteksi duplikat), `width`, `height`, `status`, `version` (naik setiap penyimpanan; penyimpanan dengan versi lama ditolak), `source_split` (split dari dataset yang diimpor), `split_group` (kelompok foto), `brightness` dan `blur` (kosong untuk gambar sebelum versi 0.4). Khusus frame video: `video_id`, `frame_number`, `timestamp_ms`; `sha256`-nya dihitung dari hash video dan nomor frame, karena dua frame bisa identik.

**video**: `file_name`, `stored_path`, `sha256` (unik per proyek), `width`, `height`, `duration_ms`, `source_fps`, `frame_bytes` (perkiraan ukuran satu frame), `sample_fps` (kosong jika belum diekstrak), `split_group` (petak), `robustness` (uji ketahanan), `notes` (catatan lapangan, JSON), `picked` (frame dipilih otomatis).

| status | Arti | Diekspor |
|---|---|---|
| `unannotated` | belum disentuh | tidak |
| `in_progress` | sedang dikerjakan | tidak |
| `needs_review` | perlu ditinjau | tidak |
| `done` | selesai | ya |
| `no_objects` | tanpa objek | ya, `.txt` kosong |

**annotation**: `image_id`, `class_id`, `geometry` (JSON, koordinat piksel). Khusus frame video: `track` (nomor objek), `is_keyframe` (salah berarti hasil interpolasi), `ends` (objek hilang setelah keyframe ini). Bentuk JSON yang direncanakan:

| Task | geometry |
|---|---|
| detect | `{"x", "y", "w", "h"}`, x dan y sudut kiri atas |
| segment, semantic | `{"points": [[x, y], ...]}` |
| obb | `{"cx", "cy", "w", "h", "angle"}`, derajat |
| pose | `{"x", "y", "w", "h", "keypoints": [[x, y, v], ...]}` |
| classify | `{}` |

Kolom mutu label: `video.ignore_areas` dan `image.ignore_areas` (daftar `[x, y, w, h]`), `image.scan` (`{size, done}`), `annotation.uncertain`.

**relabel**: satu gambar dalam uji konsistensi. `round`, `annotator`, `original` (salinan label pertama), `boxes` (label kedua), `version`, `status`. Di antarmuka, gambarnya memakai ID negatif.

## Penghapusan

- Menghapus gambar ikut menghapus anotasinya.
- Kelas yang masih dipakai anotasi tidak bisa dihapus. Aplikasi harus meminta pengguna memindahkan atau menghapus anotasinya dulu.
- Akibatnya, saat menghapus proyek, hapus gambarnya lebih dulu, lalu proyeknya.

## Rencana tabel berikutnya

Dibuat lewat migrasi pada tahap masing-masing, supaya tidak ada tabel kosong yang belum dipakai.

| Tahap | Perubahan |
|---|---|
| 2 | template keypoint pada `project` |
| 4 | `annotation.source`, `confidence`, `model_name`, `accepted` |
| 5 | `dataset_version` dan isinya |

## Mengubah skema

1. Ubah `backend/app/models.py`.
2. Dari folder `backend`, jalankan `.venv/bin/python make_migration.py "pesan"` (Windows: `.venv\Scripts\python`).
3. Baca file baru di `migrations/versions/`. Alembic tidak mendeteksi perubahan CHECK, jadi tulis sendiri. Untuk menambah kolom berelasi, pakai `ALTER TABLE` langsung seperti di `0003`; mode batch menghilangkan CHECK.
4. Jalankan `python run.py test`. Satu tes memastikan migrasi sama dengan model.

Migrasi berjalan otomatis saat aplikasi dibuka. Database yang sudah berisi dicadangkan dulu menjadi file `.bak` di folder data.
