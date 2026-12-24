import { useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { api, messageOf, type ImportReport, type Status } from './api'

const focus = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent'

const variants = {
  plain: 'border border-line bg-panel hover:border-ink',
  primary: 'border border-ink bg-ink text-panel hover:opacity-85',
  danger: 'border border-bad text-bad hover:bg-bad hover:text-panel',
  quiet: 'border border-transparent text-muted hover:text-ink',
}

export function Button({
  variant = 'plain',
  className = '',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof variants }) {
  return (
    <button
      type="button"
      className={`rounded px-3 py-1.5 text-sm font-medium whitespace-nowrap disabled:pointer-events-none disabled:opacity-45 ${focus} ${variants[variant]} ${className}`}
      {...props}
    />
  )
}

/** Tautan yang berperan sebagai tombol utama. */
export const linkStyle = `rounded border border-ink bg-ink px-3 py-1.5 text-sm font-medium whitespace-nowrap text-panel hover:opacity-85 ${focus}`

export const inputStyle = `rounded border border-line bg-panel px-3 py-1.5 text-sm placeholder:text-muted ${focus}`

export function Logo() {
  return (
    <a href="#/" className={`flex items-center gap-2 rounded ${focus}`}>
      <svg viewBox="0 0 24 24" className="size-7 text-accent" aria-hidden="true">
        <path d="M5 6 19 4 17 19 4 17Z" fill="none" stroke="currentColor" strokeWidth="1.5" />
        <path d="M3.5 4.5h3v3h-3zM17.5 2.5h3v3h-3zM15.5 17.5h3v3h-3zM2.5 15.5h3v3h-3z" fill="currentColor" />
      </svg>
      <span className="font-semibold tracking-tight">AnotasiYOLO</span>
    </a>
  )
}

export function Page({ children }: { children: ReactNode }) {
  return (
    <div className="mx-auto max-w-6xl px-5 py-6">
      <header className="mb-8 flex items-center justify-between">
        <Logo />
        <nav aria-label="Aplikasi" className="flex flex-wrap items-center gap-x-5 text-sm text-muted">
          <a href="#/panduan" className={`rounded hover:text-ink ${focus}`}>
            Panduan
          </a>
          <a href="#/cadangan" className={`rounded hover:text-ink ${focus}`}>
            Cadangan
          </a>
          <a href="#/status" className={`rounded hover:text-ink ${focus}`}>
            Status sistem
          </a>
          <CloseApp />
        </nav>
      </header>
      {children}
    </div>
  )
}

/** Batang kemajuan. Bawaan browser berbeda-beda, dan yang kosong bisa terlihat penuh. */
export function Meter({ value, max, label, className = '' }: { value: number; max: number; label: string; className?: string }) {
  return (
    <span
      role="progressbar"
      aria-label={label}
      aria-valuenow={value}
      aria-valuemin={0}
      aria-valuemax={max}
      className={`mt-1.5 block h-1.5 overflow-hidden rounded-full bg-line ${className}`}
    >
      <span className="block h-full bg-good" style={{ width: `${max ? (100 * value) / max : 0}%` }} />
    </span>
  )
}

function CloseApp() {
  const [asking, setAsking] = useState(false)
  const [closed, setClosed] = useState(false)
  const [error, setError] = useState('')
  async function close() {
    setError('')
    try {
      await api('/shutdown', { method: 'POST' })
      setClosed(true)
    } catch (reason) {
      setError(messageOf(reason))
    }
  }
  return (
    <>
      <button type="button" className={`rounded hover:text-ink ${focus}`} onClick={() => setAsking(true)}>
        Tutup aplikasi
      </button>
      {closed ? (
        <div role="alertdialog" aria-label="Aplikasi sudah ditutup" className="fixed inset-0 z-50 grid place-items-center bg-canvas p-6 text-base text-ink">
          <div className="max-w-md">
            <h2 className="text-2xl font-semibold tracking-tight">Aplikasi sudah ditutup</h2>
            <p className="mt-2">Semua pekerjaan Anda tersimpan. Tab ini boleh ditutup.</p>
            <p className="mt-2 text-muted">Untuk melanjutkan nanti, buka lagi AnotasiYOLO seperti biasa.</p>
          </div>
        </div>
      ) : (
        asking && (
          <Dialog title="Tutup aplikasi?" onClose={() => setAsking(false)}>
            <p className="text-sm text-muted">Semua pekerjaan sudah tersimpan otomatis dan akan tetap ada saat dibuka lagi.</p>
            <ErrorNote>{error}</ErrorNote>
            <div className="mt-5 flex justify-end gap-2">
              <Button onClick={() => setAsking(false)}>Batal</Button>
              <Button variant="primary" onClick={() => void close()}>
                Tutup
              </Button>
            </div>
          </Dialog>
        )
      )}
    </>
  )
}

/** Terima file yang diseret ke sini. */
export function DropArea(props: { disabled: boolean; onFiles: (files: File[]) => void; children: ReactNode }) {
  const [over, setOver] = useState(false)
  return (
    <div
      className={`rounded-md ${over ? 'outline-2 outline-offset-8 outline-accent outline-dashed' : ''}`}
      onDragOver={(event) => {
        if (!event.dataTransfer.types.includes('Files')) return
        event.preventDefault()
        setOver(!props.disabled)
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOver(false)
      }}
      onDrop={(event) => {
        event.preventDefault()
        setOver(false)
        const files = [...event.dataTransfer.files]
        if (files.length && !props.disabled) props.onFiles(files)
      }}
    >
      {props.children}
    </div>
  )
}

export function ErrorNote({ children }: { children: ReactNode }) {
  return children ? (
    <p role="alert" className="text-sm text-bad">
      {children}
    </p>
  ) : null
}

const badge: Record<Status, string> = {
  unannotated: 'bg-line',
  in_progress: 'bg-[#4a86c5]',
  needs_review: 'bg-[#d99a1c]',
  done: 'bg-good',
  no_objects: 'border border-good',
}

export function StatusDot({ status }: { status: Status }) {
  return <span className={`inline-block size-2.5 shrink-0 rounded-full ${badge[status]}`} />
}

export function Dialog({
  title,
  onClose,
  wide,
  children,
}: {
  title: string
  onClose: () => void
  wide?: boolean
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    ref.current?.showModal()
  }, [])
  return (
    <dialog
      ref={ref}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      aria-label={title}
      className={`m-auto rounded-md border border-line bg-panel p-6 text-ink ${wide ? 'w-[calc(100vw-4rem)]' : 'w-[min(32rem,calc(100vw-2rem))]'}`}
    >
      <h2 className="mb-3 text-lg font-semibold">{title}</h2>
      {children}
    </dialog>
  )
}

