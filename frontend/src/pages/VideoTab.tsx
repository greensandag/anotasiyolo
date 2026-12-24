import { useCallback, useEffect, useRef, useState } from 'react'
import { api, formatDuration, messageOf, waitForJob, type Job, type Project, type Video } from '../api'
import { NotesDialog, summarize } from './NotesDialog'
import { Button, ConfirmDialog, DropArea, ErrorNote, inputStyle, linkStyle, Meter } from '../ui'

const DEFAULT_FPS = 2
/** Frame yang disarankan pedoman untuk satu video. */
const GUIDED_FRAMES = 10

function formatBytes(bytes: number) {
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`
}

export function VideoTab({ project, reload }: { project: Project; reload: () => Promise<void> }) {
  const [videos, setVideos] = useState<Video[] | null>(null)
  const [jobs, setJobs] = useState<Record<number, Job>>({})
  const [errors, setErrors] = useState<string[]>([])
  const [progress, setProgress] = useState('')
  const [removing, setRemoving] = useState<Video | null>(null)
  const [finishing, setFinishing] = useState<Video | null>(null)
  const [noting, setNoting] = useState<Video | null>(null)
  const [notice, setNotice] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const watched = useRef(new Set<string>())

  const fail = useCallback((reason: unknown) => setErrors([messageOf(reason)]), [])
  const load = useCallback(
    () => api<Video[]>(`/projects/${project.id}/videos`).then(setVideos).catch(fail),
    [project.id, fail],
  )
  const refresh = useCallback(async () => {
    await Promise.all([load(), reload()])
  }, [load, reload])

  const watch = useCallback(
    async (job: Job) => {
      if (watched.current.has(job.id)) return
      const videoId = job.video_id
      if (videoId === null) return
      watched.current.add(job.id)
      try {
        const result = await waitForJob(job, (current) => setJobs((all) => ({ ...all, [videoId]: current })))
        if (result.state === 'failed') setErrors([result.message])
        if (result.state === 'done' && result.kind === 'extract') setNotice(result.message)
      } catch (reason) {
        fail(reason)
      }
      setJobs(({ [videoId]: _, ...rest }) => rest)
      await refresh()
    },
    [fail, refresh],
  )

  useEffect(() => {
    void load()
    // Pekerjaan tetap berjalan walau halaman ini sempat ditutup.
    void api<Job[]>(`/projects/${project.id}/jobs`)
      .then((running) => running.forEach((job) => void watch(job)))
      .catch(() => undefined)
  }, [load, project.id, watch])

  async function upload(files: File[]) {
    const problems: string[] = []
    setErrors([])
    for (const [index, file] of files.entries()) {
      setProgress(`Menyalin video ${index + 1} dari ${files.length}`)
      const form = new FormData()
      form.append('file', file)
      try {
        await api<Video>(`/projects/${project.id}/videos`, { form })
      } catch (reason) {
        problems.push(messageOf(reason))
      }
    }
    setProgress('')
    setNotice('')
    setErrors(problems)
    await refresh()
  }

  async function act(request: () => Promise<unknown>) {
    setErrors([])
    try {
      await request()
      await refresh()
    } catch (reason) {
      fail(reason)
    }
  }

  return (
    <DropArea disabled={!!progress} onFiles={(files) => void upload(files)}>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <input
          ref={input}
          type="file"
          multiple
          hidden
          data-testid="video-input"
          accept=".mp4,.mov,.avi,.mkv,.m4v,.webm"
          onChange={(event) => {
            const files = [...(event.target.files ?? [])]
            event.target.value = ''
            void upload(files)
          }}
        />
        <Button variant="primary" disabled={!!progress} onClick={() => input.current?.click()}>
          Impor video
        </Button>
        <span role="status" className="text-sm text-muted">
          {progress || notice || 'atau seret file video ke halaman ini'}
        </span>
      </div>
      {errors.map((message) => (
        <ErrorNote key={message}>{message}</ErrorNote>
      ))}
      {videos?.length === 0 && (
        <div className="border border-dashed border-line px-6 py-14 text-center text-muted">
          <p>Belum ada video. MP4, MOV, AVI, MKV, M4V, dan WEBM didukung.</p>
          {project.guide && (
            <p className="mt-2 text-sm">
              Beri nama file seperti <code>L1_P03_20270110_senja_kabur_150cm.mp4</code> supaya petaknya terisi sendiri.
            </p>
          )}
        </div>
      )}
      <ul className="divide-y divide-line border-y border-line empty:hidden">
        {videos?.map((video) => (
          <VideoRow
            key={video.id}
            video={video}
            projectId={project.id}
            guided={project.guide !== null}
            job={jobs[video.id]}
            onExtract={(options) =>
              api<Job>(`/videos/${video.id}/extract`, { json: options })
                .then((job) => void watch(job))
                .catch(fail)
            }
            onCancel={(job) => void api(`/jobs/${job.id}/cancel`, { method: 'POST' }).catch(fail)}
            onGroup={(split_group) =>
              void act(() => api(`/videos/${video.id}`, { method: 'PATCH', json: { split_group } }))
            }
            onRobustness={(robustness) =>
              void act(() => api(`/videos/${video.id}`, { method: 'PATCH', json: { robustness } }))
            }
            onNotes={() => setNoting(video)}
            onFinish={() => setFinishing(video)}
            onRemove={() => setRemoving(video)}
          />
        ))}
      </ul>
      {noting && (
        <NotesDialog
          video={noting}
          // Video terakhir sebelum ini yang sudah punya catatan.
          previous={videos?.filter((video) => video.id < noting.id && video.notes).at(-1) ?? null}
          onClose={() => setNoting(null)}
          onSaved={() => {
            setNoting(null)
            void refresh()
          }}
        />
      )}
      {finishing && (
        <ConfirmDialog
          title="Tandai semua frame selesai?"
          action="Tandai selesai"
          onClose={() => setFinishing(null)}
          onConfirm={() => {
            setFinishing(null)
            void act(() => api(`/videos/${finishing.id}/finish`, { method: 'POST' }))
          }}
        >
          <p>
            {finishing.frames} frame dari {finishing.file_name} akan siap diekspor. Frame yang berisi objek ditandai
            selesai, dan <strong>frame kosong ditandai tanpa objek</strong>.
          </p>
          <p className="mt-2">
            Putar dulu videonya sampai habis. Kerusakan yang terlewat di frame kosong akan mengajari model bahwa itu
            bukan kerusakan.
          </p>
        </ConfirmDialog>
      )}
      {removing && (
        <ConfirmDialog
          title={`Hapus ${removing.file_name}?`}
          action="Hapus video"
          onClose={() => setRemoving(null)}
          onConfirm={() => {
            setRemoving(null)
            void act(() => api(`/videos/${removing.id}`, { method: 'DELETE' }))
          }}
        >
          {removing.frames} frame dan {removing.objects} track terhapus permanen dari proyek ini. File video asli Anda
          tidak berubah.
        </ConfirmDialog>
      )}
    </DropArea>
  )
}

function VideoRow(props: {
  video: Video
  projectId: number
  guided: boolean
  job: Job | undefined
  onExtract: (options: { fps: number } | { frames: number }) => void
  onCancel: (job: Job) => void
  onGroup: (group: string) => void
  onRobustness: (robustness: boolean) => void
  onNotes: () => void
  onFinish: () => void
  onRemove: () => void
}) {
  const { video, job } = props
  const [auto, setAuto] = useState(props.guided)
  const [most, setMost] = useState(String(GUIDED_FRAMES))
  const [fps, setFps] = useState(() =>
    String(
      props.guided ? Math.max(0.05, Math.round((GUIDED_FRAMES * 1e5) / video.duration_ms) / 100) : DEFAULT_FPS,
    ),
  )
  const rate = Number(fps)
  const valid = auto ? Number.isInteger(Number(most)) && Number(most) >= 1 && Number(most) <= 200 : rate >= 0.05
  const count = auto
    ? Number(most)
    : Math.max(1, Math.round((video.duration_ms / 1000) * Math.min(rate, video.source_fps)))
  const finished = (video.status_counts.done ?? 0) + (video.status_counts.no_objects ?? 0)

  return (
    <li className="space-y-3 py-4">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
        <span className="min-w-0 flex-1 basis-60">
          <span className="block truncate font-medium" title={video.file_name}>
            {video.file_name}
          </span>
          <span className="text-sm text-muted tabular-nums">
            {formatDuration(video.duration_ms)}, {video.width}×{video.height}, {Math.round(video.source_fps * 10) / 10}{' '}
            fps
          </span>
        </span>
        {video.frames > 0 && (
          <span className="text-sm text-muted tabular-nums">
            {video.objects} track, {finished}/{video.frames} frame siap ekspor
            <Meter className="w-48" value={finished} max={video.frames} label="Frame selesai" />
          </span>
        )}
        <span className="flex gap-1">
          {video.first_image && (
            <>
              <a
                href={`#/proyek/${props.projectId}/gambar/${video.next_image ?? video.first_image}?video_id=${video.id}`}
                className={linkStyle}
              >
                {video.next_image === null ? 'Lihat lagi' : finished ? 'Lanjutkan melabeli' : 'Mulai melabeli'}
              </a>
              <Button disabled={finished === video.frames} onClick={props.onFinish}>
                Tandai selesai
              </Button>
            </>
          )}
          <Button variant="quiet" disabled={!!job} onClick={props.onRemove}>
            Hapus
          </Button>
        </span>
      </div>

      {job ? (
        <div className="flex items-center gap-3 text-sm" role="status">
          <progress className="w-60 accent-accent" value={job.progress} />
          <span className="text-muted tabular-nums">
            {job.kind === 'extract' ? 'Memilih dan mengekstrak frame' : 'Mengikuti objek'} {Math.round(job.progress * 100)}%
          </span>
          <Button onClick={() => props.onCancel(job)}>Batalkan</Button>
        </div>
      ) : video.sample_fps === null ? (
        <form
          className="flex flex-wrap items-center gap-2 text-sm"
          onSubmit={(event) => {
            event.preventDefault()
            props.onExtract(auto ? { frames: Number(most) } : { fps: rate })
          }}
        >
          Ambil
          <select
            className={inputStyle}
            aria-label="Cara mengambil frame"
            value={auto ? 'auto' : 'fixed'}
            onChange={(event) => setAuto(event.target.value === 'auto')}
          >
            <option value="auto">frame yang saling berbeda</option>
            <option value="fixed">dengan jarak tetap</option>
          </select>
          {auto ? (
            <label className="flex items-center gap-2">
              paling banyak
              <input
                type="number"
                min={1}
                max={200}
                className={`${inputStyle} w-20`}
                aria-label="Jumlah frame paling banyak"
                value={most}
                onChange={(event) => setMost(event.target.value)}
              />
              frame
            </label>
          ) : (
            <label className="flex items-center gap-2">
              <input
                type="number"
                min={0.05}
                step="any"
                className={`${inputStyle} w-20`}
                aria-label="Frame per detik"
                value={fps}
                onChange={(event) => setFps(event.target.value)}
              />
              frame per detik
            </label>
          )}
          <span className="text-muted tabular-nums">
            {valid && `${auto ? 'sampai' : `sekitar ${count} frame,`} ${formatBytes(count * video.frame_bytes)}`}
          </span>
          <Button type="submit" variant="primary" disabled={!valid}>
            Ekstrak frame
          </Button>
        </form>
      ) : null}
      {!job && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
          <label className="flex items-center gap-2">
            Petak
            <input
              key={video.split_group}
              className={`${inputStyle} w-48 ${props.guided && !video.split_group ? '!border-bad' : ''}`}
              placeholder="Misalnya: L1_P03"
              maxLength={100}
              defaultValue={video.split_group ?? ''}
              onKeyDown={(event) => event.key === 'Enter' && event.currentTarget.blur()}
              onBlur={(event) => {
                const next = event.target.value.trim()
                if (next !== (video.split_group ?? '')) props.onGroup(next)
              }}
            />
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              className="accent-accent"
              checked={video.robustness}
              onChange={(event) => props.onRobustness(event.target.checked)}
            />
            Uji ketahanan (ketinggian lain)
          </label>
          <span className="flex items-center gap-2">
            <Button onClick={props.onNotes}>Catatan lapangan</Button>
            <span className="text-muted">{summarize(video.notes) || 'Belum diisi'}</span>
          </span>
          <span className="basis-full text-muted">
            {props.guided && !video.split_group
              ? 'Petak belum diisi. Pakai lahan dan nomor petak, misalnya L1_P03.'
              : 'Isi petak yang sama untuk video dari tanaman yang sama.'}
          </span>
        </div>
      )}
    </li>
  )
}
