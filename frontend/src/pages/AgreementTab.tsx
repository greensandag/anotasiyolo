import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  api,
  CONDITION_LABEL,
  CONDITIONS,
  imageUrl,
  messageOf,
  type Agreement,
  type Project,
  type RelabelItem,
  type Round,
} from '../api'
import { Button, ConfirmDialog, Dialog, ErrorNote, inputStyle } from '../ui'

/** Target awal dari pedoman, sama dengan MIN_* di backend/app/guide.py. */
const TARGETS = [
  ['f1', 'F1', 0.8, 'Perjelas aturan untuk objek kecil dan objek yang berdekatan.'],
  ['mean_iou', 'IoU rata-rata', 0.7, 'Latih ulang cara merapatkan kotak ke tepi kerusakan.'],
  ['kappa', 'Kappa', 0.6, 'Perjelas batas antar kelas, atau gabungkan kelas yang sering tertukar.'],
] as const

const number = (value: number | null) => (value === null ? 'n/a' : value.toFixed(2).replace('.', ','))

export function AgreementTab({ project }: { project: Project }) {
  const [rounds, setRounds] = useState<Round[] | null>(null)
  const [error, setError] = useState('')
  const [annotator, setAnnotator] = useState('')
  const [percent, setPercent] = useState(10)
  const [removing, setRemoving] = useState<Round | null>(null)

  const load = useCallback(
    () =>
      api<Round[]>(`/projects/${project.id}/rounds`)
        .then(setRounds)
        .catch((reason: unknown) => setError(messageOf(reason))),
    [project.id],
  )
  useEffect(() => {
    void load()
  }, [load])

  const ready = (project.status_counts.done ?? 0) + (project.status_counts.no_objects ?? 0)

  async function create(event: FormEvent) {
    event.preventDefault()
    setError('')
    try {
      await api(`/projects/${project.id}/rounds`, { json: { annotator, percent } })
      setAnnotator('')
      await load()
    } catch (reason) {
      setError(messageOf(reason))
    }
  }
  async function remove(round: Round) {
    setRemoving(null)
    try {
      await api(`/projects/${project.id}/rounds/${round.round}`, { method: 'DELETE' })
      await load()
    } catch (reason) {
      setError(messageOf(reason))
    }
  }

  return (
    <div className="max-w-4xl space-y-6">
      <p className="max-w-2xl text-sm text-muted">
        Sebagian gambar yang sudah selesai dilabeli ulang tanpa melihat label pertamanya, lalu keduanya dibandingkan.
        Kalau dilabeli orang yang sama, beri jeda minimal seminggu supaya tidak mengandalkan ingatan. Lebih kuat lagi
        jika dilabeli orang lain.
      </p>
      <form onSubmit={create} className="flex flex-wrap items-end gap-3 text-sm">
        <label>
          Nama pelabel
          <input
            className={`${inputStyle} mt-1 block w-56`}
            maxLength={100}
            value={annotator}
            onChange={(event) => setAnnotator(event.target.value)}
          />
        </label>
        <label>
          Bagian gambar (%)
          <input
            type="number"
            min={1}
            max={100}
            className={`${inputStyle} mt-1 block w-24`}
            value={percent}
            onChange={(event) => setPercent(Math.round(Number(event.target.value)))}
          />
        </label>
        <Button
          type="submit"
          variant="primary"
          disabled={!annotator.trim() || ready < 2 || percent < 1 || percent > 100}
        >
          Buat uji
        </Button>
        <span className="pb-1.5 text-muted">
          {ready < 2 ? 'Dibutuhkan minimal 2 gambar selesai.' : `Diambil acak dari ${ready} gambar selesai, merata per kondisi.`}
        </span>
      </form>
      <ErrorNote>{error}</ErrorNote>
      {rounds?.map((round) => (
        <RoundView key={round.round} project={project} round={round} onRemove={() => setRemoving(round)} />
      ))}
      {removing && (
        <ConfirmDialog
          title={`Hapus uji ${removing.round}?`}
          action="Hapus uji"
          onClose={() => setRemoving(null)}
          onConfirm={() => void remove(removing)}
        >
          Semua label ulang dari {removing.annotator} terhapus permanen. Anotasi asli tidak berubah.
        </ConfirmDialog>
      )}
    </div>
  )
}