export function ConfirmDialog({
  title,
  action,
  error,
  busy,
  onConfirm,
  onClose,
  children,
}: {
  title: string
  action: string
  error?: string
  busy?: boolean
  onConfirm: () => void
  onClose: () => void
  children: ReactNode
}) {
  return (
    <Dialog title={title} onClose={onClose}>
      <div className="text-sm text-muted">{children}</div>
      <ErrorNote>{error}</ErrorNote>
      <div className="mt-5 flex justify-end gap-2">
        <Button onClick={onClose} autoFocus>
          Batal
        </Button>
        <Button variant="danger" onClick={onConfirm} disabled={busy}>
          {action}
        </Button>
      </div>
    </Dialog>
  )
}

export function ImportSummary({ report }: { report: ImportReport }) {
  const facts = [
    `${report.added} gambar ditambahkan`,
    report.labeled > 0 && `${report.labeled} gambar mendapat label`,
    report.duplicates > 0 && `${report.duplicates} duplikat dilewati`,
    report.rotated > 0 && `${report.rotated} gambar diputar sesuai orientasi EXIF`,
    report.clipped > 0 && `${report.clipped} box dipotong ke tepi gambar`,
    report.missing_labels > 0 && `${report.missing_labels} gambar tidak punya file label, jadi berstatus Belum`,
    report.orphan_labels > 0 && `${report.orphan_labels} file label tidak punya gambar`,
    report.classes_added.length > 0 && `Kelas baru: ${report.classes_added.join(', ')}`,
  ].filter(Boolean)
  return (
    <div className="text-sm">
      <ul className="space-y-1">
        {facts.map((fact) => (
          <li key={String(fact)}>{fact}</li>
        ))}
      </ul>
      {report.problem_count > 0 && (
        <details className="mt-3" open>
          <summary className="cursor-pointer font-medium text-bad">{report.problem_count} masalah</summary>
          <ul className="mt-2 max-h-52 space-y-1 overflow-auto rounded border border-line p-3">
            {report.problems.map((problem, index) => (
              <li key={index} className="break-words">
                <span className="font-medium">
                  {problem.file}
                  {problem.line !== null && `, baris ${problem.line}`}
                </span>
                <span className="text-muted">: {problem.message}</span>
              </li>
            ))}
            {report.problems_hidden > 0 && <li>dan {report.problems_hidden} lainnya</li>}
          </ul>
        </details>
      )}
    </div>
  )
}
