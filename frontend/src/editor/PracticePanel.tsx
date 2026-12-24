import { useEffect, useRef, useState, type RefObject } from 'react'
import type { LabelClass } from '../api'
import { navigate } from '../router'
import { useStartPractice } from '../practice'
import { Button } from '../ui'
import type { CanvasHandle } from './Canvas'
import { overlap, type Rect } from './geometry'
import { useEditor, type Box } from './store'

// Letak kerusakan di daun-rusak.jpg, diukur di gambarnya.
const HOLE: Rect = { x: 1011, y: 495, w: 54, h: 43 }
const EDGE: Rect = { x: 132, y: 43, w: 95, h: 125 }
const SPOT: Rect = { x: 354, y: 329, w: 15, h: 19 }
const mac = /mac/i.test(navigator.userAgent)

interface Seen {
  boxes: Box[]
  /** Isi saat langkah ini dimulai. */
  before: Box[]
  classes: LabelClass[]
  scale: number
  startScale: number
  page: number
  status: string
}

interface Lesson {
  title: string
  text: string
  /** Gambar tempat langkah ini dikerjakan: 0 daun rusak, 1 daun kuning. */
  page: 0 | 1
  target?: Rect
  done: (seen: Seen) => boolean
  /** Petunjuk ketika percobaannya belum tepat. */
  tip?: (seen: Seen) => string
  praise: string
}

const best = (boxes: Box[], target: Rect) =>
  boxes.map((box) => ({ box, iou: overlap(box, target) })).sort((a, b) => b.iou - a.iou)[0]
const nameOf = (seen: Seen, box: Box) => seen.classes.find((label) => label.id === box.class_id)?.name
const near = (box: Rect, target: Rect) =>
  box.x < target.x + target.w && box.x + box.w > target.x && box.y < target.y + target.h && box.y + box.h > target.y
const sizeTip = (box: Rect, target: Rect) =>
  box.w * box.h > target.w * target.h
    ? 'Kotaknya masih terlalu longgar. Batalkan, lalu gambar lebih rapat ke tepi pucatnya.'
    : 'Kotaknya belum mencakup seluruh kerusakan. Batalkan, lalu gambar sedikit lebih besar.'

export const LESSONS: Lesson[] = [
  {
    title: 'Perbesar gambar',
    text: `Kerusakan daun biasanya kecil. ${mac ? 'Geser dua jari di trackpad' : 'Putar roda mouse'} di atas daun, atau tekan tombol +. Coba perbesar sekarang.`,
    page: 0,
    done: ({ scale, startScale }) => scale > startScale * 1.4,
    praise: 'Bagus. Tekan 0 kapan saja untuk kembali melihat seluruh gambar.',
  },
  {
    title: 'Kotaki satu lubang',
    text: 'Lihat lubang di dalam lingkaran kuning. Tarik kotak dari sudut kiri atas ke kanan bawah, pas di tepi luar lubangnya.',
    page: 0,
    target: HOLE,
    done: ({ boxes }) => (best(boxes, HOLE)?.iou ?? 0) >= 0.5,
    tip: ({ boxes }) => {
      const box = boxes.findLast((item) => near(item, HOLE))
      return box ? sizeTip(box, HOLE) : ''
    },
    praise: 'Pas. Kotak yang rapat membuat model belajar batas kerusakan yang benar.',
  },
  {
    title: 'Ganti kelas',
    text: 'Tepi daun ini hilang sampai ke pinggir, jadi bukan lubang. Tekan angka 2 untuk memilih tepi_rusak, lalu kotaki bagian yang hilang.',
    page: 0,
    target: EDGE,
    done: (seen) => {
      const match = best(seen.boxes, EDGE)
      return !!match && match.iou >= 0.35 && nameOf(seen, match.box) === 'tepi_rusak'
    },
    tip: (seen) => {
      const box = seen.boxes.findLast((item) => near(item, EDGE))
      if (!box) return ''
      if (nameOf(seen, box) !== 'tepi_rusak')
        return `Kotaknya masih berkelas ${nameOf(seen, box)}. Tekan V, klik kotaknya, lalu tekan 2.`
      return overlap(box, EDGE) < 0.35 ? sizeTip(box, EDGE) : ''
    },
    praise: 'Benar. Definisi kelas yang sedang dipakai selalu tampil di panel kanan.',
  },
  {
    title: 'Tandai yang meragukan',
    text: 'Titik kecil ini sulit dipastikan. Kotaki, lalu tekan U untuk menandainya ragu. Kotak ragu tidak ikut mengajari model.',
    page: 0,
    target: SPOT,
    done: ({ boxes }) => boxes.some((box) => box.uncertain && overlap(box, SPOT) >= 0.15),
    tip: ({ boxes }) => {
      const box = boxes.findLast((item) => near(item, SPOT))
      if (!box) return ''
      return overlap(box, SPOT) < 0.15 ? 'Kotaknya terlalu besar untuk titik sekecil itu. Batalkan, lalu coba lagi.' : 'Sekarang tekan U.'
    },
    praise: 'Tepat. Lebih baik ditandai ragu daripada ditebak.',
  },
  {
    title: 'Perbaiki sebuah kotak',
    text: 'Tekan V, klik salah satu kotak, lalu geser atau tarik sudutnya.',
    page: 0,
    target: HOLE,
    done: ({ boxes, before }) =>
      before.some((old) => {
        const now = boxes.find((box) => box.id === old.id)
        return !!now && (now.x !== old.x || now.y !== old.y || now.w !== old.w || now.h !== old.h)
      }),
    praise: `Berhasil. ${mac ? 'Cmd' : 'Ctrl'}+Z membatalkan perubahan terakhir, dan Delete menghapus kotak terpilih.`,
  },
  {
    title: 'Selesaikan gambar',
    text: 'Pada pekerjaan sungguhan, labeli semua kerusakan dulu. Untuk latihan ini, anggap sudah semua dan tekan Enter.',
    page: 0,
    done: ({ page }) => page === 1,
    praise: 'Gambar pertama selesai, dan gambar berikutnya langsung terbuka. Semuanya sudah tersimpan otomatis.',
  },
  {
    title: 'Gambar tanpa kerusakan',
    text: 'Ujung daun ini menguning, tetapi tidak ada bekas gigitan. Jadi tidak ada yang dikotaki. Tekan N untuk menandainya tanpa objek.',
    page: 1,
    done: ({ status }) => status === 'no_objects',
    tip: ({ boxes }) => (boxes.length ? 'Hapus dulu kotaknya, karena daun menguning tidak dilabeli. Lalu tekan N.' : ''),
    praise: 'Selesai. Gambar bersih juga penting, supaya model tahu kapan harus diam.',
  },
]