function RoundView({ project, round, onRemove }: { project: Project; round: Round; onRemove: () => void }) {
  const [viewing, setViewing] = useState<RelabelItem | null>(null)
  const finished = round.items.filter((item) => item.finished)
  const waiting = round.items.find((item) => !item.finished)
  const differing = finished
    .filter((item) => item.only_first! + item.only_second! > 0)
    .sort((a, b) => b.only_first! + b.only_second! - (a.only_first! + a.only_second!))
  const rows: [string, Agreement][] = [
    ['Semua', round.overall],
    ...CONDITIONS.flatMap((condition): [string, Agreement][] => {
      const item = round.by_condition[condition]
      return item ? [[CONDITION_LABEL[condition], item]] : []
    }),
  ]
  return (
    <section className="rounded-md border border-line bg-panel p-5" aria-label={`Uji ${round.round}`}>
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-lg font-semibold">
          Uji {round.round}: {round.annotator}
        </h2>
        <span className="text-sm text-muted tabular-nums">
          {new Date(round.created_at).toLocaleDateString('id-ID', { dateStyle: 'long' })}, {finished.length}/
          {round.items.length} gambar selesai
        </span>
        <span className="ml-auto flex gap-2">
          {waiting && (
            <a
              href={`#/proyek/${project.id}/uji/${waiting.id}`}
              className="rounded border border-ink bg-ink px-3 py-1.5 text-sm font-medium text-panel hover:opacity-85"
            >
              {finished.length ? 'Lanjutkan melabeli' : 'Mulai melabeli'}
            </a>
          )}
          {finished.length > 0 && (
            <a
              href={`/api/projects/${project.id}/rounds/${round.round}.csv`}
              download
              className="rounded border border-line px-3 py-1.5 text-sm font-medium hover:border-ink"
            >
              Unduh CSV
            </a>
          )}
          <Button variant="quiet" onClick={onRemove}>
            Hapus
          </Button>
        </span>
      </div>
      {finished.length > 0 && (
        <>
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-sm tabular-nums">
              <thead className="text-muted">
                <tr>
                  {['Kondisi', 'Gambar', 'Cocok', 'Hanya label 1', 'Hanya label 2', 'F1', 'IoU rata-rata', 'Kelas sama', 'Kappa'].map(
                    (title, index) => (
                      <th key={title} className={`pb-1 font-normal ${index ? 'text-right' : 'text-left'}`}>
                        {title}
                      </th>
                    ),
                  )}
                </tr>
              </thead>
              <tbody>
                {rows.map(([name, item]) => (
                  <tr key={name} className="border-t border-line">
                    <td className="py-1.5">{name}</td>
                    <td className="text-right">{item.images}</td>
                    <td className="text-right">{item.matched}</td>
                    <td className="text-right">{item.only_first}</td>
                    <td className="text-right">{item.only_second}</td>
                    <td className="text-right font-medium">
                      {number(item.f1)}
                      {item.interval && (
                        <span className="block text-xs font-normal text-muted">
                          {number(item.interval[0])} sampai {number(item.interval[1])}
                        </span>
                      )}
                    </td>
                    <td className="text-right">{number(item.mean_iou)}</td>
                    <td className="text-right">{item.class_agreement === null ? 'n/a' : `${Math.round(item.class_agreement * 100)}%`}</td>
                    <td className="text-right">{number(item.kappa)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs text-muted">
            Dua box dianggap cocok jika IoU minimal {number(round.match_iou)}. Objek bertanda ragu tidak dihitung. Rentang di
            bawah F1 adalah selang kepercayaan 95% (bootstrap per gambar). Kappa hanya menilai kelas objek yang cocok, dan
            butuh minimal dua kelas.
          </p>
          {project.guide && (
            <ul className="mt-3 space-y-1 text-sm" aria-label="Target pedoman">
              {TARGETS.map(([key, name, target, advice]) => {
                const value = round.overall[key]
                if (value === null) return null
                return (
                  <li key={key}>
                    <span className={`font-medium ${value >= target ? 'text-good' : 'text-bad'}`}>
                      {name} {value >= target ? 'memenuhi target' : 'di bawah target'} {number(target)}.
                    </span>
                    {value < target && ` ${advice}`}
                  </li>
                )
              })}
            </ul>
          )}
          {differing.length > 0 && (
            <div className="mt-4">
              <h3 className="mb-2 text-sm font-medium">Gambar yang labelnya berbeda</h3>
              <ul className="max-h-60 divide-y divide-line overflow-auto border-y border-line text-sm">
                {differing.map((item) => (
                  <li key={item.id} className="flex items-center gap-3 py-1.5">
                    <span className="min-w-0 flex-1 truncate">{item.file_name}</span>
                    <span className="text-muted tabular-nums">
                      {item.only_first} hanya di label 1, {item.only_second} hanya di label 2
                    </span>
                    <Button className="!py-0.5" onClick={() => setViewing(item)}>
                      Bandingkan
                    </Button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
      {viewing && (
        <Dialog title={viewing.file_name} onClose={() => setViewing(null)} wide>
          <Comparison item={viewing} />
          <div className="mt-4 flex justify-between gap-2">
            <a
              href={`#/proyek/${project.id}/gambar/${viewing.image_id}?`}
              className="rounded border border-line px-3 py-1.5 text-sm font-medium hover:border-ink"
            >
              Perbaiki label asli
            </a>
            <Button variant="primary" autoFocus onClick={() => setViewing(null)}>
              Tutup
            </Button>
          </div>
        </Dialog>
      )}
    </section>
  )
}

const FIRST = '#1f9bff'
const SECOND = '#ffb000'

function Comparison({ item }: { item: RelabelItem }) {
  return (
    <>
      <p className="mb-2 flex flex-wrap gap-x-5 text-sm">
        <span>
          <span className="mr-1.5 inline-block size-3 border-2" style={{ borderColor: FIRST }} />
          Label 1
        </span>
        <span>
          <span className="mr-1.5 inline-block size-3 border-2 border-dashed" style={{ borderColor: SECOND }} />
          Label 2
        </span>
      </p>
      <svg viewBox={`0 0 ${item.width} ${item.height}`} className="max-h-[65vh] w-full" role="img" aria-label="Perbandingan label">
        <image href={imageUrl({ id: item.image_id, sha256: item.sha256 }, 'file')} width={item.width} height={item.height} />
        {item.first.map((box, index) => (
          <rect key={`1-${index}`} x={box.x} y={box.y} width={box.w} height={box.h} fill="none" stroke={FIRST} strokeWidth={3} vectorEffect="non-scaling-stroke" />
        ))}
        {item.second.map((box, index) => (
          <rect key={`2-${index}`} x={box.x} y={box.y} width={box.w} height={box.h} fill="none" stroke={SECOND} strokeWidth={3} strokeDasharray="7 5" vectorEffect="non-scaling-stroke" />
        ))}
      </svg>
    </>
  )
}
