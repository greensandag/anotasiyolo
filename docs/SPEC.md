# Spesifikasi AnotasiYOLO

Aplikasi web lokal untuk menganotasi gambar dan video dengan format label Ultralytics untuk YOLO26. Alurnya: impor → anotasi → versi dataset → ekspor.

Format diperiksa pada 24 Desember 2026 terhadap docs.ultralytics.com dan kode paket `ultralytics` 8.4.254. YOLO26 tidak memiliki format label khusus; formatnya sama dengan model Ultralytics lain.

## 1. Aturan umum

- Pengguna: satu peneliti di komputer sendiri. Tanpa akun. Untuk server, tersedia satu kata sandi (`ANOTASIYOLO_HOSTS`, `ANOTASIYOLO_PASSWORD`).
- Secara bawaan data tidak keluar dari komputer; server hanya mendengarkan di 127.0.0.1. Font, skrip, dan aset tidak diambil dari internet.
- Bahasa antarmuka: Indonesia. Berjalan di Windows dan Linux. GPU opsional.
- Desain dan identitas sendiri; tidak meniru merek Roboflow.
- Tidak boleh ada tombol kosong, data palsu, atau fitur setengah jadi.
- Di luar cakupan: multi-pengguna, training di dalam aplikasi, dan format selain YOLO.

## 2. Teknologi

| Bagian | Pilihan | Dipasang pada |
|---|---|---|
| Backend | Python 3.11+, FastAPI, SQLModel, Alembic, SQLite | Tahap 0 |
| Frontend | React, TypeScript, Vite, Tailwind, Zustand | Tahap 0 |
| Kanvas | react-konva | Tahap 1 |
| Pemeriksaan ekspor, model | `ultralytics` (opsional, `python run.py setup-ai`) | Tahap 1 |
| Video | PyAV (sudah membawa pustaka FFmpeg), OpenCV untuk pelacakan | Tahap 3 |
| Tes | pytest, Vitest, Playwright | Tahap 0 |

Saat `ultralytics` dipakai, setel `YOLO_AUTOINSTALL=false` dan matikan pengiriman statistik (`settings.update({"sync": False})`).

## 3. Task

Setiap proyek memiliki tepat satu task.

| Task | Alat | Bobot terkecil |
|---|---|---|
| detect | bounding box | `yolo26n.pt` |
| segment | poligon, brush | `yolo26n-seg.pt` |
| semantic | poligon | `yolo26n-sem.pt` |
| pose | box dan keypoint | `yolo26n-pose.pt` |
| obb | kotak berotasi | `yolo26n-obb.pt` |
| classify | label per gambar | `yolo26n-cls.pt` |

## 4. Format label

Satu `.txt` per gambar dengan nama dasar yang sama, satu objek per baris, UTF-8. Indeks kelas mulai dari 0 dan berurutan. Koordinat dinormalisasi 0–1 terhadap lebar dan tinggi gambar, ditulis 6 desimal.

| Task | Isi baris |
|---|---|
| detect | `<class> <x_center> <y_center> <width> <height>` |
| segment, semantic | `<class> <x1> <y1> ... <xn> <yn>` (minimal 3 titik) |
| obb | `<class> <x1> <y1> <x2> <y2> <x3> <y3> <x4> <y4>` |
| pose | `<class> <x_center> <y_center> <width> <height> <px1> <py1> <v1> ... <pxn> <pyn> <vn>` |
| classify | tanpa `.txt` |

Visibilitas pose: 0 tidak dilabeli, 1 tertutup, 2 terlihat.

Ultralytics menolak satu file yang mencampur baris box dan baris poligon, serta membuang baris yang persis sama. Ekspor harus mencegah keduanya.

## 5. Struktur ekspor

```
dataset/
├── data.yaml
├── images/{train,val,test}/
└── labels/{train,val,test}/
```

```yaml
train: images/train
val: images/val
test: images/test   # hanya jika split test berisi gambar
names:
  0: bangunan
  1: jalan
```

**Jangan menulis kunci `path`.** Tanpa `path`, Ultralytics memakai folder tempat `data.yaml` berada, sehingga dataset bisa dipindah. `path: .` terlihat setara, tetapi dibaca relatif terhadap folder tempat perintah `yolo` dijalankan. Sumber: `check_det_dataset` di `ultralytics/data/utils.py`.

Tambahan per task:

- **pose**: `kpt_shape: [N, 3]` dan `flip_idx`.
- **semantic**: jangan membuat folder `masks/` atau kunci `masks_dir`; keduanya mengaktifkan mode mask PNG. Jangan menambahkan kelas `background` pada dataset multikelas; Ultralytics menambahkannya sendiri.
- **segment**: satu baris adalah satu objek. Objek terpecah atau berlubang digabung menjadi satu poligon dengan jembatan tipis.
- **classify**: `train/<nama_kelas>/gambar.jpg`, begitu juga `val` dan `test`. Tanpa `data.yaml`.

## 6. Aturan data

- Koordinat disimpan dalam piksel gambar asli. Normalisasi hanya saat ekspor.
- Orientasi EXIF diterapkan saat impor. Lebar dan tinggi yang disimpan adalah ukuran sesudah orientasi.
- Koordinat dipotong ke batas gambar. Objek dengan luas nol ditolak.
- Gambar "tanpa objek" diekspor dengan `.txt` kosong. Ultralytics tidak mewajibkan file ini, tetapi file kosong membedakannya dari label yang hilang.
- Hanya gambar berstatus "selesai" dan "tanpa objek" yang diekspor. "Belum", "dikerjakan", dan "perlu ditinjau" tidak ikut, supaya label setengah jadi tidak masuk ke data training.
- Semua frame dari satu video berada di split yang sama.
- Hasil AI yang belum diterima tidak diekspor.

## 7. Impor dan ekspor (Tahap 1)

- Gambar berorientasi EXIF disimpan ulang dengan piksel yang sudah diputar (JPEG kualitas 95). Gambar lain disimpan byte demi byte.
- Duplikat dikenali dari hash isi file asli, per proyek.
- Kelas dari dataset YOLO dicocokkan lewat nama. Kelas yang belum ada ditambahkan di akhir.
- Impor dataset tidak menimpa gambar yang sudah dikerjakan.
- Status hasil impor: semua baris sah → "selesai"; ada baris bermasalah → "perlu ditinjau"; file kosong → "tanpa objek"; tidak ada file label → "belum".
- Split asal dataset disimpan, sehingga split resmi sebuah benchmark bisa dipertahankan saat ekspor.
- Split acak ditentukan oleh seed dan hash isi gambar, bukan urutan impor.
- Hasil ekspor dibaca ulang dari disk dan diperiksa. Jika ada kesalahan, tidak ada file yang ditinggalkan. Folder yang sudah berisi tidak pernah ditimpa.

## 8. Video (Tahap 3)

- Frame diambil menurut waktu di dalam video, bukan nomor frame, sehingga video dengan frame rate tidak tetap tetap benar. Metadata putaran diterapkan.
- Video HDR (HLG dan PQ, bawaan iPhone dan banyak ponsel baru) dikonversi ke warna biasa di `backend/app/hdr.py`. Pembaca video OpenCV tidak dipakai karena memotong bagian terang pada video seperti ini.
- Setiap frame menjadi gambar biasa bernama `<video>_<nomor_frame>.jpg` (JPEG kualitas 95). Nomor track tidak ditulis ke `.txt`.
- Pengguna hanya menentukan keyframe. Box di antaranya diinterpolasi linear menurut waktu dan disimpan sebagai anotasi biasa.
- Frame yang isinya berubah karena keyframe lain diubah kembali berstatus "perlu ditinjau" jika sebelumnya sudah selesai.
- Satu track memiliki satu kelas. Mengganti kelas di satu frame berlaku untuk seluruh track.
- Track yang belum diakhiri tampil sebagai garis putus-putus di frame berikutnya dan tidak pernah diteruskan tanpa persetujuan pengguna.
- "Ikuti otomatis" memakai aliran optik pada isi box dan sekelilingnya, lalu memilih yang paling cocok. Isi box tepat untuk hama yang bergerak; sekelilingnya tepat untuk lubang, yang isinya hanya latar. Tidak memakai model, karena model bawaan YOLO26 tidak mengenal objek seperti hama. Hasilnya selalu "perlu ditinjau". Pelacakan dengan model (ByteTrack/BoT-SORT) masuk Tahap 4, memakai bobot hasil training pengguna.
- Split mengikuti sumber: semua frame satu video, dan semua gambar atau video dalam satu kelompok, berada di split yang sama. Ekspor ditolak jika hanya ada satu sumber, atau jika split asal memecah sebuah kelompok.
- **Pemilih frame** (`backend/app/picker.py`): calon tiap 0,1 detik diperkecil ke lebar 96 piksel, lalu dibandingkan dengan korelasi yang tahan geseran. Frame ditambahkan satu per satu, selalu yang paling berbeda dan berjauhan waktu, sampai jumlahnya cukup atau semua sisanya mirip >= 0,6 dengan yang sudah ada. Frame kabur atau gelap tidak dihindari. Pada tiga video contoh (10 frame), kemiripan tertinggi turun dari 0,79 / 0,47 / 0,50 pada jarak tetap menjadi 0,54 / 0,38 / 0,33, dan rata-rata blur berubah paling banyak 0,02 dari seluruh video.
- **Catatan lapangan** disimpan di `video.notes` (`VideoNotes` di guide.py). Dua video bernama sama mendapat akhiran "(2)" di kolom `sumber`.
- Pekerjaan latar belakang disimpan di memori. Hasilnya ditulis di akhir dalam satu transaksi, jadi pekerjaan yang terputus tidak meninggalkan sisa.

