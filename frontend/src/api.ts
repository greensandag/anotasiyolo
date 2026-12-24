export type Status = 'unannotated' | 'in_progress' | 'needs_review' | 'done' | 'no_objects'

export const STATUS_LABEL: Record<Status, string> = {
  unannotated: 'Belum',
  in_progress: 'Dikerjakan',
  needs_review: 'Perlu ditinjau',
  done: 'Selesai',
  no_objects: 'Tanpa objek',
}
export const STATUSES = Object.keys(STATUS_LABEL) as Status[]

export type Condition = 'terang-tajam' | 'terang-kabur' | 'gelap-tajam' | 'gelap-kabur'
export const CONDITIONS: Condition[] = ['terang-tajam', 'terang-kabur', 'gelap-tajam', 'gelap-kabur']
export const CONDITION_LABEL: Record<Condition, string> = {
  'terang-tajam': 'Terang, tajam',
  'terang-kabur': 'Terang, kabur',
  'gelap-tajam': 'Gelap, tajam',
  'gelap-kabur': 'Gelap, kabur',
}

export interface LabelClass {
  id: number
  name: string
  color: string
  position: number
  /** Batas kelas, ditampilkan saat melabeli. */
  description: string
  objects: number
}

export interface Project {
  id: number
  name: string
  task: string
  images: number
  videos: number
  objects: number
  status_counts: Partial<Record<Status, number>>
  has_source_split: boolean
  dark_below: number
  blur_above: number
  /** Gambar yang diimpor sebelum kualitasnya diukur otomatis. */
  unmeasured: number
  /** 'latihan' adalah proyek latihan, yang boleh dikosongkan kapan saja. */
  guide: 'jagung' | 'latihan' | null
  /** Box dengan sisi pendek di bawah ini otomatis ragu. 0: tidak dipakai. */
  min_side: number
  splits_locked: boolean
  next_image: number | null
  classes: LabelClass[]
}

export interface ImageItem {
  id: number
  file_name: string
  width: number
  height: number
  status: Status
  sha256: string
  objects: number
  video_id: number | null
  split_group: string | null
  scanned: boolean
}

export interface BoxData {
  class_id: number
  x: number
  y: number
  w: number
  h: number
  /** Objek yang sama di beberapa frame video. null untuk foto. */
  track: number | null
  /** false: dihitung dari dua keyframe di sekitarnya. */
  keyframe: boolean
  /** Tidak jelas kerusakan atau bukan: ditutup saat ekspor. */
  uncertain: boolean
}

export type Area = [number, number, number, number]
export interface Scan {
  size: number
  done: number[]
}

export interface ImageDetail {
  id: number
  project_id: number
  file_name: string
  width: number
  height: number
  status: Status
  sha256: string
  version: number
  video_id: number | null
  timestamp_ms: number | null
  brightness: number | null
  blur: number | null
  /** [x, y, w, h]. Untuk frame video, berlaku di seluruh video. */
  ignore_areas: Area[]
  scan: Scan | null
  boxes: BoxData[]
}

export const WINDS = {
  tenang: 'Tenang, daun diam',
  lemah: 'Lemah, daun bergoyang',
  sedang: 'Sedang, seluruh tanaman bergoyang',
  kencang: 'Kencang, tanaman condong',
}
export const WEATHERS = { cerah: 'Cerah', berawan: 'Berawan', mendung: 'Mendung' }

/** Catatan lapangan. Harus sama dengan VideoNotes di guide.py. */
export interface VideoNotes {
  distance_cm: number | null
  speed: number | null
  /** 1000 berarti 1/1000 detik. */
  shutter: number | null
  iso: number | null
  wind: keyof typeof WINDS | null
  weather: keyof typeof WEATHERS | null
  text: string
}

export interface Video {
  id: number
  file_name: string
  width: number
  height: number
  duration_ms: number
  source_fps: number
  frame_bytes: number
  sample_fps: number | null
  split_group: string | null
  /** Direkam dari ketinggian lain, untuk menguji ketahanan model. */
  robustness: boolean
  notes: VideoNotes | null
  /** Jarak ke tajuk yang tertulis di nama file, dalam cm. */
  named_distance: number | null
  /** Frame dipilih otomatis, bukan dengan jarak tetap. */
  picked: boolean
  frames: number
  status_counts: Partial<Record<Status, number>>
  first_image: number | null
  next_image: number | null
  objects: number
}

export interface Job {
  id: string
  kind: 'extract' | 'track' | 'measure' | 'export' | 'backup'
  video_id: number | null
  state: 'running' | 'done' | 'failed' | 'cancelled'
  progress: number
  message: string
  result: unknown
}

export interface BoxQuality {
  brightness: number
  blur: number
  condition: Condition
}

/** Titik yang mirip lubang. Hanya petunjuk, bukan label. */
export interface Spot {
  x: number
  y: number
  w: number
  h: number
  score: number
}

/** Usulan posisi untuk objek dari frame sebelumnya. box kosong: tidak ketemu. */
export interface Suggestion {
  track: number
  class_id: number
  box: Area | null
  snapped: boolean
}

export interface BackupInfo {
  file: string | null
  created: string | null
  full: boolean
  downloaded: string | null
  size: number
  size_full: number
  automatic: string[]
}

