import type { ReactNode } from 'react'
import { useStartPractice } from '../practice'
import { Button, ErrorNote, Page } from '../ui'

const mac = /mac/i.test(navigator.userAgent)
const control = mac ? 'Cmd' : 'Ctrl'

function Key({ children }: { children: ReactNode }) {
  return <kbd className="rounded border border-line bg-canvas px-1.5 py-0.5 text-[0.85em] font-medium">{children}</kbd>
}

const sections: [id: string, title: string, body: ReactNode][] = [
  [
    'alur',
    'Dari video sampai dataset',
    <>
      <ol className="list-decimal space-y-1.5 pl-5">
        <li>Buat proyek. Biarkan pedoman jagung tercentang supaya kelasnya langsung tersedia.</li>
        <li>Impor video di tab Video, lalu ambil frame-nya.</li>
        <li>Labeli setiap frame sampai semuanya berstatus Selesai atau Tanpa objek.</li>
        <li>Ulangi untuk video dari petak lain. Dibutuhkan minimal 3 petak.</li>
        <li>Bagi petak menjadi train, val, dan test di tab Petak, lalu kunci.</li>
        <li>Unduh dataset di tab Ekspor.</li>
      </ol>
      <p>Kotak di bagian atas halaman proyek selalu menunjukkan Anda berada di langkah mana dan apa yang dikerjakan berikutnya.</p>
    </>,
  ],
  [
    'video',
    'Memasukkan video',
    <>
      <p>
        Beri nama file sebelum mengimpor, misalnya <code>L1_P03_20270110_senja_kabur_150cm.mp4</code>: lahan 1, petak 3,
        tanggal, waktu, cara terbang, dan jarak ke tajuk. Petaknya akan terisi sendiri.
      </p>
      <p>
        Seret file ke tab Video, atau klik <strong>Impor video</strong>. Lalu klik <strong>Ekstrak frame</strong>.
        Aplikasi memilih paling banyak 10 frame yang saling berbeda per video, jadi Anda tidak melabeli gambar yang
        hampir kembar. Video yang hanya melayang di satu tempat menghasilkan lebih sedikit. Frame kabur dan gelap tetap
        diambil.
      </p>
      <p>
        Klik <strong>Catatan lapangan</strong> dan isi jarak ke tajuk, shutter, ISO, dan angin selagi masih ingat. Isinya
        ikut diekspor ke <code>catatan_video.csv</code>.
      </p>
    </>,
  ],
  [
    'melabeli',
    'Melabeli satu frame',
    <>
      <ol className="list-decimal space-y-1.5 pl-5">
        <li>
          Perbesar dengan {mac ? 'menggeser dua jari di trackpad' : 'roda mouse'} atau tombol <Key>+</Key>. Tahan{' '}
          <Key>Spasi</Key> sambil menarik untuk menggeser.
        </li>
        <li>
          Pilih kelas dengan angka <Key>1</Key> <Key>2</Key> <Key>3</Key>, lalu tarik kotak yang pas di sekeliling
          kerusakan.
        </li>
        <li>
          Salah gambar? <Key>{control}+Z</Key> membatalkan. Tekan <Key>V</Key> untuk memilih kotak dan menarik sudutnya.
        </li>
        <li>
          Sudah semua? Tekan <Key>Enter</Key>. Bila frame memang tidak ada kerusakannya, tekan <Key>N</Key>.
        </li>
      </ol>
      <p>
        Setiap perubahan tersimpan sendiri, jadi tidak ada tombol simpan. Baris di bawah gambar selalu menjelaskan apa yang
        bisa dilakukan saat itu.
      </p>
    </>,
  ],
  [
    'ragu',
    'Tidak yakin, atau badan drone terlihat',
    <>
      <p>
        <Key>U</Key> menandai kotak sebagai ragu. Saat diekspor, areanya ditutup sehingga tidak mengajari model hal yang
        salah. Kotak yang sisi pendeknya di bawah 12 piksel ditandai ragu otomatis.
      </p>
      <p>
        <Key>I</Key> menandai area abaikan, misalnya badan drone. Satu area berlaku untuk semua frame video itu.
      </p>
    </>,
  ],
  [
    'sisir',
    'Supaya tidak ada yang terlewat',
    <>
      <p>
        Tekan <Key>X</Key> untuk menyalakan mode sisir. Gambar diperbesar bagian demi bagian. Labeli yang terlihat, tekan{' '}
        <Key>Enter</Key>, dan bagian berikutnya muncul. <Key>Shift+Enter</Key> kembali ke bagian sebelumnya.
      </p>
      <p>
        Aplikasi juga mencari titik yang mirip lubang. Bila masih ada yang belum dikotaki saat Anda menyelesaikan gambar, Anda
        akan diingatkan. Tekan <Key>C</Key> untuk melihatnya satu per satu, dan <Key>K</Key> untuk mengotakinya.
      </p>
      <p>
        Pencari ini hanya membantu. Sebagian yang ditunjuk ternyata celah di antara daun, dan sebagian lubang tidak
        ditemukannya. Jadi tetap periksa sendiri, dan jangan menekan Enter terlalu cepat.
      </p>
    </>,
  ],
  [
    'gerak',
    'Lubang yang sama di frame berikutnya',
    <>
      <p>
        Tidak perlu menggambar ulang. Di frame berikutnya, kotak Anda muncul bergaris putus-putus di posisi barunya setelah
        beberapa detik. Tekan <Key>F</Key> untuk menerima semuanya, atau klik satu per satu. Lalu geser yang meleset.
      </p>
      <p>
        Kotak bertanda ? tidak ketemu, biasanya karena daunnya terkibas angin. Kotak itu masih di posisi lama: klik lalu
        geser, atau abaikan bila sudah tidak terlihat. Kotak yang tidak diterima berhenti ditawarkan setelah frame itu selesai.
      </p>
      <p>
        <Key>T</Key> mengikuti satu objek terpilih ke banyak frame sekaligus. Pada video drone jarak dekat hasilnya sering
        berhenti lebih cepat.
      </p>
    </>,
  ],
  [
    'petak',
    'Membagi data',
    <>
      <p>
        Frame dari petak yang sama hampir serupa. Kalau sebagian masuk train dan sebagian masuk test, mAP akan tampak lebih
        tinggi dari sebenarnya. Karena itu pembagiannya per petak, bukan per frame.
      </p>
      <p>
        Di tab Petak, pilih train, val, atau test untuk setiap petak, lalu klik <strong>Kunci pembagian</strong>. Daftar
        Kesiapan data di bawahnya menunjukkan apa yang masih kurang. Daftar itu mengingatkan saja dan tidak menghalangi ekspor.
      </p>
    </>,
  ],
  [
    'ekspor',
    'Mengekspor dan melatih YOLO26',
    <>
      <p>
        Di tab Ekspor, klik <strong>Ekspor dataset</strong> lalu <strong>Unduh ZIP</strong>. Perintah training dan evaluasi
        per kondisi muncul di bawah hasilnya, tinggal disalin.
      </p>
      <p>
        Hanya gambar berstatus Selesai dan Tanpa objek yang ikut. Yang masih Belum, Dikerjakan, atau Perlu ditinjau
        ditinggalkan.
      </p>
    </>,
  ],
  [
    'tutup',
    'Menutup, membuka lagi, dan mencadangkan',
    <>
      <p>
        Klik <strong>Tutup aplikasi</strong> di kanan atas halaman utama, lalu tutup tab browser. Untuk membukanya lagi, buka
        <strong>AnotasiYOLO</strong> seperti biasa. Pekerjaan Anda tetap ada.
      </p>
      <p>
        Buka <strong>Cadangan</strong> di kanan atas, lalu klik <strong>Cadangkan sekarang</strong>. Pindahkan file yang
        terunduh ke Google Drive atau flashdisk. Lakukan seminggu sekali, dan setiap selesai melabeli banyak gambar. Dari
        halaman yang sama, cadangan bisa dipulihkan, juga di komputer lain.
      </p>
    </>,
  ],
  [
    'masalah',
    'Kalau ada yang tidak jalan',
    <dl className="space-y-3">
      {(
        [
          ['Tombol Selesai tidak bisa diklik', 'Frame itu belum punya kotak. Bila memang bersih, tekan N.'],
          ['Tidak bisa menggambar kotak', 'Tekan B untuk kembali ke alat Box, dan pastikan satu kelas sudah dipilih di kanan.'],
          ['Ekspor menolak karena belum punya split', 'Buka tab Petak dan tentukan train, val, atau test untuk semua petak.'],
          ['Tulisan "Belum tersimpan" berwarna merah', 'Aplikasinya tertutup. Buka lagi AnotasiYOLO; perubahan Anda masih disimpan di browser dan akan terkirim.'],
          ['Frame salah ditandai Tanpa objek', 'Buka frame itu dari tab Gambar dengan filter status Tanpa objek, gambar kotaknya, lalu tekan Enter.'],
        ] as const
      ).map(([question, answer]) => (
        <div key={question}>
          <dt className="font-medium">{question}</dt>
          <dd className="text-muted">{answer}</dd>
        </div>
      ))}
    </dl>,
  ],
]

