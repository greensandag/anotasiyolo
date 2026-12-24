import { useEffect, useState } from 'react'
import {
  api,
  CONDITION_LABEL,
  CONDITIONS,
  messageOf,
  STATUS_LABEL,
  waitForJob,
  type ExportReport,
  type Job,
  type Project,
  type Status,
} from '../api'
import { Button, ErrorNote, inputStyle } from '../ui'

const SPLITS = ['train', 'val', 'test'] as const

export function ExportTab({ project }: { project: Project }) {
  const [ratio, setRatio] = useState({ train: 70, val: 20, test: 10 })
  const [seed, setSeed] = useState(42)
  const [mode, setMode] = useState<'ratio' | 'source' | 'plan'>(
    project.guide ? 'plan' : project.has_source_split ? 'source' : 'ratio',
  )
  const [target, setTarget] = useState<'zip' | 'folder'>('zip')
  const [folder, setFolder] = useState('')
  const [tiling, setTiling] = useState(project.guide !== null)
  const [tile, setTile] = useState({ size: 640, overlap: 20, visible: 30, empty: 10 })
  const [job, setJob] = useState<Job | null>(null)
  const [starting, setStarting] = useState(false)
  const busy = starting || job !== null
  const [error, setError] = useState('')
  const [report, setReport] = useState<ExportReport | null>(null)

  const ready = (project.status_counts.done ?? 0) + (project.status_counts.no_objects ?? 0)
  const waiting = project.images - ready
  const sum = ratio.train + ratio.val + ratio.test
  const problem =
    mode === 'ratio' && sum !== 100
      ? `Jumlah rasio harus 100, sekarang ${sum}.`
      : mode === 'ratio' && (ratio.train < 1 || ratio.val < 1)
        ? 'Train dan val wajib terisi, karena Ultralytics membutuhkan keduanya.'
        : tiling && (tile.size < 160 || tile.size > 4096)
          ? 'Ukuran tile harus 160 sampai 4096 piksel.'
          : tiling && (tile.overlap < 0 || tile.overlap > 50)
            ? 'Tumpang tindih harus 0 sampai 50 persen.'
            : tiling && (tile.visible < 1 || tile.visible > 100)
              ? 'Batas terlihat harus 1 sampai 100 persen.'
              : tiling && (tile.empty < 0 || tile.empty > 1000)
                ? 'Tile kosong harus 0 sampai 1000 persen.'
                : ''

  async function follow(started: Job) {
    const result = await waitForJob(started, setJob)
    if (result.state === 'failed') setError(result.message)
    if (result.state === 'done') setReport(result.result as ExportReport)
  }

  useEffect(() => {
    // Ekspor tetap berjalan walau halaman ini sempat ditutup.
    void api<Job[]>(`/projects/${project.id}/jobs`)
      .then((jobs) => jobs.find((running) => running.kind === 'export'))
      .then((running) => running && follow(running))
      .catch((reason: unknown) => setError(messageOf(reason)))
      .finally(() => setJob(null))
  }, [project.id])

  async function run() {
    setStarting(true)
    setError('')
    setReport(null)
    try {
      const options = {
        ...(mode === 'ratio' ? ratio : {}),
        ...(tiling ? { tile: tile.size, overlap: tile.overlap, min_visible: tile.visible, empty_tiles: tile.empty } : {}),
        seed,
        split_mode: mode,
        target,
        folder,
      }
      await follow(await api<Job>(`/projects/${project.id}/export`, { json: options }))
    } catch (reason) {
      setError(messageOf(reason))
    }
    setJob(null)
    setStarting(false)
  }

  return (
    <div className="max-w-2xl space-y-7">
      <p>
        <strong className="font-semibold">{ready} gambar siap diekspor</strong> (selesai atau tanpa objek).
        {waiting > 0 && <span className="text-muted"> {waiting} gambar lain tidak ikut.</span>}
      </p>

      <fieldset className="space-y-3">
        <legend className="mb-2 font-medium">Pembagian data</legend>
        <p className="text-sm text-muted">
          Semua frame dari satu video, dan semua gambar dalam satu kelompok, selalu masuk ke split yang sama.
        </p>
        <label className="flex items-start gap-2 text-sm">
          <input type="radio" className="mt-0.5 accent-accent" checked={mode === 'plan'} onChange={() => setMode('plan')} />
          <span>
            Menurut rencana petak
            <span className="block text-muted">
              {project.splits_locked ? 'Pembagiannya sudah dikunci' : 'Pembagiannya belum dikunci'} di{' '}
              <a className="underline" href={`#/proyek/${project.id}/petak`}>
                tab Petak
              </a>
              . Video uji ketahanan diekspor terpisah.
            </span>
          </span>
        </label>
        {project.has_source_split && (
          <label className="flex items-start gap-2 text-sm">
            <input type="radio" className="mt-0.5 accent-accent" checked={mode === 'source'} onChange={() => setMode('source')} />
            <span>
              Pertahankan split dari dataset yang diimpor
              <span className="block text-muted">Gambar tanpa split asal masuk ke train.</span>
            </span>
          </label>
        )}
        <label className="flex items-center gap-2 text-sm">
          <input type="radio" className="accent-accent" checked={mode === 'ratio'} onChange={() => setMode('ratio')} />
          Acak menurut rasio
        </label>
        {mode === 'ratio' && (
          <div className="flex flex-wrap gap-4">
            {SPLITS.map((name) => (
              <label key={name} className="text-sm">
                {name} (%)
                <input
                  type="number"
                  min={name === 'test' ? 0 : 1}
                  max={99}
                  className={`${inputStyle} mt-1 block w-24`}
                  value={ratio[name]}
                  onChange={(event) => setRatio({ ...ratio, [name]: Math.round(Number(event.target.value)) })}
                />
              </label>
            ))}
            <label className="text-sm">
              Seed
              <input
                type="number"
                min={0}
                className={`${inputStyle} mt-1 block w-28`}
                value={seed}
                onChange={(event) => setSeed(Math.max(0, Math.round(Number(event.target.value))))}
              />
            </label>
          </div>
        )}
        <ErrorNote>{problem}</ErrorNote>
      </fieldset>

      <fieldset className="space-y-3">
        <legend className="mb-2 font-medium">Potong menjadi tile</legend>
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-0.5 accent-accent"
            checked={tiling}
            onChange={(event) => setTiling(event.target.checked)}
          />
          <span>
            Potong gambar besar
            <span className="block text-muted">
              Untuk objek kecil di gambar beresolusi tinggi. Labelnya ikut dipotong. Gambar yang lebih kecil dari tile
              tidak berubah.
            </span>
          </span>
        </label>
        {tiling && (
          <div className="grid max-w-lg gap-3 sm:grid-cols-2">
            {(
              [
                ['size', 'Ukuran tile (piksel)', 'Samakan dengan imgsz saat training.'],
                ['overlap', 'Tumpang tindih (%)', 'Supaya objek di tepi tetap utuh di salah satu tile.'],
                ['visible', 'Batas terlihat (%)', 'Potongan objek yang lebih kecil dari ini tidak dilabeli.'],
                ['empty', 'Tile kosong di train (%)', 'Dari jumlah tile berisi. Val dan test selalu lengkap.'],
              ] as const
            ).map(([key, label, hint]) => (
              <label key={key} className="text-sm">
                {label}
                <input
                  type="number"
                  min={0}
                  className={`${inputStyle} mt-1 block w-28`}
                  value={tile[key]}
                  onChange={(event) => setTile({ ...tile, [key]: Math.round(Number(event.target.value)) })}
                />
                <span className="mt-1 block text-xs text-muted">{hint}</span>
              </label>
            ))}
          </div>
        )}
      </fieldset>

      <fieldset className="space-y-3">
        <legend className="mb-2 font-medium">Tujuan</legend>
        <label className="flex items-center gap-2 text-sm">
          <input type="radio" className="accent-accent" checked={target === 'zip'} onChange={() => setTarget('zip')} />
          File ZIP
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="radio" className="accent-accent" checked={target === 'folder'} onChange={() => setTarget('folder')} />
          Folder di komputer ini
        </label>
        {target === 'folder' && (
          <input
            className={`${inputStyle} w-full`}
            aria-label="Alamat folder tujuan"
            placeholder="D:\dataset\bangunan-yolo26 (folder baru atau kosong)"
            value={folder}
            onChange={(event) => setFolder(event.target.value)}
          />
        )}
      </fieldset>

      <div className="flex items-center gap-3">
        <Button
          variant="primary"
          disabled={busy || !!problem || ready < 2 || (target === 'folder' && !folder.trim())}
          onClick={() => void run()}
        >
          Ekspor dataset
        </Button>
        {job && (
          <span role="status" className="flex items-center gap-3 text-sm text-muted">
            <progress className="w-48 accent-accent" value={job.progress} />
            {Math.round(job.progress * 100)}%
            <Button onClick={() => void api(`/jobs/${job.id}/cancel`, { method: 'POST' }).catch(() => undefined)}>
              Batalkan
            </Button>
          </span>
        )}
        {ready < 2 && <span className="text-sm text-muted">Dibutuhkan minimal 2 gambar siap.</span>}
      </div>
      <ErrorNote>{error}</ErrorNote>
      {report && <Result report={report} />}
    </div>
  )
}