export interface TimelineTrack {
  track: number
  class_id: number
  /** Indeks frame, awal dan akhir termasuk. */
  ranges: [number, number][]
  keyframes: number[]
  last: { x: number; y: number; w: number; h: number }
  /** Belum diakhiri, jadi masih bisa diteruskan ke frame berikutnya. */
  open: boolean
}

export interface Timeline {
  frames: { id: number; sha256: string; status: Status; timestamp_ms: number }[]
  tracks: TimelineTrack[]
}

export interface ImportReport {
  added: number
  labeled: number
  rotated: number
  duplicates: number
  missing_labels: number
  orphan_labels: number
  clipped: number
  classes_added: string[]
  problem_count: number
  problems: { file: string; line: number | null; message: string }[]
  problems_hidden: number
}

export type Split = 'train' | 'val' | 'test'

interface SplitCount {
  images: number
  objects: number
  groups: number
}

export interface Plan {
  plots: {
    name: string
    split: Split | null
    videos: number
    robustness: number
    photos: number
    images: number
    ready: number
    objects: number
    conditions: Record<Condition, number>
  }[]
  locked: boolean
  loose_videos: string[]
  loose_photos: number
  small: number
  class_counts: Record<Split, Record<string, number>>
  checks: { ok: boolean; title: string; detail: string }[]
}

export interface ExportReport {
  ok: boolean
  splits: Record<Split, SplitCount> & { ketahanan?: SplitCount }
  skipped: Partial<Record<Status, number>>
  warnings: string[]
  errors: string[]
  checks: { name: string; state: 'ok' | 'failed' | 'skipped'; detail: string }[]
  location: string | null
  conditions: Partial<Record<'train' | 'val' | 'test', Record<Condition, number>>>
  tile: number
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message)
  }
}

export async function api<T>(path: string, options: { method?: string; json?: unknown; form?: FormData } = {}) {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method: options.method ?? (options.json !== undefined || options.form ? 'POST' : 'GET'),
      headers: options.json !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: options.form ?? (options.json !== undefined ? JSON.stringify(options.json) : undefined),
    })
  } catch {
    throw new ApiError('Server tidak menjawab. Buka lagi AnotasiYOLO, lalu coba ulang.', 0)
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null
    const detail = typeof body?.detail === 'string' ? body.detail : 'Isian tidak bisa diterima.'
    throw new ApiError(response.status >= 500 && typeof body?.detail !== 'string' ? 'Terjadi kesalahan di server.' : detail, response.status)
  }
  return (response.status === 204 ? undefined : await response.json()) as T
}

export const messageOf = (error: unknown) => (error instanceof Error ? error.message : String(error))

/** ID negatif berarti gambar dalam uji konsistensi, yang dilabeli ulang tanpa melihat label pertama. */
export const resourceOf = (id: number) => (id < 0 ? `/relabels/${-id}` : `/images/${id}`)

export const imageUrl = (image: { id: number; sha256: string }, kind: 'file' | 'thumbnail') =>
  `/api${resourceOf(image.id)}/${kind}?v=${image.sha256.slice(0, 12)}`

export interface Agreement {
  images: number
  matched: number
  only_first: number
  only_second: number
  f1: number | null
  interval: [number, number] | null
  mean_iou: number | null
  class_agreement: number | null
  kappa: number | null
}

export interface RelabelItem {
  id: number
  image_id: number
  file_name: string
  sha256: string
  width: number
  height: number
  finished: boolean
  condition: Condition | null
  matched: number | null
  only_first: number | null
  only_second: number | null
  first: BoxData[]
  second: BoxData[]
}

export interface Round {
  round: number
  annotator: string
  created_at: string
  match_iou: number
  items: RelabelItem[]
  overall: Agreement
  by_condition: Partial<Record<Condition, Agreement>>
}

export interface Filter {
  status: Status | ''
  classId: number | ''
  /** 0 berarti foto saja. */
  videoId: number | ''
  condition: Condition | ''
}

export function filterQuery({ status, classId, videoId, condition }: Filter) {
  const query = new URLSearchParams()
  if (status) query.set('status', status)
  if (classId) query.set('class_id', String(classId))
  if (videoId !== '') query.set('video_id', String(videoId))
  if (condition) query.set('condition', condition)
  return query.toString()
}

/** Tunggu pekerjaan latar belakang sampai selesai, sambil melaporkan kemajuannya. */
export async function waitForJob(job: Job, onProgress: (job: Job) => void): Promise<Job> {
  let failures = 0
  for (let current = job; ; ) {
    onProgress(current)
    if (current.state !== 'running') return current
    await new Promise((resolve) => setTimeout(resolve, 400))
    try {
      current = await api<Job>(`/jobs/${job.id}`)
      failures = 0
    } catch (error) {
      failures += 1
      if (failures > 5 || (error instanceof ApiError && error.status === 404)) throw error
    }
  }
}

export function formatDuration(ms: number) {
  const seconds = ms / 1000
  const minutes = Math.floor(seconds / 60)
  return `${minutes}:${(seconds % 60).toFixed(1).padStart(4, '0')}`
}
