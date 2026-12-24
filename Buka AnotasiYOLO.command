#!/bin/bash
# Klik dua kali di macOS untuk menjalankan AnotasiYOLO.
cd "$(dirname "$0")" || exit 1

if [ -f pembaruan.zip ]; then
  if curl -s -m 2 http://127.0.0.1:8000/health >/dev/null; then
    echo "Ada pembaruan. Tutup AnotasiYOLO yang sedang berjalan, lalu buka lagi untuk memasangnya."
  else
    echo "Memasang pembaruan..."
    baru="$(mktemp -d)"
    # Folder data tidak ada di dalam paket, jadi tidak pernah tertimpa.
    if unzip -q pembaruan.zip -d "$baru" && [ -f "$baru/anotasiyolo/run.py" ] && cp -R "$baru/anotasiyolo/." .; then
      rm -f pembaruan.zip
      rm -rf "$baru"
      exec bash "./Buka AnotasiYOLO.command"
    fi
    rm -rf "$baru"
    echo "Pembaruan gagal dipasang. Versi lama tetap dipakai."
  fi
fi

for python in python3.13 python3.12 python3.11 python3.14 python3 \
  /usr/local/bin/python3 /opt/homebrew/bin/python3 "$HOME/anaconda3/bin/python3" "$HOME/miniconda3/bin/python3"; do
  if "$python" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    exec "$python" run.py
  fi
done
echo "Dibutuhkan Python 3.11 atau lebih baru. Unduh dari https://www.python.org/downloads/ lalu coba lagi."
read -r -p "Tekan Enter untuk menutup."