export function PracticePanel(props: {
  images: number[]
  classes: LabelClass[]
  scale: number
  canvas: RefObject<CanvasHandle | null>
  ready: boolean
  onGo: (id: number) => void
  onTarget: (target: Rect | null) => void
}) {
  const { images, classes, scale, canvas, ready, onTarget } = props
  const { image, boxes, status } = useEditor()
  const [step, setStep] = useState(0)
  const [passed, setPassed] = useState(false)
  const before = useRef<Box[]>([])
  const startScale = useRef(0)
  const again = useStartPractice()
  const page = image ? images.indexOf(image.id) : -1
  const lesson = LESSONS[step]
  const finished = lesson === undefined

  // Setiap langkah membandingkan dengan keadaan saat langkah itu dimulai.
  useEffect(() => {
    if (!ready) return
    before.current = useEditor.getState().boxes
    const target = LESSONS[step]?.target ?? null
    onTarget(target)
    if (target) canvas.current?.show(target)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, ready])
  useEffect(() => {
    if (ready && !startScale.current && scale !== 1) startScale.current = scale
  }, [ready, scale])

  const seen: Seen = { boxes, before: before.current, classes, scale, startScale: startScale.current || scale, page, status }
  const wrongPage = lesson && !passed && page >= 0 && page !== lesson.page && !lesson.done(seen)
  const reached = lesson !== undefined && ready && page >= 0 && lesson.done(seen)
  useEffect(() => {
    if (reached) {
      setPassed(true)
      onTarget(null)
    }
  }, [reached, onTarget])

  const tip = lesson && !passed ? lesson.tip?.(seen) : ''
  return (
    <section
      aria-label="Latihan"
      className="pointer-events-auto absolute bottom-4 left-4 z-20 w-88 max-w-[calc(100%-2rem)] rounded-md border border-ink bg-panel p-4 text-sm shadow-lg"
    >
      {finished ? (
        <>
          <h2 className="text-base font-semibold">Latihan selesai</h2>
          <p className="mt-1.5">
            Anda sudah bisa melabeli. Berikutnya, buat proyek dan masukkan video Anda. Tekan G di editor bila ragu soal kelas.
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button variant="primary" onClick={() => navigate('/')}>
              Buat proyek saya
            </Button>
            <Button onClick={() => navigate('/panduan')}>Baca panduan</Button>
            <Button
              variant="quiet"
              disabled={again.starting}
              onClick={() => {
                void again.start().then(() => window.location.reload())
              }}
            >
              Ulangi
            </Button>
          </div>
        </>
      ) : (
        <>
          <div className="flex items-baseline justify-between gap-3">
            <h2 className="text-base font-semibold">{lesson.title}</h2>
            <span className="text-xs text-muted tabular-nums">
              Langkah {step + 1} dari {LESSONS.length}
            </span>
          </div>
          {passed ? (
            <p role="status" className="mt-1.5 text-good">
              {lesson.praise}
            </p>
          ) : (
            <p className="mt-1.5">{lesson.text}</p>
          )}
          {tip && (
            <p role="status" className="mt-2 border-l-2 border-accent pl-2.5">
              {tip}
            </p>
          )}
          {wrongPage && (
            <Button className="mt-3" onClick={() => props.onGo(images[lesson.page]!)}>
              Kembali ke gambar {lesson.page + 1}
            </Button>
          )}
          <div className="mt-4 flex items-center gap-2">
            {passed ? (
              <Button
                variant="primary"
                onClick={() => {
                  setPassed(false)
                  setStep(step + 1)
                }}
              >
                {step === LESSONS.length - 1 ? 'Selesai' : 'Lanjut'}
              </Button>
            ) : (
              <Button
                variant="quiet"
                className="!px-0"
                onClick={() => {
                  if (LESSONS[step + 1] && LESSONS[step + 1]!.page !== lesson.page) props.onGo(images[1]!)
                  setStep(step + 1)
                }}
              >
                Lewati langkah ini
              </Button>
            )}
            <Button variant="quiet" className="ml-auto !px-0" onClick={() => navigate('/')}>
              Keluar dari latihan
            </Button>
          </div>
        </>
      )}
    </section>
  )
}
