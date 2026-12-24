import type { ReactNode } from 'react'
import type { LabelClass } from '../api'
import { Button, Dialog } from '../ui'
import berdekatan from './berdekatan.jpg'
import bukan from './bukan.jpg'
import kelas from './kelas.jpg'
import ukuran from './ukuran.jpg'

/** Kelas yang ditampilkan adalah milik proyek, jadi definisi yang diubah di tab Kelas ikut berubah di sini. */
export function GuideDialog(props: { classes: LabelClass[]; minSide: number; onClose: () => void }) {
  const { classes, minSide } = props
  const cases: [string, ReactNode][] = [
    ...(minSide
      ? ([
          [`Sisi pendek di bawah ${minSide} piksel`, 'Kotaki. Tanda ragunya terpasang otomatis.'],
          ['Banyak titik kecil yang rapat', 'Satu kotak untuk kelompok itu, lalu tandai ragu (U).'],
        ] as [string, string][])
      : []),
    ['Goresan pucat berkelompok', 'Satu kotak jendela bila jaraknya lebih kecil dari panjang goresannya.'],
    ['Tepi bergerigi panjang', 'Satu kotak per bagian yang menyambung. Pisahkan bila ada tepi utuh di antaranya.'],
    ['Terpotong pinggir frame', 'Kotaki bagian yang terlihat.'],
    ['Terhalang daun atau bunga jantan', 'Kotaki bagian yang terlihat. Bila terbelah penghalang, tetap satu kotak.'],
    ['Kabur, bentuknya masih dikenali', 'Kotaki seluas bentuk kabur yang terlihat, tanpa tanda ragu.'],
    ['Kabur, hanya diketahui dari frame sebelah', 'Kotaki dan tandai ragu (U).'],
    ['Gelap', 'Naikkan kecerahan di panel Tampilan. Bila tetap tidak pasti, tandai ragu (U).'],
    ['Bukaan sangat dekat tepi, tidak jelas tersambung', 'Tandai ragu (U).'],
    ['Badan drone', 'Area abaikan (I).'],
  ]
  return (
    <Dialog title="Pedoman pelabelan" onClose={props.onClose} wide>
      <div className="max-h-[calc(100dvh-12rem)] overflow-auto pr-3 text-sm outline-none" tabIndex={0} data-testid="guide">
        <p className="max-w-prose">
          Satu kerusakan mendapat satu kotak yang pas. Labeli hanya yang terlihat di frame ini, dan tandai ragu bila
          tidak yakin.
        </p>
        <div className="mt-5 grid gap-x-8 gap-y-6 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
          <figure>
            <img src={kelas} alt="Daun jagung dengan contoh kotak lubang, tepi_rusak, jendela, dan ragu" className="w-full rounded" />
            <figcaption className="mt-1 text-xs text-muted">
              Hanya sebagian kerusakan diberi kotak agar gambarnya terbaca. Saat bekerja, labeli semuanya.
            </figcaption>
          </figure>
          <div className="space-y-6">
            <section>
              <h3 className="mb-2 font-semibold">Kelas</h3>
              <dl className="space-y-2">
                {classes.map((label) => (
                  <div key={label.id} className="flex gap-2">
                    <span className="mt-1 size-3 shrink-0 rounded-sm" style={{ background: label.color }} />
                    <div>
                      <dt className="font-medium">{label.name}</dt>
                      <dd className="text-muted">{label.description || 'Belum ada definisi. Isi di tab Kelas.'}</dd>
                    </div>
                  </div>
                ))}
              </dl>
            </section>
            <section>
              <h3 className="mb-2 font-semibold">Ukuran kotak mengikuti kerusakan</h3>
              <img src={ukuran} alt="Kotak terlalu longgar, terlalu sempit, dan pas pada lubang yang sama" className="w-full max-w-xl rounded" />
              <p className="mt-2 max-w-prose">
                Tempelkan keempat sisi pada tepi terluar kerusakan, termasuk pinggiran pucatnya. Sisakan paling banyak 1
                sampai 2 piksel.
              </p>
            </section>
            <section>
              <h3 className="mb-2 font-semibold">Kerusakan yang berdekatan</h3>
              <img src={berdekatan} alt="Tiga lubang berdekatan, masing-masing dengan kotak sendiri" className="w-full max-w-sm rounded" />
              <p className="mt-2 max-w-prose">
                Pisahkan bila masih ada daun sehat di antaranya. Gabungkan bila bukaannya sudah menyatu.
              </p>
            </section>
          </div>
        </div>
        <section className="mt-6">
          <h3 className="mb-2 font-semibold">Kasus sulit</h3>
          <table className="w-full max-w-4xl text-left">
            <tbody>
              {cases.map(([situation, action]) => (
                <tr key={situation} className="border-t border-line align-top">
                  <th className="w-2/5 py-1.5 pr-4 font-medium">{situation}</th>
                  <td className="py-1.5">{action}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
        <section className="mt-6 grid gap-x-8 gap-y-3 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
          <img src={bukan} alt="Bunga jantan yang tidak dilabeli dan bercak pucat yang ditandai ragu" className="w-full rounded" />
          <div>
            <h3 className="mb-2 font-semibold">Jangan dilabeli</h3>
            <ul className="list-disc space-y-1 pl-5">
              <li>Bunga jantan, tulang daun, tanah, serasah, dan batang kering</li>
              <li>Daun kering atau menguning tanpa bekas gigitan</li>
              <li>Robekan lurus karena angin</li>
              <li>Bayangan dan pantulan cahaya</li>
              <li>Celah antara dua daun yang tampak seperti lubang</li>
              <li>Hama dan kotorannya</li>
            </ul>
          </div>
        </section>
      </div>
      <div className="mt-4 text-right">
        <Button variant="primary" autoFocus onClick={props.onClose}>
          Tutup
        </Button>
      </div>
    </Dialog>
  )
}
