import { useCallback, useEffect, useRef, useState } from 'react'
import {
  api,
  CONDITION_LABEL,
  CONDITIONS,
  imageUrl,
  messageOf,
  waitForJob,
  type Condition,
  type ImageItem,
  type Job,
  type Project,
} from '../api'
import { Button, ErrorNote } from '../ui'

interface Points {
  ids: number[]
  brightness: number[]
  blur: number[]
}
interface Limits {
  dark: number
  blur: number
}

const HEIGHT = 340
const PAD = { left: 44, right: 12, top: 12, bottom: 40 }

const conditionOf = (brightness: number, blur: number, limits: Limits): Condition =>
  `${brightness < limits.dark ? 'gelap' : 'terang'}-${blur > limits.blur ? 'kabur' : 'tajam'}`

export function ConditionsTab(props: {
  project: Project
  onChange: (project: Project) => void
  reload: () => Promise<void>
}) {
  const { project, onChange, reload } = props
  const [points, setPoints] = useState<Points | null>(null)
  const [limits, setLimits] = useState<Limits>({ dark: project.dark_below, blur: project.blur_above })
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState('')
  const [samples, setSamples] = useState<Partial<Record<Condition, ImageItem[]>>>({})

  const load = useCallback(
    () =>
      api<Points>(`/projects/${project.id}/quality`)
        .then(setPoints)
        .catch((reason: unknown) => setError(messageOf(reason))),
    [project.id],
  )
  useEffect(() => {
    void load()
  }, [load])

  // Contoh gambar mengikuti batas yang sudah tersimpan.
  useEffect(() => {
    void Promise.all(
      CONDITIONS.map((condition) =>
        api<{ items: ImageItem[] }>(`/projects/${project.id}/images?condition=${condition}&limit=4`).then(
          ({ items }) => [condition, items] as const,
        ),
      ),
    ).then((entries) => setSamples(Object.fromEntries(entries)), () => undefined)
  }, [project.id, project.dark_below, project.blur_above, project.unmeasured])

  async function save(next: Limits) {
    if (next.dark === project.dark_below && next.blur === project.blur_above) return
    setError('')
    try {
      onChange(
        await api<Project>(`/projects/${project.id}`, {
          method: 'PATCH',
          json: { dark_below: next.dark, blur_above: next.blur },
        }),
      )
    } catch (reason) {
      setError(messageOf(reason))
    }
  }

  async function measureAll() {
    setError('')
    try {
      const result = await waitForJob(await api<Job>(`/projects/${project.id}/quality`, { method: 'POST' }), setJob)
      if (result.state === 'failed') setError(result.message)
      await Promise.all([load(), reload()])
    } catch (reason) {
      setError(messageOf(reason))
    }
    setJob(null)
  }

  const counts: Record<Condition, number> = {
    'terang-tajam': 0,
    'terang-kabur': 0,
    'gelap-tajam': 0,
    'gelap-kabur': 0,
  }
  points?.ids.forEach((_, i) => {
    counts[conditionOf(points.brightness[i]!, points.blur[i]!, limits)] += 1
  })
  const total = points?.ids.length ?? 0

  return (
    <div className="space-y-6">
      <p className="max-w-2xl text-sm text-muted">
        Setiap gambar diukur kecerahan dan blurnya. Dua batas di bawah membaginya menjadi empat kondisi, yang dipakai
        untuk filter galeri dan mAP per kondisi. Batas ini sebaiknya ditetapkan sekali, sebelum training pertama.
      </p>
      <ErrorNote>{error}</ErrorNote>
      {job ? (
        <div className="flex items-center gap-3 text-sm" role="status">
          <progress className="w-60 accent-accent" value={job.progress} />
          Mengukur gambar {Math.round(job.progress * 100)}%
          <Button onClick={() => void api(`/jobs/${job.id}/cancel`, { method: 'POST' }).catch(() => undefined)}>
            Batalkan
          </Button>
        </div>
      ) : (
        project.unmeasured > 0 && (
          <div className="flex flex-wrap items-center gap-3 text-sm">
            {project.unmeasured} gambar lama belum diukur.
            <Button variant="primary" onClick={() => void measureAll()}>
              Ukur sekarang
            </Button>
          </div>
        )
      )}

      {points && total === 0 && !project.unmeasured && <p className="text-muted">Belum ada gambar di proyek ini.</p>}
      {points && total > 0 && (
        <div className="grid gap-8 lg:grid-cols-[3fr_2fr]">
          <div>
            <Scatter points={points} limits={limits} />
            <div className="mt-3 space-y-2 text-sm">
              <Limit
                label="Gelap jika kecerahan di bawah"
                value={limits.dark}
                min={0}
                max={255}
                step={1}
                onChange={(dark) => setLimits({ ...limits, dark })}
                onCommit={() => void save(limits)}
              />
              <Limit
                label="Kabur jika blur di atas"
                value={limits.blur}
                min={0}
                max={1}
                step={0.01}
                onChange={(blur) => setLimits({ ...limits, blur })}
                onCommit={() => void save(limits)}
              />
            </div>
          </div>
          <ul className="divide-y divide-line border-y border-line">
            {CONDITIONS.map((condition) => (
              <li key={condition} className="py-3">
                <a
                  href={`#/proyek/${project.id}?condition=${condition}`}
                  className="flex items-baseline justify-between gap-3 hover:underline"
                >
                  <span className="font-medium">{CONDITION_LABEL[condition]}</span>
                  <span className="text-sm text-muted tabular-nums">
                    {counts[condition]} gambar ({Math.round((counts[condition] / total) * 100)}%)
                  </span>
                </a>
                <div className="mt-2 flex h-14 gap-1.5 overflow-hidden">
                  {samples[condition]?.map((image) => (
                    <img key={image.id} src={imageUrl(image, 'thumbnail')} alt="" className="h-14 rounded-sm" />
                  ))}
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

function Limit(props: {
  label: string
  value: number
  min: number
  max: number
  step: number
  onChange: (value: number) => void
  onCommit: () => void
}) {
  return (
    <label className="flex flex-wrap items-center gap-3">
      <span className="w-56">{props.label}</span>
      <input
        type="range"
        className="min-w-40 flex-1 accent-accent"
        min={props.min}
        max={props.max}
        step={props.step}
        value={props.value}
        onChange={(event) => props.onChange(Number(event.target.value))}
        onPointerUp={props.onCommit}
        onKeyUp={props.onCommit}
        onBlur={props.onCommit}
      />
      <span className="w-10 text-right tabular-nums">{props.step < 1 ? props.value.toFixed(2) : props.value}</span>
    </label>
  )
}

/** Canvas, bukan SVG: proyek video bisa memuat puluhan ribu titik. */
function Scatter({ points, limits }: { points: Points; limits: Limits }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [width, setWidth] = useState(0)

  useEffect(() => {
    const element = canvas.current!.parentElement!
    const observer = new ResizeObserver(() => setWidth(element.clientWidth))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const element = canvas.current!
    const scheme = window.matchMedia('(prefers-color-scheme: dark)')
    function draw() {
      if (!width) return
      const ratio = window.devicePixelRatio
      element.width = width * ratio
      element.height = HEIGHT * ratio
      const context = element.getContext('2d')
      if (!context) return
      const style = getComputedStyle(element)
      const color = (name: string) => style.getPropertyValue(name).trim()
      const x = (brightness: number) => PAD.left + (brightness / 255) * (width - PAD.left - PAD.right)
      const y = (blur: number) => PAD.top + blur * (HEIGHT - PAD.top - PAD.bottom)
      context.scale(ratio, ratio)
      context.font = `12px ${style.fontFamily}`
      context.strokeStyle = color('--line')
      context.fillStyle = color('--muted')
      context.lineWidth = 1
      context.textAlign = 'center'
      for (const value of [0, 50, 100, 150, 200, 250]) context.fillText(String(value), x(value), HEIGHT - PAD.bottom + 16)
      context.fillText('Kecerahan (gelap ke terang)', x(127), HEIGHT - 6)
      context.textAlign = 'right'
      for (const value of [0, 0.25, 0.5, 0.75, 1]) {
        context.fillText(String(value), PAD.left - 8, y(value) + 4)
        context.beginPath()
        context.moveTo(PAD.left, y(value))
        context.lineTo(width - PAD.right, y(value))
        context.stroke()
      }
      context.save()
      context.translate(11, y(0.5))
      context.rotate(-Math.PI / 2)
      context.textAlign = 'center'
      context.fillText('Blur (kabur ke tajam)', 0, 0)
      context.restore()

      context.fillStyle = color('--ink')
      context.globalAlpha = points.ids.length > 2000 ? 0.25 : 0.5
      points.ids.forEach((_, i) => {
        context.beginPath()
        context.arc(x(points.brightness[i]!), y(points.blur[i]!), 2.5, 0, 7)
        context.fill()
      })
      context.globalAlpha = 1

      context.strokeStyle = color('--accent')
      context.lineWidth = 2
      context.beginPath()
      context.moveTo(x(limits.dark), PAD.top)
      context.lineTo(x(limits.dark), HEIGHT - PAD.bottom)
      context.moveTo(PAD.left, y(limits.blur))
      context.lineTo(width - PAD.right, y(limits.blur))
      context.stroke()

      context.fillStyle = color('--accent')
      const [left, right] = [PAD.left + 6, width - PAD.right - 6]
      const [top, bottom] = [PAD.top + 14, HEIGHT - PAD.bottom - 8]
      context.textAlign = 'left'
      context.fillText(CONDITION_LABEL['gelap-tajam'], left, top)
      context.fillText(CONDITION_LABEL['gelap-kabur'], left, bottom)
      context.textAlign = 'right'
      context.fillText(CONDITION_LABEL['terang-tajam'], right, top)
      context.fillText(CONDITION_LABEL['terang-kabur'], right, bottom)
    }
    draw()
    scheme.addEventListener('change', draw)
    return () => scheme.removeEventListener('change', draw)
  }, [points, limits, width])

  return (
    <canvas
      ref={canvas}
      role="img"
      aria-label={`Sebaran kecerahan dan blur ${points.ids.length} gambar`}
      style={{ width: '100%', height: HEIGHT }}
    />
  )
}
