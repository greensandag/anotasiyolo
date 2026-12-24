import { useState } from 'react'
import { api, messageOf, waitForJob, type Job, type LabelClass, type Timeline } from '../api'
import { Button, ConfirmDialog, Dialog, ErrorNote, inputStyle } from '../ui'
import type { Ghost } from './Canvas'
import { newTrack, useEditor } from './store'

interface Props {
  videoId: number
  imageId: number
  timeline: Timeline
  classes: LabelClass[]
  index: number
  ghosts: Ghost[]
  /** Usulan posisi masih dihitung. */
  locating: boolean
  onAcceptAll: () => void
  job: Job | null
  message: string
  frames: number
  onFrames: (frames: number) => void
  onFollow: () => void
}

/** Jalankan pelacakan dan muat ulang layar setelahnya. */
export async function followTrack(
  options: { videoId: number; imageId: number; track: number; frames: number },
  onJob: (job: Job | null) => void,
): Promise<string> {
  try {
    await useEditor.getState().flush()
    if (useEditor.getState().save !== 'saved') return 'Simpan dulu perubahan di frame ini'
    const job = await api<Job>(`/videos/${options.videoId}/tracks/${options.track}/follow`, {
      json: { image_id: options.imageId, frames: options.frames },
    })
    const result = await waitForJob(job, onJob)
    await useEditor.getState().reload()
    return result.state === 'cancelled' ? 'Pelacakan dibatalkan' : result.message
  } catch (reason) {
    return messageOf(reason)
  } finally {
    onJob(null)
  }
}

