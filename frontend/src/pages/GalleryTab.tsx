import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import {
  api,
  CONDITION_LABEL,
  CONDITIONS,
  filterQuery,
  imageUrl,
  messageOf,
  STATUS_LABEL,
  STATUSES,
  type Condition,
  type Filter,
  type ImageItem,
  type ImportReport,
  type Project,
  type Status,
  type Video,
} from '../api'
import { navigate } from '../router'
import { Button, ConfirmDialog, Dialog, DropArea, ErrorNote, ImportSummary, inputStyle, StatusDot } from '../ui'
import { mergeReports, planBatches } from './upload'

const PAGE_SIZE = 60

export function GalleryTab({ project, filter, reload }: { project: Project; filter: Filter; reload: () => Promise<void> }) {
  const [items, setItems] = useState<ImageItem[] | null>(null)
  const [total, setTotal] = useState(0)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [removing, setRemoving] = useState(false)
  const [grouping, setGrouping] = useState(false)
  const [videos, setVideos] = useState<Video[]>([])
  const [progress, setProgress] = useState('')
  const [report, setReport] = useState<ImportReport | null>(null)
  const [datasetOpen, setDatasetOpen] = useState(false)
  const filesInput = useRef<HTMLInputElement>(null)
  const folderInput = useRef<HTMLInputElement>(null)
  const query = filterQuery(filter)

  const load = useCallback(
    async (offset: number) => {
      try {
        const page = await api<{ total: number; items: ImageItem[] }>(
          `/projects/${project.id}/images?${query}&offset=${offset}&limit=${PAGE_SIZE}`,
        )
        setTotal(page.total)
        setItems((current) => (offset && current ? [...current, ...page.items] : page.items))
      } catch (reason) {
        setError(messageOf(reason))
      }
    },
    [project.id, query],
  )

  useEffect(() => {
    setSelected(new Set())
    void load(0)
  }, [load])

  useEffect(() => {
    if (project.videos) void api<Video[]>(`/projects/${project.id}/videos`).then(setVideos, () => undefined)
  }, [project.id, project.videos])

  async function refresh() {
    setSelected(new Set())
    await Promise.all([load(0), reload()])
  }

  function pick(input: HTMLInputElement) {
    const files = [...(input.files ?? [])]
    input.value = ''
    void upload(files)
  }

  async function upload(files: File[]) {
    if (!files.length) return
    setError('')
    let sent = 0
    let combined: ImportReport | null = null
    try {
      for (const batch of planBatches(files)) {
        setProgress(`Mengimpor ${sent} dari ${files.length} file`)
        const form = new FormData()
        for (const file of batch) form.append('files', file, file.webkitRelativePath || file.name)
        combined = mergeReports(combined, await api<ImportReport>(`/projects/${project.id}/images`, { form }))
        sent += batch.length
      }
    } catch (reason) {
      setError(`Impor berhenti setelah ${sent} dari ${files.length} file. ${messageOf(reason)}`)
    }
    setProgress('')
    setReport(combined)
    await refresh()
  }

  const setFilter = (change: Partial<Filter>) =>
    navigate(`/proyek/${project.id}?${filterQuery({ ...filter, ...change })}`, true)

  return (
    <DropArea disabled={!!progress} onFiles={(files) => void upload(files)}>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <input
          ref={filesInput}
          type="file"
          multiple
          hidden
          data-testid="file-input"
          accept=".jpg,.jpeg,.png,.webp,.bmp,.tif,.tiff,.zip"
          onChange={(event) => pick(event.currentTarget)}
        />
        <input
          ref={(element) => {
            folderInput.current = element
            // React belum mengenal atribut ini di tipenya.
            element?.setAttribute('webkitdirectory', '')
          }}
          type="file"
          multiple
          hidden
          onChange={(event) => pick(event.currentTarget)}
        />
        <Button variant="primary" disabled={!!progress} onClick={() => filesInput.current?.click()}>
          Impor gambar atau ZIP
        </Button>
        <Button disabled={!!progress} onClick={() => folderInput.current?.click()}>
          Impor folder
        </Button>
        <Button disabled={!!progress} onClick={() => setDatasetOpen(true)}>
          Impor dataset YOLO
        </Button>
        {progress && (
          <span role="status" className="text-sm text-muted">
            {progress}
          </span>
        )}
      </div>
      <ErrorNote>{error}</ErrorNote>

      {project.images > 0 && (
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter status"
            className={inputStyle}
            value={filter.status}
            onChange={(event) => setFilter({ status: event.target.value as Status | '' })}
          >
            <option value="">Semua status ({project.images})</option>
            {STATUSES.map((status) => (
              <option key={status} value={status}>
                {STATUS_LABEL[status]} ({project.status_counts[status] ?? 0})
              </option>
            ))}
          </select>
          <select
            aria-label="Filter kelas"
            className={inputStyle}
            value={filter.classId}
            onChange={(event) => setFilter({ classId: Number(event.target.value) || '' })}
          >
            <option value="">Semua kelas</option>
            {project.classes.map((label) => (
              <option key={label.id} value={label.id}>
                {label.name}
              </option>
            ))}
          </select>
          {project.videos > 0 && (
            <select
              aria-label="Filter sumber"
              className={`${inputStyle} max-w-60`}
              value={filter.videoId}
              onChange={(event) => setFilter({ videoId: event.target.value === '' ? '' : Number(event.target.value) })}
            >
              <option value="">Foto dan video</option>
              <option value={0}>Foto saja</option>
              {videos.map((video) => (
                <option key={video.id} value={video.id}>
                  {video.file_name}
                </option>
              ))}
            </select>
          )}
          <select
            aria-label="Filter kondisi"
            className={inputStyle}
            value={filter.condition}
            onChange={(event) => setFilter({ condition: event.target.value as Condition | '' })}
          >
            <option value="">Semua kondisi</option>
            {CONDITIONS.map((condition) => (
              <option key={condition} value={condition}>
                {CONDITION_LABEL[condition]}
              </option>
            ))}
          </select>
          {selected.size > 0 && (
            <span className="ml-auto flex items-center gap-2 text-sm">
              {selected.size} dipilih
              <Button variant="quiet" onClick={() => setSelected(new Set())}>
                Batal pilih
              </Button>
              <Button onClick={() => setGrouping(true)}>Atur kelompok</Button>
              <Button variant="danger" onClick={() => setRemoving(true)}>
                Hapus
              </Button>
            </span>
          )}
        </div>
      )}

      {items?.length === 0 && (
        <p className="border border-dashed border-line py-16 text-center text-muted">
          {project.images ? 'Tidak ada gambar yang cocok dengan filter ini.' : 'Belum ada gambar. Seret foto ke sini, atau pakai tombol di atas. Untuk video, buka tab Video.'}
        </p>
      )}
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(10.5rem,1fr))] gap-4">
        {items?.map((image) => (
          <li key={image.id} className="relative">
            <a
              href={`#/proyek/${project.id}/gambar/${image.id}?${query}`}
              className="block rounded border border-line bg-panel hover:border-ink focus-visible:outline-2 focus-visible:outline-accent"
            >
              <img
                src={imageUrl(image, 'thumbnail')}
                alt=""
                loading="lazy"
                className="aspect-[4/3] w-full rounded-t object-contain"
              />
              <span className="block border-t border-line px-2.5 py-2 text-sm">
                <span className="block truncate" title={image.file_name}>
                  {image.file_name}
                </span>
                <span className="mt-0.5 flex items-center gap-1.5 text-xs text-muted">
                  <StatusDot status={image.status} />
                  {STATUS_LABEL[image.status]}
                  <span className="ml-auto tabular-nums">{image.objects} objek</span>
                </span>
                {image.scanned && <span className="mt-0.5 block text-xs text-muted">Sudah disisir</span>}
                {image.split_group && (
                  <span className="mt-0.5 block truncate text-xs text-muted">Kelompok {image.split_group}</span>
                )}
              </span>
            </a>
            <input
              type="checkbox"
              aria-label={`Pilih ${image.file_name}`}
              className="absolute top-2 left-2 size-5 accent-accent"
              checked={selected.has(image.id)}
              onChange={(event) => {
                const next = new Set(selected)
                if (event.target.checked) next.add(image.id)
                else next.delete(image.id)
                setSelected(next)
              }}
            />
          </li>
        ))}
      </ul>
      {items && items.length < total && (
        <div className="mt-6 text-center">
          <Button onClick={() => void load(items.length)}>
            Muat lagi ({items.length} dari {total})
          </Button>
        </div>
      )}

      {grouping && (
        <GroupDialog
          projectId={project.id}
          ids={[...selected]}
          onClose={() => setGrouping(false)}
          onDone={() => {
            setGrouping(false)
            void refresh()
          }}
        />
      )}
      {removing && (
        <RemoveImages
          projectId={project.id}
          ids={[...selected]}
          onClose={() => setRemoving(false)}
          onDone={() => {
            setRemoving(false)
            void refresh()
          }}
        />
      )}
      {datasetOpen && (
        <DatasetDialog
          projectId={project.id}
          onClose={() => setDatasetOpen(false)}
          onDone={(result) => {
            setDatasetOpen(false)
            setReport(result)
            void refresh()
          }}
        />
      )}
      {report && (
        <Dialog title="Hasil impor" onClose={() => setReport(null)}>
          <ImportSummary report={report} />
          <div className="mt-5 text-right">
            <Button variant="primary" autoFocus onClick={() => setReport(null)}>
              Tutup
            </Button>
          </div>
        </Dialog>
      )}
    </DropArea>
  )
}