## 9. Kondisi gambar dan tile

- **Kecerahan**: rata-rata nilai abu-abu, 0-255. **Blur**: ukuran Crete dkk. (2007), 0 tajam sampai 1 kabur, dihitung di `backend/app/quality.py`. Varians Laplacian tidak dipakai karena menganggap gambar gelap sebagai gambar kabur.
- Kondisi: terang/gelap x tajam/kabur, menurut dua batas milik proyek (bawaan: gelap < 90, kabur > 0,55). Untuk box, cahaya dinilai dari gambarnya dan blur dari box beserta sekelilingnya.
- Pada ekspor dengan tile, setiap tile dinilai sendiri, sehingga blur yang tidak merata dalam satu gambar tetap terpisah.
- Tile menutupi seluruh gambar tanpa bantalan. Objek yang terlihat kurang dari batas tidak dilabeli. Objek yang tidak lebih besar dari tumpang tindihnya selalu utuh di salah satu tile.
- Tile kosong hanya dikurangi di train. Val dan test selalu lengkap.
- Ekspor menyertakan `data-<kondisi>.yaml`, `<split>-<kondisi>.txt`, `kualitas_gambar.csv`, `kualitas_box.csv`, dan `evaluasi_per_kondisi.py`.
- mAP pada tile bukan mAP pada gambar utuh. `evaluasi_gambar_utuh.py` menghitung yang kedua dari `gambar_utuh.json` (label dan letak tile setiap gambar val, test, dan ketahanan).
- **Penggabungan tile**: dua kotak sekelas dari tile berbeda dianggap satu objek bila IoU-nya di daerah yang dilihat kedua tile >= 0,5, atau bila kotak yang terpotong tepi tile separuhnya ada di kotak tetangganya. Kotak yang utuh menang; bila semuanya terpotong, potongannya disatukan. Kotak dari tile yang sama tidak pernah digabung. Pasangan paling yakin diproses lebih dulu.
- Pencocokan dan rumus AP diambil dari Ultralytics yang terpasang. Jumlah kotak dibatasi 300 per tile, tanpa batas per gambar. Kondisinya dinilai dari gambar utuh, bukan per tile.
- Diperiksa dengan model yang dilatih pada data buatan: tanpa tile, mAP50-95 0,973 (Ultralytics) dan 0,973 (skrip ini); dengan tile, 178 dari 178 objek ditemukan sekali dan 1 salah. Belum diperiksa dengan model kerusakan daun sungguhan.

## 10. Mutu label

- **Area abaikan** adalah kotak tetap: satu daftar per video, atau per foto. Ditutup warna abu-abu 114 saat ekspor dan dikeluarkan dari pengukuran kondisi. Objek yang separuh luasnya di dalam area tidak diekspor. Tile yang lebih dari 80% tertutup dibuang dari semua split.
- **Ragu** adalah tanda pada box. Areanya ditutup abu-abu dan tidak dilabeli, tetapi tidak menutupi objek lain yang pasti. Interpolasi hanya ragu jika kedua keyframe-nya ragu.
- Potongan objek yang terlalu sedikit terlihat di tepi tile juga ditutup, supaya tidak menjadi contoh daun sehat.
- **Mode sisir** membagi gambar menjadi bagian sekitar 3:2. `scan_cells` (tiling.py) dan `scanCells` (geometry.ts) harus menghasilkan bagian yang sama. Di antarmuka, kata "petak" hanya dipakai untuk petak tanaman.
- **Uji konsistensi** mengambil sampel acak dari setiap kondisi dan menyalin label pertamanya saat uji dibuat. API tidak mengirim label pertama sebelum gambar itu selesai dilabeli ulang.
- Dua box cocok jika IoU >= 0,5, dipasangkan satu lawan satu tanpa melihat kelas. F1 = 2 x cocok / (2 x cocok + hanya satu pihak). Selang kepercayaan dari bootstrap per gambar. Kappa dihitung dari kelas pasangan yang cocok. Objek ragu tidak dihitung.