export function TrackPanel(props: Props) {
  const { boxes, selected } = useEditor()
  const [error, setError] = useState('')
  const [dialog, setDialog] = useState<'end' | 'delete' | 'merge' | null>(null)
  const { videoId, imageId, timeline, classes, index, ghosts, job } = props
  const box = selected.length === 1 ? boxes.find((item) => item.id === selected[0]) : undefined
  const track = timeline.tracks.find((item) => item.track === box?.track)
  const number = (value: number) => timeline.tracks.findIndex((item) => item.track === value) + 1
  const nameOf = (classId: number) => classes.find((label) => label.id === classId)?.name ?? ''

  async function change(path: string, options: { method?: string; json?: unknown }) {
    setDialog(null)
    setError('')
    try {
      const editor = useEditor.getState()
      await editor.flush()
      await api(`/videos/${videoId}/tracks/${path}`, options)
      await editor.reload()
    } catch (reason) {
      setError(messageOf(reason))
    }
  }

  const before = track ? track.ranges[0]![0] < index : false
  const after = track ? track.ranges.at(-1)![1] : 0
  // Dua track yang pernah muncul di frame yang sama pasti dua objek berbeda.
  const partners = track
    ? timeline.tracks.filter(
        (other) =>
          other !== track &&
          !other.ranges.some(([a, b]) => track.ranges.some(([c, d]) => a <= d && c <= b)),
      )
    : []

  return (
    <section className="space-y-2 border-t border-line p-3">
      {props.locating && (
        <p role="status" className="text-muted" data-testid="locating">
          Mencari posisi kotak dari frame sebelumnya
        </p>
      )}
      {ghosts.length > 0 && (
        <div>
          <h2 className="font-medium">Belum diteruskan</h2>
          <p className="mb-1 text-xs text-muted">
            Dari frame sebelumnya (garis putus-putus). Klik kotaknya untuk menerima.
            {ghosts.some((ghost) => !ghost.found) && ' Yang bertanda ? tidak ketemu, jadi masih di posisi lama.'}
          </p>
          <ul className="max-h-28 overflow-auto">
            {ghosts.map((ghost) => (
              <li key={ghost.track} className="flex items-center gap-1 py-0.5">
                <span className="min-w-0 flex-1 truncate">
                  {number(ghost.track)}. {nameOf(ghost.class_id)}
                  {!ghost.found && <span title="Posisinya tidak ketemu di frame ini"> ?</span>}
                </span>
                <Button className="!px-2 !py-0.5 !text-xs" onClick={() => useEditor.getState().adopt([ghost])}>
                  Masih ada
                </Button>
                <Button
                  className="!px-2 !py-0.5 !text-xs"
                  onClick={() => void change(`${ghost.track}/end`, { json: { image_id: imageId } })}
                >
                  Sudah hilang
                </Button>
              </li>
            ))}
          </ul>
          {ghosts.length > 1 && (
            <Button title="F" className="mt-1 w-full" onClick={props.onAcceptAll}>
              Semua masih ada (F)
            </Button>
          )}
        </div>
      )}

      {job ? (
        <div className="flex items-center gap-2" role="status">
          <progress className="min-w-0 flex-1 accent-accent" value={job.progress} />
          <span className="tabular-nums">{Math.round(job.progress * 100)}%</span>
          <Button onClick={() => void api(`/jobs/${job.id}/cancel`, { method: 'POST' }).catch(() => undefined)}>
            Batalkan
          </Button>
        </div>
      ) : (
        track &&
        box && (
          <div>
            <h2 className="font-medium">
              Track {number(track.track)}. {nameOf(track.class_id)}
            </h2>
            <p className="mb-2 text-xs text-muted">
              Frame {track.ranges[0]![0] + 1} sampai {after + 1}.{' '}
              {box.keyframe ? 'Frame ini keyframe.' : 'Box di frame ini hasil interpolasi.'}
            </p>
            <div className="mb-1.5 flex items-center gap-1.5">
              <Button variant="primary" title="T" className="flex-1" onClick={props.onFollow}>
                Ikuti otomatis (T)
              </Button>
              <input
                type="number"
                min={1}
                max={1000}
                aria-label="Jumlah frame yang diikuti"
                className={`${inputStyle} w-16 !px-2`}
                value={props.frames}
                onChange={(event) => props.onFrames(Math.min(1000, Math.max(1, Math.round(Number(event.target.value)))))}
              />
              <span className="text-xs text-muted">frame</span>
            </div>
            <div className="grid grid-cols-2 gap-1.5">
              <Button disabled={!before} onClick={() => setDialog('end')}>
                Hilang di sini
              </Button>
              <Button
                disabled={!before}
                onClick={() =>
                  void change(`${track.track}/split`, { json: { image_id: imageId, new_track: newTrack() } })
                }
              >
                Pisah di sini
              </Button>
              <Button disabled={!partners.length} onClick={() => setDialog('merge')}>
                Gabung
              </Button>
              <Button variant="danger" onClick={() => setDialog('delete')}>
                Hapus track
              </Button>
            </div>
          </div>
        )
      )}
      {props.message && !job && <p role="status">{props.message}</p>}
      <ErrorNote>{error}</ErrorNote>

      {dialog === 'end' && track && (
        <ConfirmDialog
          title="Objek hilang mulai frame ini?"
          action="Akhiri track"
          onClose={() => setDialog(null)}
          onConfirm={() => void change(`${track.track}/end`, { json: { image_id: imageId } })}
        >
          Box track ini dari frame {index + 1} sampai {after + 1} dihapus. Ini tidak bisa dibatalkan dengan Ctrl+Z.
        </ConfirmDialog>
      )}
      {dialog === 'delete' && track && (
        <ConfirmDialog
          title="Hapus track ini?"
          action="Hapus track"
          onClose={() => setDialog(null)}
          onConfirm={() => void change(String(track.track), { method: 'DELETE' })}
        >
          Objek ini dihapus dari semua frame. Ini tidak bisa dibatalkan dengan Ctrl+Z.
        </ConfirmDialog>
      )}
      {dialog === 'merge' && track && (
        <MergeDialog
          options={partners.map((other) => ({
            track: other.track,
            label: `${number(other.track)}. ${nameOf(other.class_id)}, frame ${other.ranges[0]![0] + 1} sampai ${other.ranges.at(-1)![1] + 1}`,
          }))}
          onClose={() => setDialog(null)}
          onMerge={(into) => void change(`${track.track}/merge`, { json: { into } })}
        />
      )}
    </section>
  )
}

function MergeDialog(props: {
  options: { track: number; label: string }[]
  onClose: () => void
  onMerge: (into: number) => void
}) {
  const [into, setInto] = useState(props.options[0]!.track)
  return (
    <Dialog title="Gabung track" onClose={props.onClose}>
      <label className="text-sm">
        Objek yang sama dengan:
        <select
          className={`${inputStyle} mt-2 block w-full`}
          value={into}
          onChange={(event) => setInto(Number(event.target.value))}
        >
          {props.options.map((option) => (
            <option key={option.track} value={option.track}>
              {option.label}
            </option>
          ))}
        </select>
      </label>
      <p className="mt-3 text-sm text-muted">
        Kelasnya mengikuti track tujuan. Frame di antara keduanya tetap kosong.
      </p>
      <div className="mt-5 flex justify-end gap-2">
        <Button onClick={props.onClose}>Batal</Button>
        <Button variant="primary" onClick={() => props.onMerge(into)}>
          Gabungkan
        </Button>
      </div>
    </Dialog>
  )
}
