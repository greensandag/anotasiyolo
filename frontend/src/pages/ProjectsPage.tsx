import { useEffect, useState, type FormEvent } from 'react'
import { api, messageOf, type Project } from '../api'
import { navigate } from '../router'
import { BackupReminder } from './BackupReminder'
import { useStartPractice } from '../practice'
import { Button, ConfirmDialog, Dialog, ErrorNote, inputStyle, linkStyle, Meter, Page } from '../ui'

export function ProjectsPage() {
  const [everything, setProjects] = useState<Project[] | null>(null)
  const practice = useStartPractice()
  // Proyek latihan dibuka lewat tombol latihan, bukan dari daftar.
  const projects = everything?.filter((project) => project.guide !== 'latihan')
  const [error, setError] = useState('')
  const [name, setName] = useState('')
  const [guided, setGuided] = useState(true)
  const [renaming, setRenaming] = useState<Project | null>(null)
  const [removing, setRemoving] = useState<Project | null>(null)

  const load = () =>
    api<Project[]>('/projects')
      .then(setProjects)
      .catch((reason: unknown) => setError(messageOf(reason)))

  useEffect(() => {
    void load()
  }, [])

  async function create(event: FormEvent) {
    event.preventDefault()
    setError('')
    try {
      const project = await api<Project>('/projects', { json: { name, guide: guided ? 'jagung' : null } })
      navigate(`/proyek/${project.id}`)
    } catch (reason) {
      setError(messageOf(reason))
    }
  }

  return (
    <Page>
      <main>
        {projects && (
          <section
            aria-label="Latihan"
            className={`mb-8 flex flex-wrap items-center gap-x-6 gap-y-3 rounded-md border border-line bg-panel ${projects.length ? 'px-5 py-3' : 'p-6'}`}
          >
            <div className="min-w-0 flex-1 basis-80">
              <h2 className={projects.length ? 'font-medium' : 'text-lg font-semibold'}>
                {projects.length ? 'Perlu mengulang caranya?' : 'Baru pertama kali memakai AnotasiYOLO?'}
              </h2>
              <p className={`text-muted ${projects.length ? 'text-sm' : 'mt-1'}`}>
                Latihan sekitar 3 menit dengan foto daun jagung. Setiap langkah langsung diperiksa.
              </p>
              <ErrorNote>{practice.error}</ErrorNote>
            </div>
            <Button
              variant={projects.length ? 'plain' : 'primary'}
              disabled={practice.starting}
              onClick={() => void practice.start()}
            >
              Mulai latihan
            </Button>
            <a href="#/panduan" className="text-sm underline">
              Baca panduan
            </a>
          </section>
        )}
        <BackupReminder objects={projects?.reduce((sum, project) => sum + project.objects, 0) ?? 0} />
        <h1 className="text-2xl font-semibold tracking-tight">Proyek</h1>
        <form onSubmit={create} className="mt-5 mb-2 flex flex-wrap gap-2">
          <input
            className={`${inputStyle} min-w-0 flex-1 sm:max-w-sm`}
            placeholder="Nama proyek baru"
            aria-label="Nama proyek baru"
            maxLength={100}
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
          <Button type="submit" variant="primary" disabled={!name.trim()}>
            Buat proyek
          </Button>
        </form>
        <label className="mb-6 flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-0.5 accent-accent"
            checked={guided}
            onChange={(event) => setGuided(event.target.checked)}
          />
          <span>
            Pakai pedoman kerusakan daun jagung
            <span className="block text-muted">
              Kelas lubang, tepi_rusak, dan jendela langsung tersedia. Task: deteksi dengan bounding box.
            </span>
          </span>
        </label>
        <ErrorNote>{error}</ErrorNote>
        {projects?.length === 0 && (
          <p className="text-muted">Belum ada proyek. Beri nama di atas untuk memulai.</p>
        )}
        <ul className="divide-y divide-line border-y border-line empty:hidden">
          {projects?.map((project) => {
            const finished = (project.status_counts.done ?? 0) + (project.status_counts.no_objects ?? 0)
            return (
              <li key={project.id} className="flex flex-wrap items-center gap-x-6 gap-y-2 py-4">
                <a href={`#/proyek/${project.id}`} className="min-w-0 flex-1 basis-60">
                  <span className="block truncate font-medium hover:underline">{project.name}</span>
                  <span className="text-sm text-muted">
                    {project.images} gambar, {project.objects} objek, {project.classes.length} kelas
                  </span>
                </a>
                <span className="text-sm text-muted tabular-nums">
                  {finished}/{project.images} selesai
                  <Meter className="w-36" value={finished} max={project.images} label="Gambar selesai" />
                </span>
                <span className="flex gap-1">
                  <a
                    href={project.next_image ? `#/proyek/${project.id}/gambar/${project.next_image}` : `#/proyek/${project.id}`}
                    aria-label={`${project.next_image ? 'Lanjutkan' : 'Buka'} ${project.name}`}
                    className={linkStyle}
                  >
                    {project.next_image ? 'Lanjutkan' : 'Buka'}
                  </a>
                  <Button variant="quiet" onClick={() => setRenaming(project)}>
                    Ubah nama
                  </Button>
                  <Button variant="quiet" onClick={() => setRemoving(project)}>
                    Hapus
                  </Button>
                </span>
              </li>
            )
          })}
        </ul>
      </main>
      {renaming && (
        <RenameDialog
          project={renaming}
          onClose={() => setRenaming(null)}
          onDone={() => {
            setRenaming(null)
            void load()
          }}
        />
      )}
      {removing && (
        <RemoveDialog
          project={removing}
          onClose={() => setRemoving(null)}
          onDone={() => {
            setRemoving(null)
            void load()
          }}
        />
      )}
    </Page>
  )
}

interface DialogProps {
  project: Project
  onClose: () => void
  onDone: () => void
}

function RenameDialog({ project, onClose, onDone }: DialogProps) {
  const [name, setName] = useState(project.name)
  const [error, setError] = useState('')
  async function save(event: FormEvent) {
    event.preventDefault()
    try {
      await api(`/projects/${project.id}`, { method: 'PATCH', json: { name } })
      onDone()
    } catch (reason) {
      setError(messageOf(reason))
    }
  }
  return (
    <Dialog title="Ubah nama proyek" onClose={onClose}>
      <form onSubmit={save}>
        <input
          className={`${inputStyle} mb-2 w-full`}
          aria-label="Nama proyek"
          value={name}
          maxLength={100}
          autoFocus
          onChange={(event) => setName(event.target.value)}
        />
        <ErrorNote>{error}</ErrorNote>
        <div className="mt-4 flex justify-end gap-2">
          <Button onClick={onClose}>Batal</Button>
          <Button type="submit" variant="primary" disabled={!name.trim()}>
            Simpan
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

function RemoveDialog({ project, onClose, onDone }: DialogProps) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function remove() {
    setBusy(true)
    try {
      await api(`/projects/${project.id}`, { method: 'DELETE' })
      onDone()
    } catch (reason) {
      setError(messageOf(reason))
      setBusy(false)
    }
  }
  return (
    <ConfirmDialog
      title={`Hapus ${project.name}?`}
      action="Hapus proyek"
      error={error}
      busy={busy}
      onConfirm={() => void remove()}
      onClose={onClose}
    >
      {project.images} gambar dan {project.objects} objek akan terhapus permanen dari aplikasi. File asli yang Anda
      impor tidak berubah.
    </ConfirmDialog>
  )
}