## 11. Pedoman dan rencana petak

- Pedoman jagung ada di `backend/app/guide.py` (kelas, batas, target) dan `frontend/src/guide/` (teks dan gambar untuk pelabel). Menerapkannya hanya menambahkan yang belum ada.
- **Batas kecil**: kotak dengan sisi pendek di bawah `min_side` ditandai ragu saat digambar, saat dikecilkan melewati batas, saat diinterpolasi, dan saat diikuti otomatis. Kotak kecil yang dijadikan pasti oleh pengguna tidak ditandai lagi. Hasil impor dataset tidak ditandai; tab Petak menawarkannya.
- **Petak** adalah `split_group`. Pola `L<angka>_P<angka>` di nama file dibaca saat impor dan ditulis seragam (`l1_p3` menjadi `L1_P03`), supaya dua ejaan tidak memecah satu petak.
- **Split menurut petak** (`split_mode: plan`) memakai `project.splits`. Ekspor ditolak jika ada gambar siap ekspor yang petaknya belum dibagi.
- Setelah dikunci, split petak yang sudah ditentukan tidak bisa diubah, dan isinya tidak bisa dipindah ke petak lain. Petak baru boleh ditambahkan.
- **Uji ketahanan** (`video.robustness`) diekspor ke `images/ketahanan`, di luar ketiga split. Ditolak jika petaknya dipakai train atau val. Pada pembagian lain, videonya tidak ikut.
- Daftar kesiapan hanya mengingatkan dan tidak menghalangi ekspor. Angkanya (15 petak, 3 lahan, 10/2/3, 300 kotak, F1 0,8, IoU 0,7, kappa 0,6) adalah target awal, bukan standar baku.

## 12. Usulan posisi dan titik mirip lubang

Keduanya di `backend/app/assist.py`, dan hanya usulan. Tidak ada yang menjadi label tanpa tindakan pengguna.

- **Usulan posisi** (`/images/{id}/carry`): kotak di frame tepat sebelumnya diikuti lewat semua frame asli video dengan aliran optik pada titik-titik di daun. Tanah tidak dipakai, karena di video contoh tanahnya hampir diam sementara daun bergeser sampai 500 piksel per 0,8 detik. Mencocokkan dua frame secara langsung (SIFT) sudah dicoba dan mengikuti tanahnya, bukan daunnya.
- Khusus kelas `lubang`, hasilnya dirapatkan ke titik mirip lubang terdekat. Dua kotak tidak boleh menempel ke titik yang sama.
- Diperiksa pada satu video drone senja dengan 13 pasangan lubang yang bisa dipastikan: 9 berjarak <= 27 piksel (5 di antaranya <= 4 piksel), 1 salah tempat, 3 tidak ketemu. Belum diperiksa pada video lain.
- Objek tidak lagi diusulkan jika ada frame selesai di antaranya yang tidak memuatnya.
- **Titik mirip lubang** (`/images/{id}/spots`): bintik gelap atau kurang hijau yang dikelilingi daun dari segala arah. Paling banyak 6 per gambar. Pengingat saat menyelesaikan gambar hanya memakai skor >= 0,6. Tidak ditampilkan saat uji label.
- Keduanya memperkirakan, jadi mode sisir tetap diperlukan.

## 13. Cadangan

- Paket ZIP berisi `keterangan.json`, salinan database, dan `projects/`. Video asli hanya ikut bila diminta, kecuali yang belum diekstrak.
- Paket diperiksa dulu (isi, alamat file, kesehatan database, versi skema) sebelum menyentuh data. Data lama dipindahkan, bukan dihapus. Jika penggantian gagal, data lama dikembalikan.
- Database disalin sekali sehari saat aplikasi dibuka; 7 salinan terakhir disimpan.

## 14. Tahap

| Tahap | Isi |
|---|---|
| 0 | Spesifikasi dan fondasi |
| 1 | Proyek, impor gambar, editor bounding box, ekspor detect |
| 2 | segment, semantic, obb, pose, classify |
| 3 | Video: ekstraksi, timeline, interpolasi, tracking |
| 4 | Auto-label dan smart polygon |
| 5 | Versi dataset, statistik, praproses, augmentasi |
| 6 | Opsional: pasangan citra bi-temporal |