function GroupDialog(props: { projectId: number; ids: number[]; onClose: () => void; onDone: () => void }) {
  const [group, setGroup] = useState('')
  const [error, setError] = useState('')
  async function save(event: FormEvent) {
    event.preventDefault()
    try {
      await api(`/projects/${props.projectId}/images/group`, { json: { ids: props.ids, group } })
      props.onDone()
    } catch (reason) {
      setError(messageOf(reason))
    }
  }
  return (
    <Dialog title="Atur kelompok" onClose={props.onClose}>
      <form onSubmit={save}>
        <p className="mb-3 text-sm text-muted">
          Foto dalam satu kelompok selalu masuk ke split yang sama. Kelompokkan foto yang mirip, misalnya dari tanaman,
          petak, atau tanggal yang sama. Kosongkan untuk melepas dari kelompok. Frame video diatur di tab Video.
        </p>
        <input
          className={`${inputStyle} mb-2 w-full`}
          aria-label="Nama kelompok"
          placeholder="Misalnya: petak A"
          maxLength={100}
          autoFocus
          value={group}
          onChange={(event) => setGroup(event.target.value)}
        />
        <ErrorNote>{error}</ErrorNote>
        <div className="mt-4 flex justify-end gap-2">
          <Button onClick={props.onClose}>Batal</Button>
          <Button type="submit" variant="primary">
            Simpan
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

function RemoveImages(props: { projectId: number; ids: number[]; onClose: () => void; onDone: () => void }) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function remove() {
    setBusy(true)
    try {
      await api(`/projects/${props.projectId}/images/delete`, { json: { ids: props.ids } })
      props.onDone()
    } catch (reason) {
      setError(messageOf(reason))
      setBusy(false)
    }
  }
  return (
    <ConfirmDialog
      title={`Hapus ${props.ids.length} gambar?`}
      action="Hapus gambar"
      error={error}
      busy={busy}
      onConfirm={() => void remove()}
      onClose={props.onClose}
    >
      Gambar dan anotasinya terhapus permanen dari proyek ini. File asli yang Anda impor tidak berubah.
    </ConfirmDialog>
  )
}

function DatasetDialog(props: { projectId: number; onClose: () => void; onDone: (report: ImportReport) => void }) {
  const [folder, setFolder] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const zipInput = useRef<HTMLInputElement>(null)

  async function run(request: () => Promise<ImportReport>) {
    setBusy(true)
    setError('')
    try {
      props.onDone(await request())
    } catch (reason) {
      setError(messageOf(reason))
      setBusy(false)
    }
  }
  function fromFolder(event: FormEvent) {
    event.preventDefault()
    void run(() => api<ImportReport>(`/projects/${props.projectId}/import/folder`, { json: { folder } }))
  }
  function fromZip(file: File | undefined) {
    if (!file) return
    const form = new FormData()
    form.append('file', file)
    void run(() => api<ImportReport>(`/projects/${props.projectId}/import/zip`, { form }))
  }

  return (
    <Dialog title="Impor dataset YOLO" onClose={() => !busy && props.onClose()}>
      <p className="mb-4 text-sm text-muted">
        Dataset detect dengan data.yaml. Kelas dicocokkan lewat namanya. Gambar yang sudah Anda kerjakan tidak ditimpa.
      </p>
      <form onSubmit={fromFolder}>
        <label className="text-sm font-medium" htmlFor="dataset-folder">
          Alamat folder di komputer ini
        </label>
        <div className="mt-1 flex gap-2">
          <input
            id="dataset-folder"
            className={`${inputStyle} min-w-0 flex-1`}
            placeholder="D:\dataset\bangunan"
            value={folder}
            onChange={(event) => setFolder(event.target.value)}
          />
          <Button type="submit" variant="primary" disabled={busy || !folder.trim()}>
            Impor
          </Button>
        </div>
      </form>
      <input
        ref={zipInput}
        type="file"
        accept=".zip"
        hidden
        data-testid="dataset-zip"
        onChange={(event) => fromZip(event.target.files?.[0])}
      />
      <div className="mt-4 flex items-center justify-between gap-2">
        <Button disabled={busy} onClick={() => zipInput.current?.click()}>
          Pilih file ZIP
        </Button>
        <Button variant="quiet" disabled={busy} onClick={props.onClose}>
          Batal
        </Button>
      </div>
      <div className="mt-3 text-sm">
        {busy && <p role="status">Mengimpor. Dataset besar bisa memakan beberapa menit.</p>}
        <ErrorNote>{error}</ErrorNote>
      </div>
    </Dialog>
  )
}
