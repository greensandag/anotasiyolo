import { memo, useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { api, CONDITION_LABEL, filterQuery, imageUrl, messageOf, resourceOf, STATUS_LABEL, type Area, type BoxQuality, type Condition, type Filter, type ImageDetail, type Job, type LabelClass, type Project, type Round, type Scan, type Spot, type Status, type Suggestion, type Timeline } from '../api'
import { GuideDialog } from '../guide/GuideDialog'
import { navigate } from '../router'
import { Button, Dialog, ErrorNote, inputStyle, Logo, StatusDot } from '../ui'
import { Canvas, type CanvasHandle, type Ghost } from './Canvas'
import { FinishDialog } from './FinishDialog'
import { isIgnored, scanCells, scanColumns, touching, type Cell } from './geometry'
import { PracticePanel } from './PracticePanel'
import { useEditor, type Box } from './store'
import { TimelinePanel } from './TimelinePanel'
import { followTrack, TrackPanel } from './TrackPanel'

const SHORTCUTS: [string, string][] = [
  ['B', 'Gambar box'],
  ['V', 'Pilih, geser, ubah ukuran'],
  ['1 sampai 9', 'Pilih kelas, atau ganti kelas objek terpilih'],
  ['U', 'Tandai ragu: objek terpilih, atau yang terakhir digambar'],
  ['X', 'Mode sisir: periksa gambar bagian demi bagian'],
  ['I', 'Tandai area abaikan'],
  ['C / K', 'Periksa titik mirip lubang / kotaki titik itu (proyek jagung)'],
  ['A / D', 'Gambar sebelumnya / berikutnya'],
  ['Enter', 'Tandai selesai, lalu lanjut'],
  ['N', 'Tandai tanpa objek, lalu lanjut'],
  ['R', 'Tandai perlu ditinjau, lalu lanjut'],
  ['Delete', 'Hapus objek terpilih'],
  ['Ctrl+Z / Ctrl+Y', 'Batalkan / ulangi'],
  ['Ctrl+C / Ctrl+V', 'Salin / tempel, juga antar gambar'],
  ['Ctrl+A', 'Pilih semua objek'],
  ['Shift+klik', 'Pilih beberapa objek'],
  ['Roda mouse, + / -', 'Perbesar / perkecil'],
  ['0', 'Paskan ke layar'],
  ['Spasi+geser, tombol tengah', 'Geser tampilan'],
  ['Esc', 'Batalkan gambar atau pilihan'],
]

const VIDEO_SHORTCUTS: [string, string][] = [
  ['P', 'Putar / jeda'],
  ['Shift+A / Shift+D', 'Mundur / maju 10 frame'],
  [', / .', 'Keyframe sebelumnya / berikutnya'],
  ['T', 'Ikuti objek terpilih secara otomatis'],
  ['F', 'Terima semua usulan kotak dari frame sebelumnya'],
]
const PRELOAD = 6
const REMIND_SCORE = 0.6
const finished = (status: Status) => status === 'done' || status === 'no_objects'
const SCAN_SIZES = [
  [960, 'Besar'],
  [640, 'Sedang'],
  [480, 'Kecil'],
] as const
const SCAN_KEY = 'anotasiyolo:petak'

function storedScanSize() {
  try {
    return Number(localStorage.getItem(SCAN_KEY)) || 960
  } catch {
    return 960
  }
}

export default function Editor({ projectId, imageId, filter }: { projectId: number; imageId: number; filter: Filter }) {
  const [project, setProject] = useState<Project | null>(null)
  const [ids, setIds] = useState<number[]>([])
  const [error, setError] = useState('')
  const [help, setHelp] = useState(false)
  const [reading, setReading] = useState(false)
  const [notice, setNotice] = useState('')
  const [finishing, setFinishing] = useState(false)
  const [target, setTarget] = useState<Cell | null>(null)
  const [panning, setPanning] = useState(false)
  const [scale, setScale] = useState(1)
  const [brightness, setBrightness] = useState(100)
  const [contrast, setContrast] = useState(100)
  const canvas = useRef<CanvasHandle>(null)
  const wanted = useRef(imageId)
  const [timeline, setTimeline] = useState<Timeline | null>(null)
  const [playing, setPlaying] = useState(false)
  const [readyId, setReadyId] = useState(0)
  const [job, setJob] = useState<Job | null>(null)
  const [jobMessage, setJobMessage] = useState('')
  const [followFrames, setFollowFrames] = useState(30)
  const { image, loadError, boxes, status, past, future, selected, tool, classId, save, saveError, recovery, saves } = useEditor()
  const { setTool, setClass, undo, redo } = useEditor.getState()
  const query = filterQuery(filter)
  const relabeling = imageId < 0
  const back = relabeling ? `#/proyek/${projectId}/uji` : `#/proyek/${projectId}?${query}`
  const classes = project?.classes ?? []
  const practicing = project?.guide === 'latihan'

  // Urutan gambar dikunci saat editor dibuka, supaya gambar yang statusnya berubah tidak hilang dari urutan.
  useEffect(() => {
    const list = relabeling
      ? api<Round[]>(`/projects/${projectId}/rounds`).then((rounds) =>
          // Hanya gambar dari uji yang sama, dalam urutan acaknya.
          (rounds.find((round) => round.items.some((item) => item.id === -imageId))?.items ?? []).map(({ id }) => -id),
        )
      : api<number[]>(`/projects/${projectId}/image-ids?${query}`)
    Promise.all([api<Project>(`/projects/${projectId}`), list])
      .then(([loaded, list]) => {
        setProject(loaded)
        setIds(list)
        useEditor.setState({ minSide: loaded.min_side })
        const current = useEditor.getState().classId
        if (!loaded.classes.some((label) => label.id === current))
          useEditor.setState({ classId: loaded.classes[0]?.id ?? null })
      })
      .catch((reason: unknown) => setError(messageOf(reason)))
    // Uji yang dibuka tidak berganti selama editor terbuka.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [projectId, query, relabeling])

  useEffect(() => {
    wanted.current = imageId
    setNotice('')
    void useEditor.getState().load(imageId)
  }, [imageId])

  const videoId = image?.video_id ?? null
  useEffect(() => {
    if (videoId === null) return setTimeline(null)
    let active = true
    api<Timeline>(`/videos/${videoId}/timeline`)
      .then((loaded) => active && setTimeline(loaded))
      .catch((reason: unknown) => active && setError(messageOf(reason)))
    return () => {
      active = false
    }
  }, [videoId, saves])

  const frameIndex = timeline && image ? timeline.frames.findIndex((frame) => frame.id === image.id) : -1
  const inVideo = timeline !== null && videoId !== null && frameIndex >= 0

  // Objek yang track-nya masih terbuka tetapi belum sampai ke frame ini.
  const waiting = useMemo(() => {
    if (!inVideo) return []
    const present = new Set(boxes.map((box) => box.track))
    return timeline.tracks.filter((item) => {
      const last = item.ranges.at(-1)![1]
      if (!item.open || last >= frameIndex || present.has(item.track)) return false
      // Frame di antaranya sudah diselesaikan tanpa objek ini, jadi objeknya memang sudah hilang.
      return !timeline.frames.slice(last + 1, frameIndex).some(({ status: s }) => s === 'done' || s === 'no_objects')
    })
  }, [inVideo, timeline, frameIndex, boxes])

  // Yang ada di frame tepat sebelumnya dicarikan posisi barunya oleh server.
  const [placed, setPlaced] = useState<{ imageId: number; items: Suggestion[] } | null>(null)
  const nearby = waiting.some((item) => item.ranges.at(-1)![1] === frameIndex - 1)
  const located = placed?.imageId === imageId ? placed.items : null
  const locating = nearby && !located && !playing
  useEffect(() => {
    if (!locating) return
    let active = true
    const done = (items: Suggestion[]) => active && setPlaced({ imageId, items })
    // Jeda singkat, supaya frame yang hanya dilewati tidak ikut dihitung.
    const timer = setTimeout(() => void api<Suggestion[]>(`/images/${imageId}/carry`).then(done, () => done([])), 350)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [locating, imageId])
  const ghosts = useMemo<Ghost[]>(
    () =>
      locating
        ? []
        : waiting.map((item) => {
            const box = located?.find((other) => other.track === item.track)?.box
            const rect = box ? { x: box[0], y: box[1], w: box[2], h: box[3] } : item.last
            return { track: item.track, class_id: item.class_id, rect, found: !!box }
          }),
    [waiting, located, locating],
  )
  function acceptAll() {
    if (!ghosts.length) return
    // Yang tidak ketemu masih di posisi lama; menerimanya sekaligus akan membuat label salah.
    const found = ghosts.filter((ghost) => ghost.found)
    if (!found.length) return setNotice('Posisinya tidak ketemu di frame ini. Klik kotak putus-putusnya satu per satu, lalu geser.')
    useEditor.getState().adopt(found)
    setTool('select')
  }

  // Gambar bisa tidak ada di daftar jika statusnya sudah berubah dari filter; pakai posisi terdekat.
  const placeOf = (id: number) => (ids.includes(id) ? ids.indexOf(id) : ids.findLastIndex((other) => other <= id))
  const place = placeOf(imageId)
  const listed = ids[place] === imageId
  const previous = ids[listed ? place - 1 : place]
  const next = ids[place + 1]
  const position = place + 1

  useEffect(() => {
    if (next === undefined) return
    // Siapkan gambar berikutnya supaya perpindahan terasa langsung.
    void api<ImageDetail>(resourceOf(next))
      .then((upcoming) => {
        new window.Image().src = imageUrl(upcoming, 'file')
      })
      .catch(() => undefined)
  }, [next])

  // Beberapa frame ke depan disiapkan supaya pemutaran lancar.
  useEffect(() => {
    if (!inVideo) return
    for (const frame of timeline.frames.slice(frameIndex + 1, frameIndex + 1 + PRELOAD))
      new window.Image().src = imageUrl(frame, 'file')
  }, [inVideo, timeline, frameIndex])

  const seek = useCallback(
    (index: number) => {
      const frame = timeline?.frames[index]
      if (!frame) return
      wanted.current = frame.id
      navigate(`/proyek/${projectId}/gambar/${frame.id}?${query}`, true)
    },
    [timeline, projectId, query],
  )

  useEffect(() => {
    if (!playing) return
    if (!inVideo || frameIndex >= timeline.frames.length - 1) return setPlaying(false)
    // Frame berikutnya baru dijadwalkan setelah frame ini benar-benar tampil.
    if (image?.id !== imageId || readyId !== imageId) return
    const wait = timeline.frames[frameIndex + 1]!.timestamp_ms - timeline.frames[frameIndex]!.timestamp_ms
    const timer = setTimeout(() => seek(frameIndex + 1), Math.min(2000, wait))
    return () => clearTimeout(timer)
  }, [playing, inVideo, timeline, frameIndex, image?.id, imageId, readyId, seek])

  const activeTrack = selected.length === 1 ? (boxes.find((box) => box.id === selected[0])?.track ?? null) : null

  function follow() {
    if (videoId === null || activeTrack === null || job) return
    setPlaying(false)
    setJobMessage('')
    void followTrack({ videoId, imageId, track: activeTrack, frames: followFrames }, setJob).then(setJobMessage)
  }
  function jumpToKeyframe(direction: 1 | -1) {
    if (!inVideo) return
    const frames = timeline.tracks
      .filter((item) => activeTrack === null || item.track === activeTrack)
      .flatMap((item) => item.keyframes)
      .filter((frame) => (frame - frameIndex) * direction > 0)
    if (frames.length) seek(direction > 0 ? Math.min(...frames) : Math.max(...frames))
  }
  // Alamat berubah sedikit lebih lambat dari ketukan, jadi langkah dihitung dari tujuan terakhir.
  const jump = (step: number) => {
    const from = placeOf(wanted.current)
    const target = ids[Math.min(ids.length - 1, Math.max(0, from + step))]
    if (target !== wanted.current) go(target)
  }

  const go = (id: number | undefined) => {
    if (id === undefined) return
    wanted.current = id
    navigate(id < 0 ? `/proyek/${projectId}/uji/${-id}` : `/proyek/${projectId}/gambar/${id}?${query}`, true)
  }
  function mark(target: Status) {
    const editor = useEditor.getState()
    if (editor.image?.id !== imageId) return
    if (target === 'done' && !boxes.length)
      return setNotice('Belum ada kotak di sini. Kalau memang tidak ada kerusakan, tekan N.')
    if (target === 'no_objects' && boxes.length)
      return setNotice(`Masih ada ${boxes.length} kotak. Hapus dulu, atau tekan Enter untuk menandainya selesai.`)
    if ((target === 'done' || target === 'no_objects') && strong.length && reminded !== imageId && !finished(status)) {
      setReminded(imageId)
      return setNotice(
        `${strong.length} titik mirip lubang belum dikotaki. Tekan C untuk memeriksanya, atau ${target === 'done' ? 'Enter' : 'N'} sekali lagi untuk melanjutkan.`,
      )
    }
    setNotice('')
    setReviewing(null)
    editor.setStatus(target)
    if (next !== undefined) go(next)
    else if (!practicing && !relabeling) void editor.flush().then(() => setFinishing(true))
  }

  // Titik mirip lubang hanya dicari di proyek berpedoman jagung. Saat uji label tidak dipakai,
  // supaya penilaian kedua tidak ikut dipengaruhi.
  const canCheck = !!project?.guide && !practicing && !relabeling
  const [spots, setSpots] = useState<{ imageId: number; items: Spot[] } | null>(null)
  const [dismissed, setDismissed] = useState<Spot[]>([])
  const [reviewing, setReviewing] = useState<Spot | null>(null)
  const [reminded, setReminded] = useState(0)
  useEffect(() => {
    setReviewing(null)
    setDismissed([])
    if (!canCheck || playing) return
    let active = true
    const timer = setTimeout(
      () =>
        void api<Spot[]>(`/images/${imageId}/spots`).then(
          (items) => active && setSpots({ imageId, items }),
          () => undefined,
        ),
      350,
    )
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [canCheck, imageId, playing])
  const pending =
    spots?.imageId === imageId
      ? spots.items.filter((spot) => !dismissed.includes(spot) && !boxes.some((box) => touching(box, spot)))
      : []
  // Pengingat hanya untuk yang cukup meyakinkan; sisanya tetap bisa dilihat dengan C.
  const strong = pending.filter((spot) => spot.score >= REMIND_SCORE)

  function showSpot(spot: Spot | undefined) {
    setNotice('')
    setReviewing(spot ?? null)
    if (spot) return canvas.current?.show(spot)
    canvas.current?.fit()
    setReminded(imageId)
  }
  function checkSpot() {
    if (spots?.imageId !== imageId) return setNotice('Masih mencari titik mirip lubang di gambar ini. Coba lagi sebentar.')
    if (!reviewing) {
      if (!pending.length) return setNotice('Tidak ada titik mirip lubang yang belum dikotaki. Tetap periksa sendiri, karena pencarinya tidak sempurna.')
      setScanning(false)
      setTool('box')
      return showSpot(pending[0])
    }
    setDismissed([...dismissed, reviewing])
    const rest = pending.filter((spot) => spot !== reviewing)
    showSpot(rest[0])
    if (!rest.length) setNotice('Semua titik sudah diperiksa.')
  }
  function boxSpot() {
    if (!reviewing || classId === null) return
    const { score: _, ...rect } = reviewing
    if (!boxes.some((box) => touching(box, rect))) useEditor.getState().add(classId, rect)
    showSpot(pending.find((spot) => spot !== reviewing))
  }

  const [scanning, setScanning] = useState(false)
  const [scanSize, setScanSize] = useState(storedScanSize)
  const [scanDone, setScanDone] = useState<{ imageId: number; size: number; done: number[] }>()
  const [cellIndex, setCellIndex] = useState<number | null>(null)
  // Teguran hilang begitu pengguna berbuat sesuatu.
  useEffect(() => setNotice(''), [boxes.length, tool, scanning, cellIndex])
  const width = image?.width ?? 0
  const height = image?.height ?? 0
  const areas = image?.ignore_areas
  const cells = useMemo(() => (width ? scanCells({ width, height }, scanSize) : []), [width, height, scanSize])
  const skipped = useMemo(
    () => cells.flatMap((item, index) => (areas?.length && isIgnored(item, areas) ? [index] : [])),
    [cells, areas],
  )
  const checked = scanDone?.imageId === image?.id && scanDone?.size === scanSize ? scanDone!.done : []
  const covered = new Set([...checked, ...skipped])
  const firstOpen = (done: Set<number>, after = -1) => {
    const open = cells.map((_, index) => index).filter((index) => !done.has(index))
    return open.find((index) => index > after) ?? open[0] ?? null
  }

  // Setiap gambar baru mulai dari bagian pertama yang belum diperiksa.
  useEffect(() => {
    if (!image) return
    const scan: Scan | null = image.scan
    const done = scan && scan.size === scanSize ? scan.done : []
    setScanDone({ imageId: image.id, size: scanSize, done })
    setCellIndex(firstOpen(new Set([...done, ...skipped])))
    // Hanya saat gambar, ukuran bagian, atau area abaikannya berganti.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [image?.id, scanSize, skipped])

  const cell: Cell | null = (scanning && cellIndex !== null && cells[cellIndex]) || null

  function checkCell() {
    if (cellIndex === null || !image) {
      // Semua bagian sudah diperiksa. Gambar kosong harus dinyatakan bersih dengan N, supaya
      // Enter yang ditekan beruntun tidak menandai kerusakan yang terlewat sebagai daun sehat.
      mark('done')
      return
    }
    const done = [...new Set([...checked, ...skipped, cellIndex])].sort((a, b) => a - b)
    setScanDone({ imageId: image.id, size: scanSize, done })
    setCellIndex(firstOpen(new Set(done), cellIndex))
    const scan = { size: scanSize, done }
    useEditor.setState({ image: { ...image, scan } })
    if (image.id > 0)
      api(`/images/${image.id}/scan`, { method: 'PUT', json: scan }).catch((reason: unknown) => setError(messageOf(reason)))
  }
  function changeScanSize(size: number) {
    setScanSize(size)
    try {
      localStorage.setItem(SCAN_KEY, String(size))
    } catch {
      // Hanya kenyamanan; ukuran bawaan dipakai lain kali.
    }
  }

  const saveAreas = useCallback((next: Area[]) => {
    useEditor.getState().saveAreas(next).catch((reason: unknown) => setError(messageOf(reason)))
  }, [])
  const addArea = useCallback(
    ({ x, y, w, h }: Cell) => saveAreas([...(useEditor.getState().image?.ignore_areas ?? []), [x, y, w, h]]),
    [saveAreas],
  )

  const keys = useRef<(event: KeyboardEvent) => void>(undefined)
  keys.current = (event) => {
    const target = event.target as HTMLElement
    if (target.closest('input:not([type=range]), select, textarea, dialog')) return
    const editor = useEditor.getState()
    const key = event.key.toLowerCase()
    let action: (() => void) | undefined
    if (event.ctrlKey || event.metaKey) {
      action = {
        z: event.shiftKey ? editor.redo : editor.undo,
        y: editor.redo,
        c: editor.copy,
        v: editor.paste,
        a: editor.selectAll,
      }[key]
    } else if (/^[1-9]$/.test(key)) {
      const label = classes[Number(key) - 1]
      if (label) action = () => editor.setClass(label.id)
    } else if (!event.altKey) {
      // Enter dan spasi pada tombol yang sedang difokus tetap milik tombol itu.
      if ((key === 'enter' || key === ' ') && target.closest('button, a, summary')) return
      action = {
        b: () => editor.setTool('box'),
        v: () => editor.setTool('select'),
        a: () => (event.shiftKey ? jump(-10) : jump(-1)),
        d: () => (event.shiftKey ? jump(10) : jump(1)),
        p: inVideo ? () => setPlaying(!playing) : undefined,
        t: inVideo ? follow : undefined,
        f: acceptAll,
        c: canCheck ? checkSpot : undefined,
        k: reviewing ? boxSpot : undefined,
        ',': () => jumpToKeyframe(-1),
        '.': () => jumpToKeyframe(1),
        n: () => mark('no_objects'),
        r: () => mark('needs_review'),
        enter: () => (scanning ? (event.shiftKey ? setCellIndex(Math.max(0, (cellIndex ?? cells.length) - 1)) : checkCell()) : mark('done')),
        x: () => setScanning(!scanning),
        u: editor.toggleUncertain,
        i: relabeling ? undefined : () => editor.setTool('ignore'),
        delete: () => editor.remove(editor.selected),
        backspace: () => editor.remove(editor.selected),
        escape: () => editor.select(null),
        '+': () => canvas.current?.zoom(1.25),
        '=': () => canvas.current?.zoom(1.25),
        '-': () => canvas.current?.zoom(0.8),
        '0': () => canvas.current?.fit(),
        ' ': () => setPanning(true),
        '?': () => setHelp(true),
        g: project?.guide ? () => setReading(true) : undefined,
      }[key]
    }
    if (!action) return
    event.preventDefault()
    // Tombol yang ditahan hanya berulang untuk undo, zoom, dan pindah gambar.
    if (event.repeat && ['enter', 'n', 'r', 'v', 't', 'p', 'u', 'x', 'i', 'c', 'k', 'f', 'delete', 'backspace'].includes(key)) return
    action()
  }
  useEffect(() => {
    const down = (event: KeyboardEvent) => keys.current?.(event)
    const up = (event: KeyboardEvent) => event.key === ' ' && setPanning(false)
    const blur = () => setPanning(false)
    // Setelah tombol diklik dengan mouse, Enter dan spasi kembali menjadi pintasan editor.
    const release = (event: MouseEvent) => {
      if (event.detail > 0) (event.target as HTMLElement).closest('button')?.blur()
    }
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    window.addEventListener('blur', blur)
    window.addEventListener('click', release)
    return () => {
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
      window.removeEventListener('blur', blur)
      window.removeEventListener('click', release)
    }
  }, [])

  const problem = error || loadError
  return (
    <div className="flex h-dvh flex-col">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-panel px-4 py-2">
        <Logo />
        <a
          href={practicing ? '#/' : back}
          title="Kembali ke proyek. Semua perubahan sudah tersimpan"
          className="flex max-w-56 items-center gap-1 rounded border border-line px-2.5 py-1 text-sm font-medium hover:border-ink focus-visible:outline-2 focus-visible:outline-accent"
        >
          <span aria-hidden="true">←</span>
          <span className="truncate">{project?.name ?? 'Kembali'}</span>
        </a>
        {relabeling && <strong className="text-sm font-semibold">Uji label: label pertama disembunyikan</strong>}
        <span className="flex items-center gap-1">
          <Button variant="quiet" title="Sebelumnya (A)" disabled={previous === undefined} onClick={() => go(previous)}>
            Sebelumnya
          </Button>
          <span className="text-sm text-muted tabular-nums" data-testid="position">
            {position}/{ids.length}
          </span>
          <Button variant="quiet" title="Berikutnya (D)" disabled={next === undefined} onClick={() => go(next)}>
            Berikutnya
          </Button>
        </span>
        <span className="min-w-0 flex-1 truncate text-sm" title={image?.file_name}>
          {image?.file_name}
        </span>
        <span
          role="status"
          data-testid="save-state"
          title="Setiap perubahan tersimpan sendiri"
          className={`text-sm ${save === 'saved' || save === 'saving' ? 'text-muted' : 'text-bad'}`}
        >
          {{ saved: 'Tersimpan', saving: 'Menyimpan', error: 'Belum tersimpan', conflict: 'Belum tersimpan' }[save]}
        </span>
        <span className="flex items-center gap-1.5 text-sm" data-testid="image-status">
          <StatusDot status={status} />
          {STATUS_LABEL[status]}
        </span>
        <span className="flex gap-1">
          <Button title="Tandai untuk diperiksa lagi nanti (R)" onClick={() => mark('needs_review')}>
            Tinjau
            <Hint>R</Hint>
          </Button>
          <Button title="Tidak ada kerusakan di gambar ini (N)" disabled={boxes.length > 0} onClick={() => mark('no_objects')}>
            Tanpa objek
            <Hint>N</Hint>
          </Button>
          <Button title="Tandai selesai, lalu buka gambar berikutnya (Enter)" variant="primary" disabled={!boxes.length} onClick={() => mark('done')}>
            Selesai
            <Hint>Enter</Hint>
          </Button>
        </span>
      </header>

      {problem && (
        <Banner>
          <ErrorNote>{problem}</ErrorNote>
        </Banner>
      )}
      {save === 'conflict' && (
        <Banner>
          <span className="flex-1">{saveError}. Pilih versi yang dipakai.</span>
          <Button onClick={() => void useEditor.getState().discard()}>Pakai versi terbaru</Button>
          <Button onClick={() => void useEditor.getState().overwrite()}>Timpa dengan versi di layar ini</Button>
        </Banner>
      )}
      {save === 'error' && (
        <Banner>
          <span className="flex-1">{saveError} Perubahan Anda disimpan di browser ini.</span>
          <Button onClick={() => void useEditor.getState().flush()}>Coba lagi</Button>
          <Button onClick={() => void useEditor.getState().discard()}>Buang perubahan</Button>
        </Banner>
      )}
      {recovery && (
        <Banner>
          <span className="flex-1">
            Ada perubahan dari sesi sebelumnya yang belum tersimpan ({recovery.boxes.length} objek), sedangkan gambar ini
            sudah berubah sejak itu ({boxes.length} objek).
          </span>
          <Button onClick={() => useEditor.getState().resolveRecovery(true)}>Pulihkan</Button>
          <Button onClick={() => useEditor.getState().resolveRecovery(false)}>Buang</Button>
        </Banner>
      )}

      <div className="flex min-h-0 flex-1">
        <div className="flex w-20 shrink-0 flex-col gap-1 border-r border-line bg-panel p-2" role="toolbar" aria-label="Alat">
          <ToolButton icon="select" active={tool === 'select'} hint="V" onClick={() => setTool('select')}>
            Pilih
          </ToolButton>
          <ToolButton icon="box" active={tool === 'box'} hint="B" onClick={() => setTool('box')}>
            Box
          </ToolButton>
          {!relabeling && (
            <ToolButton icon="ignore" active={tool === 'ignore'} hint="I" onClick={() => setTool('ignore')}>
              Abaikan
            </ToolButton>
          )}
          <hr className="my-1 border-line" />
          <ToolButton icon="undo" hint={`${CONTROL}+Z`} disabled={!past.length} onClick={undo}>
            Undo
          </ToolButton>
          <ToolButton icon="redo" hint={`${CONTROL}+Y`} disabled={!future.length} onClick={redo}>
            Redo
          </ToolButton>
          <hr className="my-1 border-line" />
          <ToolButton icon="fit" hint={`${Math.round(scale * 100)}%`} onClick={() => canvas.current?.fit()}>
            Paskan
          </ToolButton>
          <span className="flex-1" />
          {project?.guide && (
            <ToolButton icon="guide" hint="G" onClick={() => setReading(true)}>
              Pedoman
            </ToolButton>
          )}
          <ToolButton icon="keys" hint="?" onClick={() => setHelp(true)}>
            Pintasan
          </ToolButton>
        </div>

        <div className="relative flex min-w-0 flex-1 flex-col">
        <Canvas
          classes={classes}
          brightness={brightness}
          contrast={contrast}
          panning={panning}
          onZoom={setScale}
          ghosts={ghosts}
          onReady={setReadyId}
          cell={cell}
          target={target ?? reviewing}
          onArea={addArea}
          handle={canvas}
        />
        {practicing && ids.length > 0 && (
          <div className="pointer-events-none absolute inset-x-0 top-0 bottom-9">
            <PracticePanel
              images={ids}
              classes={classes}
              scale={scale}
              canvas={canvas}
              ready={readyId === imageId && image?.id === imageId}
              onGo={go}
              onTarget={setTarget}
            />
          </div>
        )}
        <HintBar reviewing={reviewing ? pending.length : 0} waiting={ghosts.filter((ghost) => ghost.found).length} notice={notice} scanning={scanning ? cellIndex === null ? 'done' : 'cell' : null} hasNext={next !== undefined} />
        {inVideo && (
          <TimelinePanel
            timeline={timeline}
            classes={classes}
            index={frameIndex}
            playing={playing}
            active={activeTrack}
            onSeek={seek}
            onPlay={() => setPlaying(!playing)}
            onPick={(track, index) => {
              setTool('select')
              const here = boxes.find((box) => box.track === track)
              if (here) useEditor.getState().select(here.id)
              else {
                useEditor.setState({ wantedTrack: track })
                seek(index)
              }
            }}
          />
        )}
        </div>

        <aside className="flex w-72 shrink-0 flex-col border-l border-line bg-panel text-sm">
          <ClassPanel
            projectId={projectId}
            classes={classes}
            active={classId}
            changing={selected.length > 0}
            onPick={setClass}
            onCreated={(updated) => {
              setProject(updated)
              const created = updated.classes.at(-1)
              if (created && useEditor.getState().classId === null) useEditor.setState({ classId: created.id })
            }}
          />
          <ScanPanel
            columns={scanColumns(width, scanSize)}
            cells={cells}
            covered={covered}
            active={scanning ? cellIndex : null}
            scanning={scanning}
            size={scanSize}
            onSize={changeScanSize}
            onToggle={() => setScanning(!scanning)}
            onPick={(index) => {
              setScanning(true)
              setCellIndex(index)
            }}
            empty={!boxes.length}
            onCheck={() => (cellIndex === null && !boxes.length ? mark('no_objects') : checkCell())}
          />
          {!relabeling && image && (tool === 'ignore' || image.ignore_areas.length > 0) && (
            <AreaPanel areas={image.ignore_areas} inVideo={videoId !== null} onChange={saveAreas} />
          )}
          {canCheck && pending.length > 0 && (
            <section className="flex flex-wrap items-center gap-2 border-t border-line p-3" aria-label="Titik mirip lubang">
              <p className="min-w-0 basis-full">
                {pending.length} titik mirip lubang
                <span className="block text-xs text-muted">Belum dikotaki. Bisa juga hanya celah daun.</span>
              </p>
              <Button className="!px-2 !py-0.5" onClick={checkSpot}>
                {reviewing ? 'Bukan (C)' : 'Periksa (C)'}
              </Button>
              {reviewing && (
                <Button variant="primary" className="!px-2 !py-0.5" onClick={boxSpot}>
                  Kotaki (K)
                </Button>
              )}
            </section>
          )}
          <ObjectPanel classes={classes} minSide={project?.min_side ?? 0} />
          {!relabeling && <QualityPanel project={project} />}
          {inVideo && (
            <TrackPanel
              videoId={videoId}
              imageId={imageId}
              timeline={timeline}
              classes={classes}
              index={frameIndex}
              ghosts={ghosts}
              locating={locating}
              onAcceptAll={acceptAll}
              job={job}
              message={jobMessage}
              frames={followFrames}
              onFrames={setFollowFrames}
              onFollow={follow}
            />
          )}
          <details className="border-t border-line p-3">
            <summary className="cursor-pointer font-medium">Tampilan</summary>
            <p className="mt-1 mb-2 text-xs text-muted">Hanya di layar. File gambar tidak berubah.</p>
            <Slider label="Kecerahan" value={brightness} onChange={setBrightness} />
            <Slider label="Kontras" value={contrast} onChange={setContrast} />
            <Button
              className="mt-2"
              disabled={brightness === 100 && contrast === 100}
              onClick={() => {
                setBrightness(100)
                setContrast(100)
              }}
            >
              Kembalikan
            </Button>
          </details>
        </aside>
      </div>

      {reading && project && (
        <GuideDialog classes={classes} minSide={project.min_side} onClose={() => setReading(false)} />
      )}
      {finishing && (
        <FinishDialog
          projectId={projectId}
          videoId={filter.videoId || null}
          onClose={() => setFinishing(false)}
          onOpen={(id) => {
            setFinishing(false)
            go(id)
          }}
        />
      )}
      {help && (
        <Dialog title="Pintasan" onClose={() => setHelp(false)}>
          <dl className="grid grid-cols-[auto_1fr] gap-x-5 gap-y-1.5 text-sm">
            {[...SHORTCUTS, ...(project?.guide ? [['G', 'Buka pedoman pelabelan']] : []), ...(inVideo ? VIDEO_SHORTCUTS : [])].map(([key, meaning]) => (
              <div key={key} className="contents">
                <dt className="font-medium">{key}</dt>
                <dd className="text-muted">{meaning}</dd>
              </div>
            ))}
          </dl>
          <div className="mt-5 text-right">
            <Button variant="primary" autoFocus onClick={() => setHelp(false)}>
              Tutup
            </Button>
          </div>
        </Dialog>
      )}
    </div>
  )
}

function ScanPanel(props: {
  columns: number
  cells: Cell[]
  covered: Set<number>
  active: number | null
  scanning: boolean
  size: number
  /** Belum ada kotak di gambar ini. */
  empty: boolean
  onSize: (size: number) => void
  onToggle: () => void
  onPick: (index: number) => void
  onCheck: () => void
}) {
  const { cells, covered, active, scanning } = props
  const complete = cells.length > 0 && covered.size === cells.length
  return (
    <section className="border-t border-line p-3" aria-label="Sisir">
      <div className="flex items-center gap-2">
        <h2 className="font-medium">Sisir</h2>
        <span className="text-muted tabular-nums" data-testid="scan-progress">
          {covered.size}/{cells.length} bagian
        </span>
        <Button className="ml-auto !px-2 !py-0.5" aria-pressed={scanning} onClick={props.onToggle}>
          {scanning ? 'Keluar (X)' : 'Mulai (X)'}
        </Button>
      </div>
      {scanning && (
        <>
          <p className="mt-1 mb-2 text-xs text-muted">
            {active === null
              ? props.empty
                ? 'Semua bagian sudah diperiksa. Bila memang bersih, tekan N.'
                : 'Semua bagian sudah diperiksa. Tekan Enter untuk menyelesaikan gambar ini.'
              : 'Labeli semua yang terlihat di bagian ini, lalu tekan Enter.'}
          </p>
          <div className="grid gap-0.5" style={{ gridTemplateColumns: `repeat(${props.columns}, minmax(0, 1fr))` }}>
            {cells.map((_, index) => (
              <button
                key={index}
                type="button"
                aria-label={`Bagian ${index + 1}${covered.has(index) ? ', sudah diperiksa' : ''}`}
                aria-current={active === index}
                onClick={() => props.onPick(index)}
                className={`h-4 rounded-sm outline-offset-1 focus-visible:outline-2 focus-visible:outline-accent ${covered.has(index) ? 'bg-good' : 'bg-line'} ${active === index ? 'outline-2 outline-accent' : ''}`}
              />
            ))}
          </div>
          <div className="mt-2 flex items-center gap-2">
            <Button variant="primary" className="min-w-0 flex-1" onClick={props.onCheck}>
              {active !== null ? 'Sudah diperiksa' : props.empty ? 'Tandai tanpa objek' : 'Selesaikan gambar'}
            </Button>
            <select
              aria-label="Ukuran bagian"
              className={`${inputStyle} w-24 !px-2`}
              value={props.size}
              onChange={(event) => props.onSize(Number(event.target.value))}
            >
              {SCAN_SIZES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
        </>
      )}
      {!scanning && complete && <p className="mt-1 text-xs text-muted">Gambar ini sudah disisir penuh.</p>}
    </section>
  )
}

function AreaPanel(props: { areas: Area[]; inVideo: boolean; onChange: (areas: Area[]) => void }) {
  return (
    <section className="border-t border-line p-3" aria-label="Area abaikan">
      <h2 className="font-medium">Area abaikan</h2>
      <p className="mb-1 text-xs text-muted">
        {props.inVideo ? 'Berlaku untuk semua frame video ini, jadi ambil posisi terluasnya. ' : ''}Ditutup abu-abu saat ekspor dan tidak ikut diukur.
      </p>
      <ul className="max-h-24 overflow-auto">
        {props.areas.map(([, , w, h], index) => (
          <li key={index} className="flex items-center gap-2 py-0.5">
            <span className="flex-1 tabular-nums">
              {index + 1}. {Math.round(w)}×{Math.round(h)}
            </span>
            <Button
              className="!px-2 !py-0.5 !text-xs"
              onClick={() => props.onChange(props.areas.filter((_, other) => other !== index))}
            >
              Hapus
            </Button>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Banner({ children }: { children: ReactNode }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-2 border-b border-line bg-panel px-4 py-2 text-sm">
      {children}
    </div>
  )
}

const CONTROL = /mac/i.test(navigator.userAgent) ? 'Cmd' : 'Ctrl'

/** Pintasan di dalam tombol. Tidak dibaca pembaca layar, karena sudah ada di judul tombolnya. */
function Hint({ children }: { children: string }) {
  return (
    <kbd aria-hidden="true" className="ml-1.5 text-xs font-normal opacity-60">
      {children}
    </kbd>
  )
}

/** Satu baris yang selalu menjawab: apa yang bisa saya lakukan sekarang? */
function HintBar(props: {
  notice: string
  scanning: 'cell' | 'done' | null
  hasNext: boolean
  /** Titik mirip lubang yang belum diperiksa. 0: tidak sedang memeriksa. */
  reviewing: number
  /** Usulan kotak dari frame sebelumnya yang belum diterima. */
  waiting: number
}) {
  const { notice, scanning, hasNext, reviewing, waiting } = props
  const { image, boxes, selected, tool, status } = useEditor()
  if (!image) return null
  const text =
    reviewing > 0
      ? `Apakah ini kerusakan? Tekan K untuk mengotakinya, C bila bukan. Sisa ${reviewing}. Atau tarik kotak sendiri.`
      : waiting > 0 && status !== 'done' && status !== 'no_objects'
      ? `${waiting} kotak dari frame sebelumnya sudah dicarikan posisinya. Tekan F untuk menerima semua, lalu geser yang meleset.`
      : tool === 'ignore'
      ? 'Tarik kotak di atas bagian yang tidak perlu dinilai, misalnya badan drone. Tekan B untuk kembali melabeli.'
      : tool === 'select'
        ? selected.length
          ? 'Geser kotaknya, atau tarik sudutnya untuk mengubah ukuran. Delete menghapus. Tekan B untuk menggambar lagi.'
          : 'Klik sebuah kotak untuk memilihnya. Tekan B untuk menggambar lagi.'
        : scanning === 'cell'
          ? 'Labeli semua kerusakan di bagian yang terang, lalu tekan Enter untuk bagian berikutnya.'
          : scanning === 'done'
            ? boxes.length
              ? 'Semua bagian sudah diperiksa. Tekan Enter untuk menyelesaikan gambar ini.'
              : 'Semua bagian sudah diperiksa dan belum ada kotak. Tekan N bila gambar ini memang bersih.'
            : status === 'done' || status === 'no_objects'
              ? `Gambar ini sudah selesai dan tersimpan.${hasNext ? ' Tekan D untuk gambar berikutnya.' : ' Ini gambar terakhir; klik nama proyek di kiri atas untuk kembali.'}`
              : boxes.length
                ? 'Kotaki kerusakan lainnya. Sudah semua? Tekan Enter.'
                : 'Tarik mouse untuk mengotaki kerusakan. Tidak ada kerusakan? Tekan N.'
  return (
    <p
      role="status"
      data-testid="hint"
      className={`min-h-9 border-t border-line px-3 py-2 text-sm ${notice ? 'bg-ink font-medium text-panel' : 'bg-panel text-muted'}`}
    >
      {notice || text}
    </p>
  )
}

const TOOL_ICONS = {
  select: 'M5 3l12 8-5.5 1.2L8.8 17.5Z',
  box: 'M3.5 4.5h13v11h-13ZM2 3h3v3H2ZM15 3h3v3h-3ZM15 14h3v3h-3ZM2 14h3v3H2Z',
  ignore: 'M3.5 4.5h13v11h-13ZM3.5 11l6.5-6.5M5 15.5l11-11M10.5 15.5l6-6',
  undo: 'M7.5 4 4 7.5 7.5 11M4 7.5h7.5a4.5 4.5 0 0 1 0 9H8',
  redo: 'M12.5 4 16 7.5 12.5 11M16 7.5H8.5a4.5 4.5 0 0 0 0 9H12',
  fit: 'M3 7V3h4M13 3h4v4M17 13v4h-4M7 17H3v-4',
  guide: 'M10 5.5C8 4 5.5 3.8 3 4v11.5c2.5-.2 5 0 7 1.5 2-1.5 4.5-1.7 7-1.500V4c-2.5-.2-5 0-7 1.500ZM10 5.500V17',
  keys: 'M2.5 5.500h15v9h-15ZM5.5 8.500h.01M8.5 8.500h.01M11.5 8.500h.01M14.5 8.500h.01M6.5 11.500h7',
}

function ToolButton(props: { icon: keyof typeof TOOL_ICONS; active?: boolean; hint: string; disabled?: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={props.active}
      disabled={props.disabled}
      onClick={props.onClick}
      className="rounded px-1 py-1.5 text-center text-sm hover:bg-canvas focus-visible:outline-2 focus-visible:outline-accent disabled:pointer-events-none disabled:opacity-40 aria-pressed:bg-ink aria-pressed:text-panel"
    >
      <svg viewBox="0 0 20 20" className="mx-auto mb-0.5 size-5" fill="none" stroke="currentColor" strokeWidth="1.4" aria-hidden="true">
        <path d={TOOL_ICONS[props.icon]} strokeLinejoin="round" strokeLinecap="round" />
      </svg>
      {props.children}
      <span className="block text-xs opacity-70">{props.hint}</span>
    </button>
  )
}

function Slider({ label, value, onChange }: { label: string; value: number; onChange: (value: number) => void }) {
  return (
    <label className="mt-1 flex items-center gap-2">
      <span className="w-20">{label}</span>
      <input
        type="range"
        min={25}
        max={300}
        step={5}
        value={value}
        className="min-w-0 flex-1 accent-accent"
        onChange={(event) => onChange(Number(event.target.value))}
      />
      <span className="w-10 text-right text-muted tabular-nums">{value}%</span>
    </label>
  )
}

function ClassPanel(props: {
  projectId: number
  classes: LabelClass[]
  active: number | null
  changing: boolean
  onPick: (classId: number) => void
  onCreated: (project: Project) => void
}) {
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  async function create(event: FormEvent) {
    event.preventDefault()
    setError('')
    // Dikosongkan sebelum server menjawab, supaya ketikan berikutnya tidak ikut terhapus.
    setName('')
    // Lepaskan fokus supaya pintasan langsung berfungsi lagi.
    ;(document.activeElement as HTMLElement | null)?.blur()
    try {
      props.onCreated(await api<Project>(`/projects/${props.projectId}/classes`, { json: { name } }))
    } catch (reason) {
      setError(messageOf(reason))
      setName((typed) => typed || name)
    }
  }
  return (
    <section className="flex max-h-[45%] flex-col p-3">
      <h2 className="font-medium">Kelas</h2>
      <p className="mb-2 text-xs text-muted">
        {props.classes.length === 0
          ? 'Tambahkan kelas untuk mulai menggambar.'
          : props.changing
            ? 'Klik kelas untuk mengganti kelas objek terpilih.'
            : 'Dipakai untuk box berikutnya.'}
      </p>
      <ul className="min-h-0 overflow-auto">
        {props.classes.map((label, index) => (
          <li key={label.id}>
            <button
              type="button"
              aria-pressed={props.active === label.id}
              onClick={() => props.onPick(label.id)}
              className="flex w-full items-center gap-2 rounded px-2 py-1 text-left hover:bg-canvas focus-visible:outline-2 focus-visible:outline-accent aria-pressed:bg-canvas aria-pressed:font-medium"
            >
              <span className="size-3 shrink-0 rounded-sm" style={{ background: label.color }} />
              <span className="min-w-0 flex-1 truncate">{label.name}</span>
              {index < 9 && <kbd className="text-xs text-muted">{index + 1}</kbd>}
            </button>
            {props.active === label.id && label.description && (
              <p className="px-2 pt-0.5 pb-1.5 text-xs text-muted">{label.description}</p>
            )}
          </li>
        ))}
      </ul>
      <form onSubmit={create} className="mt-2 flex gap-1.5">
        <input
          className={`${inputStyle} min-w-0 flex-1`}
          placeholder="Kelas baru"
          aria-label="Kelas baru"
          maxLength={100}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <Button type="submit" disabled={!name.trim()}>
          Tambah
        </Button>
      </form>
      <ErrorNote>{error}</ErrorNote>
    </section>
  )
}

/** Kecerahan dan blur gambar ini, serta box yang sedang dipilih. */
function QualityPanel({ project }: { project: Project | null }) {
  const { image, boxes, selected, save, saves } = useEditor()
  const [measured, setMeasured] = useState<{ imageId: number; items: BoxQuality[] } | null>(null)
  const imageId = image?.id
  const position = selected.length === 1 ? boxes.findIndex((box) => box.id === selected[0]) : -1

  useEffect(() => {
    // Diukur di server dari box yang sudah tersimpan, jadi tunggu simpanannya selesai.
    if (imageId === undefined || position < 0 || save !== 'saved') return
    let active = true
    const timer = setTimeout(() => {
      api<BoxQuality[]>(`/images/${imageId}/box-quality`)
        .then((items) => active && setMeasured({ imageId, items }))
        .catch(() => undefined)
    }, 200)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [imageId, position, save, saves])

  if (!image || !project || image.blur === null || image.brightness === null) return null
  const light = image.brightness < project.dark_below ? 'gelap' : 'terang'
  const focus = image.blur > project.blur_above ? 'kabur' : 'tajam'
  const box = position >= 0 && measured?.imageId === image.id && save === 'saved' ? measured.items[position] : undefined
  const rows = [
    { name: 'Gambar', brightness: image.brightness, blur: image.blur, condition: `${light}-${focus}` as Condition },
    ...(box ? [{ name: 'Box terpilih', ...box }] : []),
  ]
  return (
    <section className="border-t border-line p-3" aria-label="Kondisi">
      <h2 className="mb-1 font-medium">Kondisi</h2>
      {rows.map((row) => (
        <p key={row.name}>
          {row.name}: {CONDITION_LABEL[row.condition].toLowerCase()}
          <span className="block text-xs text-muted tabular-nums">
            kecerahan {Math.round(row.brightness)}, blur {row.blur.toFixed(2)}
          </span>
        </p>
      ))}
    </section>
  )
}

function ObjectPanel({ classes, minSide }: { classes: LabelClass[]; minSide: number }) {
  const { boxes, selected, hidden, locked } = useEditor()
  const byId = new Map(classes.map((label) => [label.id, label]))
  return (
    <section className="flex min-h-0 flex-1 flex-col border-t border-line p-3">
      <h2 className="mb-2 font-medium">
        Objek <span className="font-normal text-muted tabular-nums" data-testid="object-count">{boxes.length}</span>
        {minSide > 0 && <span className="block text-xs font-normal text-muted">Sisi di bawah {minSide} px otomatis ragu</span>}
      </h2>
      <ul className="min-h-0 flex-1 overflow-auto">
        {boxes.map((box) => (
          <ObjectRow
            key={box.id}
            box={box}
            label={byId.get(box.class_id)}
            selected={selected.includes(box.id)}
            hidden={hidden.includes(box.id)}
            locked={locked.includes(box.id)}
          />
        ))}
      </ul>
    </section>
  )
}

const ICONS = {
  eye: 'M1.5 8S4 3.5 8 3.5 14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8ZM8 10a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z',
  eyeOff: 'M1.5 8S4 3.5 8 3.5 14.5 8 14.5 8 12 12.5 8 12.5 1.5 8 1.5 8ZM2.5 13.5l11-11',
  lock: 'M3.5 7.5h9v6h-9ZM5.5 7.5V5a2.5 2.5 0 0 1 5 0v2.5',
  unlock: 'M3.5 7.5h9v6h-9ZM5.5 7.5V4.5a2.5 2.5 0 0 1 4.8-1',
  trash: 'M2.5 4.5h11M6 4.5v-2h4v2M4 4.5l.7 9h6.6l.7-9',
}

function Icon({ path }: { path: string }) {
  return (
    <svg viewBox="0 0 16 16" className="size-4" fill="none" stroke="currentColor" strokeWidth="1.3" aria-hidden="true">
      <path d={path} strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  )
}

const ObjectRow = memo(function ObjectRow(props: {
  box: Box
  label: LabelClass | undefined
  selected: boolean
  hidden: boolean
  locked: boolean
}) {
  const { box, label, selected, hidden, locked } = props
  const row = useRef<HTMLLIElement>(null)
  const { select, setTool, toggle, remove } = useEditor.getState()
  useEffect(() => {
    if (selected) row.current?.scrollIntoView({ block: 'nearest' })
  }, [selected])
  const small =
    'rounded p-0.5 text-muted hover:text-ink focus-visible:outline-2 focus-visible:outline-accent aria-pressed:text-accent disabled:opacity-40'
  return (
    <li ref={row} className={`flex items-center gap-1 rounded px-2 py-1 ${selected ? 'bg-canvas' : ''}`}>
      <button
        type="button"
        className="flex min-w-0 flex-1 items-center gap-2 text-left focus-visible:outline-2 focus-visible:outline-accent"
        onClick={(event) => {
          setTool('select')
          select(box.id, event.shiftKey)
        }}
      >
        <span className="size-3 shrink-0 rounded-sm" style={{ background: label?.color }} />
        <span className={`truncate ${hidden ? 'text-muted line-through' : ''}`}>
          {label?.name ?? 'Kelas dihapus'}
          {box.uncertain && <span className="text-muted"> (ragu)</span>}
        </span>
        <span className="ml-auto text-xs whitespace-nowrap text-muted tabular-nums">
          {Math.round(box.w)}×{Math.round(box.h)}
        </span>
      </button>
      <button
        type="button"
        className={small}
        aria-label="Sembunyikan"
        title={hidden ? 'Tampilkan' : 'Sembunyikan'}
        aria-pressed={hidden}
        onClick={() => toggle('hidden', box.id)}
      >
        <Icon path={hidden ? ICONS.eyeOff : ICONS.eye} />
      </button>
      <button
        type="button"
        className={small}
        aria-label="Kunci"
        title={locked ? 'Buka kunci' : 'Kunci'}
        aria-pressed={locked}
        onClick={() => toggle('locked', box.id)}
      >
        <Icon path={locked ? ICONS.lock : ICONS.unlock} />
      </button>
      <button
        type="button"
        className={small}
        aria-label="Hapus objek"
        title="Hapus"
        disabled={locked}
        onClick={() => remove([box.id])}
      >
        <Icon path={ICONS.trash} />
      </button>
    </li>
  )
})
