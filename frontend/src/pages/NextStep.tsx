import { useEffect, useState } from 'react'
import { api, type Plan, type Project, type Video } from '../api'
import { linkStyle } from '../ui'

interface Step {
  name: string
  state: 'done' | 'now' | 'later'
}

interface Advice {
  at: number
  text: string
  action: string
  href: string
}

/** Langkah berikutnya, dihitung dari isi proyek. `at` adalah nomor tahap yang sedang dikerjakan. */
export function adviseNext(project: Project, videos: Video[], plan: Plan | null): Advice {
  const base = `#/proyek/${project.id}`
  const raw = videos.filter((video) => video.sample_fps === null).length
  const ready = (project.status_counts.done ?? 0) + (project.status_counts.no_objects ?? 0)
  if (!project.images && !project.videos)
    return { at: 0, text: 'Mulai dengan memasukkan video drone atau foto.', action: 'Impor video', href: `${base}/video` }
  if (raw)
    return { at: 0, text: `${raw} video belum diambil frame-nya, jadi belum bisa dilabeli.`, action: 'Ambil frame', href: `${base}/video` }
  if (project.next_image !== null)
    return {
      at: 1,
      text: `${ready} dari ${project.images} gambar sudah selesai dilabeli.`,
      action: ready ? 'Lanjutkan melabeli' : 'Mulai melabeli',
      href: `${base}/gambar/${project.next_image}`,
    }
  if (project.guide && plan) {
    const loose = [
      plan.loose_videos.length && `${plan.loose_videos.length} video`,
      plan.loose_photos && `${plan.loose_photos} foto`,
    ].filter(Boolean)
    if (loose.length)
      return {
        at: 2,
        text: `Semua gambar selesai dilabeli. ${loose.join(' dan ')} belum punya petak.`,
        action: 'Isi petak',
        href: plan.loose_videos.length ? `${base}/video` : base,
      }
    const plots = plan.plots.filter((plot) => plot.videos + plot.photos > 0)
    if (plots.length < 3)
      return {
        at: 2,
        text: `Baru ada ${plots.length} petak. Train, val, dan test harus berasal dari petak yang berbeda, jadi butuh minimal 3.`,
        action: 'Tambah video',
        href: `${base}/video`,
      }
    if (plots.some((plot) => plot.split === null))
      return { at: 2, text: 'Tentukan petak mana untuk train, val, dan test.', action: 'Bagi petak', href: `${base}/petak` }
    if (!plan.locked)
      return { at: 2, text: 'Kunci pembagian petak sebelum training pertama.', action: 'Buka tab Petak', href: `${base}/petak` }
  }
  return {
    at: project.guide ? 3 : 2,
    text: `Semua ${project.images} gambar selesai. Dataset siap diekspor.`,
    action: 'Ekspor dataset YOLO',
    href: `${base}/ekspor`,
  }
}

export function NextStep({ project, tab }: { project: Project; tab: string }) {
  const [extra, setExtra] = useState<{ videos: Video[]; plan: Plan | null } | null>(null)
  useEffect(() => {
    let active = true
    Promise.all([
      api<Video[]>(`/projects/${project.id}/videos`),
      project.guide ? api<Plan>(`/projects/${project.id}/plan`) : null,
    ])
      .then(([videos, plan]) => active && setExtra({ videos, plan }))
      // Hanya petunjuk; tab di bawahnya menampilkan galatnya sendiri.
      .catch(() => undefined)
    return () => {
      active = false
    }
  }, [project])
  if (!extra) return <div className="mt-5 h-24" />

  const advice = adviseNext(project, extra.videos, extra.plan)
  const names = ['Impor', 'Labeli', ...(project.guide ? ['Bagi petak'] : []), 'Ekspor']
  const steps: Step[] = names.map((name, index) => ({
    name,
    state: index < advice.at ? 'done' : index === advice.at ? 'now' : 'later',
  }))
  const here = advice.href === `#/proyek/${project.id}${tab && `/${tab}`}`
  return (
    <section aria-label="Langkah berikutnya" className="mt-5 rounded-md border border-line bg-panel px-5 py-4">
      <ol className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
        {steps.map(({ name, state }, index) => (
          <li
            key={name}
            aria-current={state === 'now' ? 'step' : undefined}
            className={`flex items-center gap-2 ${state === 'now' ? 'font-semibold' : 'text-muted'}`}
          >
            <span
              className={`grid size-5 place-items-center rounded-full border text-xs ${state === 'done' ? 'border-good text-good' : state === 'now' ? 'border-ink bg-ink text-panel' : 'border-line'}`}
            >
              {state === 'done' ? '✓' : index + 1}
            </span>
            {name}
          </li>
        ))}
      </ol>
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
        <p className="min-w-0 flex-1 basis-72">{advice.text}</p>
        {/* Di tab yang sudah benar, tombolnya hanya mengulang apa yang ada di bawahnya. */}
        {!here && (
          <a href={advice.href} className={linkStyle}>
            {advice.action}
          </a>
        )}
      </div>
    </section>
  )
}
