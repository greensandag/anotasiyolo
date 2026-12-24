# AnotasiYOLO

Aplikasi untuk melabeli gambar dan video dengan bounding box, lalu mengekspornya sebagai dataset [Ultralytics YOLO26](https://docs.ultralytics.com). Berjalan di komputer Anda sendiri: gratis, tanpa akun, dan gambar Anda tidak dikirim ke mana pun.

![Editor AnotasiYOLO dengan kotak pada kerusakan daun jagung](docs/gambar/editor.png)

**[Unduh untuk Windows dan Mac](https://github.com/greensandag/anotasiyolo/releases/latest)** · [Cara memasang](#memasang) · [English](#english)

- Melabeli foto dan video 4K, termasuk mengikuti objek antar frame
- Memilih frame yang saling berbeda, sehingga tidak melabeli gambar yang hampir kembar
- Memotong gambar besar menjadi tile, dan mengukur mAP per tile maupun pada gambar utuh
- Mengelompokkan gambar menurut cahaya dan blur, dengan mAP untuk setiap kondisi
- Uji konsistensi label, area abaikan, tanda ragu, dan pembagian data per lokasi supaya tidak bocor
- Pedoman bawaan untuk kerusakan daun jagung akibat hama

Saat ini hanya deteksi (bounding box). Segmentasi, OBB, pose, dan klasifikasi belum tersedia. Antarmukanya berbahasa Indonesia.

## Memasang

Tidak perlu memasang Python. Buka [halaman rilis](https://github.com/greensandag/anotasiyolo/releases/latest), lalu unduh satu file:

| Komputer | File |
|---|---|
| Windows 10/11, 64-bit | `AnotasiYOLO-<versi>-Windows.exe` |
| Mac dengan chip M1 atau lebih baru | `AnotasiYOLO-<versi>-Mac-Apple-Silicon.zip` |
| Mac dengan prosesor Intel | `AnotasiYOLO-<versi>-Mac-Intel.zip` |

Mac membutuhkan macOS 14 ke atas. Untuk mengetahui jenis chip-nya, buka menu Apple > **About This Mac**.

### Windows

1. Jalankan file `.exe` yang diunduh.
2. Bila muncul "Windows protected your PC", klik **More info**, lalu **Run anyway**.
3. Klik **Instal**. Tidak perlu hak administrator.
4. Buka **AnotasiYOLO** dari Desktop atau menu Start. Aplikasinya tampil di browser.

### Mac

1. Klik dua kali file `.zip`, lalu seret **AnotasiYOLO** ke folder **Applications**.
2. Buka AnotasiYOLO. macOS akan menolak pada percobaan pertama; klik **Done**.
3. Buka **System Settings > Privacy & Security**, gulir ke bawah, lalu klik **Open Anyway**.
4. Buka lagi AnotasiYOLO. Aplikasinya tampil di browser.

Peringatan itu muncul karena aplikasi ini belum memakai sertifikat berbayar dari Microsoft dan Apple. Bila ragu, cocokkan file Anda dengan `SHA256SUMS.txt` di halaman rilis, atau jalankan dari kode sumber.

### Memperbarui, mencadangkan, dan mencopot

- **Memperbarui**: pasang versi baru di atas yang lama. Proyek Anda tetap ada.
- **Mencadangkan**: di aplikasi, buka **Cadangan**, lalu klik **Cadangkan sekarang**.
- **Letak data**: `%LOCALAPPDATA%\AnotasiYOLO Data` di Windows, `~/Library/Application Support/AnotasiYOLO` di Mac.
- **Mencopot**: lewat **Settings > Apps** di Windows, atau hapus aplikasinya dari folder Applications di Mac. Data di atas tidak ikut terhapus.

### Bila tidak terbuka

Lihat `log/server.log` di folder data, lalu [laporkan masalahnya](https://github.com/greensandag/anotasiyolo/issues) beserta isi file itu dan versi sistem Anda.

## Menjalankan dari kode sumber

Untuk Linux, atau untuk mengembangkan aplikasinya.

Pasang dulu:

- [Python](https://www.python.org/downloads/) 3.11 atau lebih baru
- [Node.js](https://nodejs.org) 22.12 atau lebih baru

Lalu:

```
git clone https://github.com/greensandag/anotasiyolo.git
cd anotasiyolo
python run.py
```

Di Linux, perintahnya mungkin `python3 run.py`. Proses pertama membutuhkan internet untuk memasang kebutuhan. Setelah itu browser terbuka di http://127.0.0.1:8000. Tekan Ctrl+C di terminal untuk berhenti.

Di macOS bisa juga klik dua kali `Buka AnotasiYOLO.command`. Jika macOS menolaknya, jalankan perintah di atas dari Terminal.

Jika port 8000 terpakai: `python run.py --port 8010`.

## Memakai

Klik **Mulai latihan** di halaman depan untuk belajar melabeli sekitar 3 menit. Latihannya memakai foto sendiri dan tidak menyentuh proyek Anda. Halaman **Panduan** di dalam aplikasi menjelaskan semua langkah. Kotak di atas halaman proyek menunjukkan langkah berikutnya.

Untuk berhenti, klik **Tutup aplikasi** di kanan atas. Semua perubahan tersimpan otomatis.

1. Buat proyek, lalu impor gambar, folder, ZIP, atau dataset YOLO yang sudah ada.
2. Klik gambar untuk membuka editor. Tambahkan kelas, lalu tarik mouse untuk menggambar box.
3. Tekan Enter untuk menandai selesai, atau N jika gambarnya memang tanpa objek. Tekan ? untuk semua pintasan.
4. Buka tab Ekspor. Hanya gambar "selesai" dan "tanpa objek" yang ikut.

### Pedoman kerusakan daun jagung

Centang pedoman saat membuat proyek. Untuk proyek yang sudah ada, buka tab **Petak** lalu klik "Terapkan pedoman"; kelas dan label yang ada tidak berubah.

- **Kelas**: lubang, tepi_rusak, dan jendela, beserta definisinya. Definisi bisa diubah di tab Kelas dan tampil saat melabeli.
- **Pedoman bergambar**: tekan `G` di editor.
- **Kotak kecil**: sisi pendek di bawah 12 piksel otomatis ditandai ragu. Tekan `U` untuk membatalkan.
- **Nama file**: `L1_P03_20270110_senja_kabur_150cm.mp4` berarti lahan 1, petak 3. Petaknya terisi sendiri saat impor. Kata waktu, tajam/kabur, dan jarak dicocokkan dengan hasil ukur.
- **Tab Petak**: tentukan train, val, atau test untuk setiap petak, lalu kunci sebelum training pertama. Daftar di bawahnya menunjukkan apa yang masih kurang.
- **Uji ketahanan**: di tab Video, centang untuk video dari ketinggian lain. Videonya tidak pernah masuk train, dan diekspor ke `images/ketahanan` dengan `data-ketahanan.yaml`. Rekam dari petak test.

### Video

1. Di tab Video, impor video lalu klik Ekstrak frame. "Frame yang saling berbeda" menghindari frame yang hampir kembar dan berhenti lebih awal bila sisanya mirip. "Dengan jarak tetap" mengambil sejumlah frame per detik. Isi juga **Catatan lapangan** (jarak ke tajuk, kecepatan, shutter, ISO, angin, cuaca); isinya diekspor ke `catatan_video.csv`.
2. Klik Mulai melabeli. Gambar box di frame pertama objek terlihat.
3. Pilih box itu, lalu tekan `T` untuk mengikutinya otomatis. Periksa hasilnya dan geser box yang meleset.
4. Di frame berikutnya, kotak dari frame sebelumnya diusulkan di posisi barunya. Tekan `F` untuk menerima semuanya, lalu geser yang meleset. Atau secara manual: maju beberapa frame (`Shift+D`), geser box bergaris putus-putus ke posisi barunya. Frame di antaranya terisi sendiri.
5. Klik "Hilang di sini" ketika objek tidak terlihat lagi.
6. Putar sampai habis (`P`), lalu tandai semua frame selesai dari tab Video.

Semua frame dari satu video masuk ke split yang sama, jadi dibutuhkan minimal 3 video (atau kelompok) dari sumber berbeda untuk train, val, dan test. Video dan foto dari tanaman atau petak yang sama sebaiknya diberi nama kelompok yang sama.

### Kondisi dan tile

- Tab **Kondisi** menampilkan sebaran kecerahan dan blur, serta membagi gambar menjadi empat kondisi. Tetapkan batasnya sekali, sebelum training pertama. Proyek dari versi lama perlu diukur dulu dengan tombol di tab itu.
- Di tab **Ekspor**, centang "Potong gambar besar" untuk objek kecil di gambar 4K. Latih dengan `imgsz` yang sama dengan ukuran tile.
- Setelah training, jalankan `python evaluasi_gambar_utuh.py --model best.pt --imgsz 640` dari folder dataset untuk mAP pada gambar utuh, keseluruhan dan per kondisi. `hasil_per_gambar.csv` berisi temuan per gambar dan bisa digabung dengan `catatan_video.csv` lewat kolom `sumber`.
- `python evaluasi_per_kondisi.py --model best.pt --imgsz 640` menghitung hal yang sama per tile. Butuh split test yang terisi dan Ultralytics terpasang.
- Pada rekaman drone jarak dekat, angin baling-baling menggoyang daun sehingga "Ikuti otomatis" sering langsung berhenti. Pakai garis putus-putus untuk meneruskan box secara manual.

### Menjaga mutu label

- **Area abaikan (`I`)**: tarik kotak di atas badan drone. Berlaku untuk semua frame video itu. Badan drone bisa naik-turun, jadi putar videonya dulu dan ambil posisi terluasnya. Pakai beberapa kotak supaya bagian yang bersih tidak ikut tertutup.
- **Mode sisir (`X`)**: gambar ditampilkan bagian demi bagian. Labeli semua yang terlihat, lalu tekan Enter. Setelah bagian terakhir, Enter menyelesaikan gambarnya dan lanjut ke gambar berikutnya. Bila belum ada kotak, tekan N untuk menyatakan gambarnya bersih. Shift+Enter kembali ke bagian sebelumnya.
- **Ragu (`U`)**: untuk yang tidak jelas kerusakan atau bukan. Areanya ditutup saat ekspor.
- **Titik mirip lubang (`C`, `K`)**: aplikasi menunjuk titik yang mirip lubang dan belum dikotaki. Hanya petunjuk; sebagian ternyata celah daun, dan sebagian lubang tidak ditemukannya. Tidak dipakai saat uji label.
- **Uji label**: di tab dengan nama itu, buat uji untuk melabeli ulang sebagian gambar tanpa melihat label pertama. Beri jeda minimal seminggu, atau minta orang lain yang melabeli.

### Lainnya

Anotasi tersimpan otomatis. Format yang didukung: JPG, PNG, WEBP, BMP, dan TIFF 8-bit; MP4, MOV, AVI, MKV, M4V, dan WEBM.

Supaya setiap ekspor juga diperiksa oleh Ultralytics, jalankan sekali `python run.py setup-ai`. Unduhannya besar karena menyertakan PyTorch. Tanpa ini, ekspor tetap diperiksa oleh aplikasi sendiri.

### Memperbarui dari kode sumber

Di macOS: tutup aplikasi, taruh paket baru di folder ini dengan nama `pembaruan.zip`, lalu buka lagi lewat `Buka AnotasiYOLO.command`. Folder `data/` tidak disentuh.

Cara manual: tutup aplikasi, ekstrak versi baru ke folder baru, lalu pindahkan folder `data/` dari versi lama ke sana. Jangan menimpa folder lama, karena file yang sudah dihapus di versi baru akan tertinggal. Database diperbarui otomatis setelah dicadangkan.

**Dari versi 0.3.0:** video HDR (bawaan iPhone) yang sudah diekstrak di versi itu warnanya salah. Hapus videonya dari proyek, lalu impor dan ekstrak lagi. Video biasa tidak terpengaruh.

## Data

Semua data tersimpan di folder `data/`. Untuk mencadangkan, buka halaman **Cadangan** di aplikasi dan simpan hasilnya di tempat lain. Label juga disalin sendiri sekali sehari ke `data/cadangan/otomatis/`. Memulihkan cadangan memindahkan data yang sekarang ke `data/cadangan/sebelum-pulih-.../`; hapus folder itu sendiri bila sudah tidak perlu. Untuk memakai lokasi lain, isi variabel lingkungan `ANOTASIYOLO_DATA_DIR`.

## Menjalankan di server

Aplikasi ini hanya punya satu kata sandi, tanpa akun pengguna. Untuk membukanya dari luar, isi `ANOTASIYOLO_HOSTS` (nama domain, dipisah koma) dan `ANOTASIYOLO_PASSWORD` (minimal 12 karakter), lalu taruh di belakang HTTPS. Nama pengguna saat masuk bebas.

## Pengembangan

```
python run.py dev          # muat ulang otomatis
python run.py test         # tes backend dan frontend
python run.py test --e2e   # ditambah tes browser
```

Dokumen: [spesifikasi](docs/SPEC.md), [database](docs/DATABASE.md).

Installer dirakit dan diuji otomatis di Windows, Mac Intel, dan Mac Apple Silicon setiap kali kode berubah; lihat `.github/workflows/rilis.yml`. Untuk menerbitkan versi baru: naikkan nomor versi di `backend/app/__init__.py`, `backend/pyproject.toml`, dan `frontend/package.json`, perbarui `docs/RILIS.md`, lalu buat rilis dengan tag seperti `v0.9.3` di halaman Releases. Installernya dirakit, diuji, dan diunggah ke rilis itu secara otomatis.

## English

AnotasiYOLO is a free, local bounding-box annotation tool for images and video that exports datasets for Ultralytics YOLO26. Nothing leaves your computer. The interface is in Indonesian.

Download the file for your system from the [latest release](https://github.com/greensandag/anotasiyolo/releases/latest); no Python needed.

- **Windows 10/11 (64-bit)**: run the `.exe`. If SmartScreen appears, choose **More info > Run anyway**.
- **macOS 14+**: unzip and drag the app to Applications. After the first blocked launch, go to **System Settings > Privacy & Security** and click **Open Anyway**.
- **Linux or from source**: install Python 3.11+ and Node.js 22.12+, clone this repository, and run `python run.py`.

The builds are not signed with a paid Apple or Microsoft certificate, which is why both systems show a warning.

## Lisensi

Kode ini berlisensi [MIT](LICENSE): bebas dipakai, diubah, dan dibagikan. Installer juga memuat Python, FFmpeg, OpenCV, dan pustaka lain dengan lisensinya masing-masing; lihat [PIHAK-KETIGA.md](PIHAK-KETIGA.md). Foto contoh di repositori ini diambil oleh pembuatnya.
