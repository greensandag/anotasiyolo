import { useCallback, useEffect, useRef, useState } from 'react'
import { api, messageOf, waitForJob, type BackupInfo, type Job } from '../api'
import { Button, ConfirmDialog, ErrorNote, Page } from '../ui'

export function formatSize(bytes: number) {
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1).replace('.', ',')} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`
}
const dateOf = (text: string) => new Date(text).toLocaleString('id-ID', { dateStyle: 'long', timeStyle: 'short' })

export function BackupPage() {
  const [info, setInfo] = useState<BackupInfo | null>(null)
  const [full, setFull] = useState(false)
  const [job, setJob] = useState<Job | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [restoring, setRestoring] = useState<File | string | null>(null)
  const input = useRef<HTMLInputElement>(null)

  const load = useCallback(
    () => api<BackupInfo>('/backup').then(setInfo).catch((reason: unknown) => setError(messageOf(reason))),
    [],
  )
  useEffect(() => {
    void load()
  }, [load])

  async function create() {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const result = await waitForJob(await api<Job>('/backup', { json: { full } }), setJob)
      if (result.state === 'failed') setError(result.message)
      if (result.state === 'done') {
        const link = document.createElement('a')
        link.href = '/api/backup/file'
        link.download = ''
        link.click()
        setMessage('Cadangan sedang diunduh ke folder Unduhan. Pindahkan ke Google Drive atau flashdisk.')
        setTimeout(() => void load(), 1000)
      }
    } catch (reason) {
      setError(messageOf(reason))
    }
    setJob(null)
    setBusy(false)
  }

  async function restore(source: File | string) {
    setRestoring(null)
    setBusy(true)
    setError('')
    setMessage('Memulihkan data. Jangan tutup halaman ini.')
    try {
      if (typeof source === 'string') await api(`/restore/${source}`, { method: 'POST' })
      else {
        const form = new FormData()
        form.append('file', source)
        await api('/restore', { form })
      }
      // Tab lain dan editor masih memegang data lama, jadi mulai lagi dari awal.
      window.location.hash = '#/'
      window.location.reload()
    } catch (reason) {
      setError(messageOf(reason))
      setMessage('')
      setBusy(false)
    }
  }

  return (
    <Page>
      <main className="max-w-2xl">
        <h1 className="text-2xl font-semibold tracking-tight">Cadangan</h1>
        {info && (
          <>
            <section aria-label="Buat cadangan" className="mt-5 rounded-md border border-line bg-panel p-5">
              <p>
                {info.downloaded
                  ? `Terakhir diunduh ${dateOf(info.downloaded)}.`
                  : 'Belum pernah dicadangkan. Semua label Anda hanya ada di komputer ini.'}
              </p>
              <label className="mt-4 flex items-start gap-2 text-sm">
                <input
                  type="checkbox"
                  className="mt-0.5 accent-accent"
                  checked={full}
                  disabled={busy}
                  onChange={(event) => setFull(event.target.checked)}
                />
                <span>
                  Sertakan video asli ({formatSize(info.size_full)})
                  <span className="block text-muted">
                    Tanpa ini, cadangan berisi semua label dan frame ({formatSize(info.size)}). Itu cukup bila video asli Anda
                    simpan di tempat lain.
                  </span>
                </span>
              </label>
              <div className="mt-4 flex flex-wrap items-center gap-3">
                <Button variant="primary" disabled={busy} onClick={() => void create()}>
                  Cadangkan sekarang
                </Button>
                {job && (
                  <span role="status" className="text-sm text-muted tabular-nums">
                    Menyiapkan {Math.round(job.progress * 100)}%
                  </span>
                )}
              </div>
            </section>
            {message && (
              <p role="status" className="mt-4">
                {message}
              </p>
            )}
            <div className="mt-4">
              <ErrorNote>{error}</ErrorNote>
            </div>

            <section aria-label="Pulihkan" className="mt-8">
              <h2 className="text-lg font-semibold">Pulihkan</h2>
              <p className="mt-1 text-muted">
                Mengganti semua proyek dengan isi cadangan. Data yang sekarang dipindahkan ke folder data/cadangan, bukan
                dihapus.
              </p>
              <input
                ref={input}
                type="file"
                hidden
                accept=".zip"
                data-testid="restore-input"
                onChange={(event) => {
                  const file = event.target.files?.[0]
                  event.target.value = ''
                  if (file) setRestoring(file)
                }}
              />
              <Button className="mt-3" disabled={busy} onClick={() => input.current?.click()}>
                Pilih file cadangan
              </Button>
            </section>

            {info.automatic.length > 0 && (
              <section aria-label="Salinan harian" className="mt-8">
                <h2 className="text-lg font-semibold">Salinan harian</h2>
                <p className="mt-1 text-muted">
                  Label disalin sendiri sekali sehari, untuk 7 hari terakhir aplikasi dibuka. Berguna kalau ada yang salah
                  dihapus. Gambar dan video yang sudah dihapus tidak ikut kembali.
                </p>
                <ul className="mt-3 divide-y divide-line border-y border-line text-sm">
                  {info.automatic.map((name) => (
                    <li key={name} className="flex items-center justify-between py-1.5">
                      {new Date(`${name}T00:00`).toLocaleDateString('id-ID', { dateStyle: 'full' })}
                      <Button variant="quiet" disabled={busy} aria-label={`Pulihkan salinan ${name}`} onClick={() => setRestoring(name)}>
                        Pulihkan
                      </Button>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </>
        )}
        {restoring && (
          <ConfirmDialog
            title="Pulihkan data ini?"
            action="Pulihkan"
            onClose={() => setRestoring(null)}
            onConfirm={() => void restore(restoring)}
          >
            Semua proyek kembali seperti isi {typeof restoring === 'string' ? `salinan ${restoring}` : restoring.name}. Pekerjaan
            setelah itu tidak lagi tampil, tetapi datanya tetap disimpan di folder data/cadangan.
          </ConfirmDialog>
        )}
      </main>
    </Page>
  )
}