const stateLabel = { ok: 'Lulus', failed: 'Gagal', skipped: 'Dilewati' }
const stateStyle = { ok: 'text-good', failed: 'text-bad', skipped: 'text-muted' }

function Result({ report }: { report: ExportReport }) {
  const isZip = report.location?.startsWith('/api/')
  const yaml = isZip || !report.location ? 'data.yaml' : `"${report.location}${report.location.includes('\\') ? '\\' : '/'}data.yaml"`
  return (
    <section className="space-y-4 rounded-md border border-line bg-panel p-5 text-sm" aria-label="Hasil ekspor">
      <h2 className={`text-lg font-semibold ${report.ok ? '' : 'text-bad'}`}>
        {report.ok ? 'Dataset siap dipakai' : 'Ekspor dihentikan'}
      </h2>
      {report.errors.length > 0 && (
        <ul className="max-h-60 space-y-1 overflow-auto text-bad">
          {report.errors.map((message, index) => (
            <li key={index}>{message}</li>
          ))}
        </ul>
      )}
      <table className="w-full max-w-sm tabular-nums">
        <thead className="text-left text-muted">
          <tr>
            <th className="font-normal">Split</th>
            <th className="text-right font-normal">Gambar</th>
            <th className="text-right font-normal">Objek</th>
            <th className="text-right font-normal">Sumber</th>
          </tr>
        </thead>
        <tbody>
          {SPLITS.map((name) => (
            <tr key={name} className="border-t border-line">
              <td className="py-1.5">{name}</td>
              <td className="text-right">{report.splits[name].images}</td>
              <td className="text-right">{report.splits[name].objects}</td>
              <td className="text-right">{report.splits[name].groups}</td>
            </tr>
          ))}
          {report.splits.ketahanan && (
            <tr className="border-t border-line">
              <td className="py-1.5">uji ketahanan</td>
              <td className="text-right">{report.splits.ketahanan.images}</td>
              <td className="text-right">{report.splits.ketahanan.objects}</td>
              <td className="text-right">{report.splits.ketahanan.groups}</td>
            </tr>
          )}
        </tbody>
      </table>
      {report.conditions.test && (
        <table className="w-full max-w-lg tabular-nums">
          <thead className="text-left text-muted">
            <tr>
              <th className="font-normal">{report.tile ? 'Tile per kondisi' : 'Gambar per kondisi'}</th>
              {SPLITS.map((name) => (
                <th key={name} className="text-right font-normal">
                  {name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {CONDITIONS.map((condition) => (
              <tr key={condition} className="border-t border-line">
                <td className="py-1.5">{CONDITION_LABEL[condition]}</td>
                {SPLITS.map((name) => (
                  <td key={name} className="text-right">
                    {report.conditions[name]?.[condition] ?? 0}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {Object.keys(report.skipped).length > 0 && (
        <p className="text-muted">
          Tidak ikut:{' '}
          {Object.entries(report.skipped)
            .map(([status, count]) => `${count} ${STATUS_LABEL[status as Status].toLowerCase()}`)
            .join(', ')}
          .
        </p>
      )}
      <ul className="space-y-1">
        {report.checks.map((check) => (
          <li key={check.name}>
            {check.name}: <span className={`font-medium ${stateStyle[check.state]}`}>{stateLabel[check.state]}</span>
            <span className="text-muted">. {check.detail}</span>
          </li>
        ))}
      </ul>
      {report.warnings.length > 0 && (
        <ul className="space-y-1 border-l-2 border-[#d99a1c] pl-3">
          {report.warnings.map((message) => (
            <li key={message}>{message}</li>
          ))}
        </ul>
      )}
      {report.ok && (
        <>
          {isZip ? (
            <a
              href={report.location!}
              download
              className="inline-block rounded border border-ink bg-ink px-3 py-1.5 font-medium text-panel hover:opacity-85"
            >
              Unduh ZIP
            </a>
          ) : (
            <p className="break-all">Tersimpan di {report.location}</p>
          )}
          <div>
            <p className="mb-1 text-muted">{isZip ? 'Ekstrak, lalu dari folder itu jalankan:' : 'Untuk training:'}</p>
            <code className="block rounded bg-canvas p-3 break-all select-all">
              yolo detect train data={yaml} model=yolo26n.pt epochs=100 imgsz={report.tile || 640}
            </code>
            <p className="mt-3 mb-1 text-muted">
              Setelah training, dari folder dataset, untuk mAP pada gambar utuh di split test. Angka ini yang dilaporkan:
            </p>
            <code className="block rounded bg-canvas p-3 break-all select-all">
              python evaluasi_gambar_utuh.py --model best.pt --imgsz {report.tile || 640}
            </code>
            <p className="mt-3 mb-1 text-muted">
              Untuk mAP per {report.tile ? 'tile' : 'gambar'} menurut kondisi:
            </p>
            <code className="block rounded bg-canvas p-3 break-all select-all">
              python evaluasi_per_kondisi.py --model best.pt --imgsz {report.tile || 640}
            </code>
          </div>
        </>
      )}
    </section>
  )
}
