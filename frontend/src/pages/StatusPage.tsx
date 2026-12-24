import { useEffect } from 'react'
import { useHealth, type Health } from '../health'
import { Button, Page } from '../ui'

type Level = 'good' | 'bad' | 'idle'

const levelStyle: Record<Level, string> = {
  good: 'text-good',
  bad: 'text-bad',
  idle: 'text-muted',
}

function Row({ name, value, level, note }: { name: string; value: string; level: Level; note?: string }) {
  return (
    <div className="grid gap-x-6 gap-y-1 border-t border-line py-4 sm:grid-cols-[11rem_1fr]">
      <dt className="font-medium">{name}</dt>
      <dd className="min-w-0">
        <span className={`break-words ${levelStyle[level]}`}>{value}</span>
        {note && <p className="mt-1 text-sm text-muted">{note}</p>}
      </dd>
    </div>
  )
}

function Report({ health }: { health: Health }) {
  const { database, tools } = health
  return (
    <dl>
      <Row name="Versi aplikasi" level="idle" value={health.version} />
      <Row
        name="Database"
        level={database.ok ? 'good' : 'bad'}
        value={database.ok ? `Siap, skema ${database.revision}` : 'Skema tidak sesuai'}
        note={database.ok ? undefined : 'Tutup aplikasi, lalu buka lagi.'}
      />
      <Row
        name="Ultralytics"
        level={tools.ultralytics ? 'good' : 'idle'}
        value={tools.ultralytics ? `Versi ${tools.ultralytics}` : 'Belum terpasang'}
        note={tools.ultralytics ? undefined : 'Opsional, untuk pemeriksaan tambahan saat ekspor. Hanya tersedia bila dijalankan dari kode sumber: python run.py setup-ai.'}
      />
      <Row name="Folder data" level="idle" value={health.data_dir} />
    </dl>
  )
}

export function StatusPage() {
  const { health, failed, loading, check } = useHealth()

  useEffect(() => {
    void check()
  }, [check])

  const title = failed
    ? 'Server tidak menjawab'
    : !health
      ? 'Memeriksa sistem'
      : health.status === 'ok'
        ? 'Sistem siap'
        : 'Ada yang perlu diperbaiki'

  return (
    <Page>
      <main className="rounded-md border border-line bg-panel px-5 pt-6 pb-2 sm:px-8">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
          <h1 className="text-2xl font-semibold tracking-tight" aria-live="polite">
            {title}
          </h1>
          <Button onClick={() => void check()} disabled={loading}>
            Periksa ulang
          </Button>
        </div>
        {failed && (
          <p className="border-t border-line py-4 text-bad">
            Buka lagi AnotasiYOLO, lalu periksa ulang.
          </p>
        )}
        {health && <Report health={health} />}
      </main>
    </Page>
  )
}