export function HelpPage() {
  const { start, starting, error } = useStartPractice()
  return (
    <Page>
      <main className="grid gap-x-12 gap-y-8 lg:grid-cols-[14rem_minmax(0,42rem)]">
        <nav aria-label="Isi panduan" className="self-start text-sm lg:sticky lg:top-6">
          <ul className="space-y-1.5">
            {sections.map(([id, title]) => (
              <li key={id}>
                <button
                  type="button"
                  className="text-left text-muted hover:text-ink focus-visible:outline-2 focus-visible:outline-accent"
                  // Alamat setelah # dipakai untuk navigasi halaman, jadi digulir langsung.
                  onClick={() => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth' })}
                >
                  {title}
                </button>
              </li>
            ))}
          </ul>
        </nav>
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Panduan</h1>
          <section aria-label="Latihan" className="mt-5 rounded-md border border-line bg-panel p-5">
            <h2 className="font-semibold">Belajar sambil mencoba</h2>
            <p className="mt-1 text-muted">
              Latihan sekitar 3 menit dengan foto daun jagung. Setiap langkah langsung diperiksa, dan proyek Anda tidak
              tersentuh.
            </p>
            <Button variant="primary" className="mt-3" disabled={starting} onClick={() => void start()}>
              Mulai latihan
            </Button>
            <ErrorNote>{error}</ErrorNote>
          </section>
          {sections.map(([id, title, body]) => (
            <section key={id} id={id} className="mt-9 scroll-mt-6">
              <h2 className="mb-2.5 text-lg font-semibold">{title}</h2>
              <div className="space-y-3 leading-relaxed">{body}</div>
            </section>
          ))}
        </div>
      </main>
    </Page>
  )
}
