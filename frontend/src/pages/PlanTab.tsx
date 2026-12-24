import { useCallback, useEffect, useState } from 'react'
import { api, CONDITION_LABEL, CONDITIONS, messageOf, type Plan, type Project, type Split } from '../api'
import { GuideDialog } from '../guide/GuideDialog'
import { Button, ConfirmDialog, ErrorNote, inputStyle } from '../ui'

const SPLITS: Split[] = ['train', 'val', 'test']

export function PlanTab({ project, reload }: { project: Project; reload: () => Promise<void> }) {
  const [plan, setPlan] = useState<Plan | null>(null)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [reading, setReading] = useState(false)
  const [unlocking, setUnlocking] = useState(false)

  const load = useCallback(
    () =>
      api<Plan>(`/projects/${project.id}/plan`)
        .then(setPlan)
        .catch((reason: unknown) => setError(messageOf(reason))),
    [project.id],
  )
  useEffect(() => {
    void load()
  }, [load])

  async function act(request: () => Promise<unknown>) {
    setError('')
    setMessage('')
    try {
      await request()
    } catch (reason) {
      setError(messageOf(reason))
    }
    // Tab Ekspor membaca kuncinya dari proyek.
    await Promise.all([load(), reload()])
  }
  const lock = (locked: boolean) =>
    act(() => api(`/projects/${project.id}/plan/lock`, { method: 'PUT', json: { locked } }))

  const open = plan?.checks.filter((check) => !check.ok) ?? []
  return (
    <div className="space-y-8">
      {project.guide ? (
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <p>
            Proyek ini memakai pedoman <strong className="font-semibold">kerusakan daun jagung</strong>.
          </p>
          <Button onClick={() => setReading(true)}>Baca pedoman</Button>
        </div>
      ) : (
        <section className="max-w-2xl rounded-md border border-line bg-panel p-5 text-sm" aria-label="Terapkan pedoman">
          <h2 className="mb-2 text-base font-semibold">Pedoman kerusakan daun jagung</h2>
          <p>
            Menambahkan kelas lubang, tepi_rusak, dan jendela beserta definisinya, menandai ragu kotak yang sisi pendeknya
            di bawah 12 piksel, dan membaca petak dari nama file seperti L1_P03_20270110_senja_kabur_150cm.mp4.
          </p>
          <p className="mt-2 text-muted">Kelas, label, dan kelompok yang sudah ada tidak diubah.</p>
          <Button
            variant="primary"
            className="mt-4"
            onClick={() =>
              void act(() => api(`/projects/${project.id}/guide`, { method: 'POST' }))
            }
          >
            Terapkan pedoman
          </Button>
        </section>
      )}
      <ErrorNote>{error}</ErrorNote>
      {message && (
        <p role="status" className="text-sm">
          {message}
        </p>
      )}

      {plan && (
        <section aria-label="Pembagian petak">
          <div className="mb-3 flex flex-wrap items-center gap-3">
            <h2 className="text-lg font-semibold">Petak</h2>
            {plan.locked && <span className="text-sm text-good">Pembagian terkunci</span>}
            {plan.plots.length > 0 && (
              <Button className="ml-auto" onClick={() => (plan.locked ? setUnlocking(true) : void lock(true))}>
                {plan.locked ? 'Buka kunci' : 'Kunci pembagian'}
              </Button>
            )}
          </div>
          {plan.plots.length === 0 ? (
            <p className="border border-dashed border-line px-6 py-10 text-center text-sm text-muted">
              Belum ada petak. Beri nama file seperti L1_P03_20270110_siang_tajam_150cm.mp4 sebelum impor, atau isi petaknya
              di tab Video.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm tabular-nums">
                <thead className="text-muted">
                  <tr>
                    <th className="pb-1 text-left font-normal">Petak</th>
                    {CONDITIONS.map((condition) => (
                      <th key={condition} className="px-2 pb-1 text-right font-normal">
                        {CONDITION_LABEL[condition]}
                      </th>
                    ))}
                    <th className="px-2 pb-1 text-right font-normal">Siap</th>
                    <th className="px-2 pb-1 text-right font-normal">Kotak pasti</th>
                    <th className="pb-1 pl-4 text-left font-normal">Split</th>
                  </tr>
                </thead>
                <tbody>
                  {plan.plots.map((plot) => {
                    const main = plot.videos + plot.photos > 0
                    return (
                      <tr key={plot.name} className="border-t border-line">
                        <th className="py-1.5 pr-3 text-left font-medium">
                          {plot.name}
                          {plot.robustness > 0 && (
                            <span className="block text-xs font-normal text-muted">
                              {plot.robustness} video uji ketahanan
                            </span>
                          )}
                        </th>
                        {CONDITIONS.map((condition) => (
                          <td
                            key={condition}
                            className={`px-2 text-right ${main && !plot.conditions[condition] ? 'text-bad' : ''}`}
                          >
                            {main && !plot.conditions[condition] ? 'belum ada' : plot.conditions[condition]}
                          </td>
                        ))}
                        <td className="px-2 text-right">
                          {plot.ready}/{plot.images}
                        </td>
                        <td className="px-2 text-right">{plot.objects}</td>
                        <td className="py-1 pl-4">
                          <select
                            aria-label={`Split ${plot.name}`}
                            className={`${inputStyle} !py-1 disabled:opacity-60`}
                            disabled={plan.locked && plot.split !== null}
                            value={plot.split ?? ''}
                            onChange={(event) =>
                              void act(() =>
                                api(`/projects/${project.id}/plan`, {
                                  method: 'PATCH',
                                  json: { splits: { [plot.name]: event.target.value || null } },
                                }),
                              )
                            }
                          >
                            <option value="">Belum dibagi</option>
                            {SPLITS.map((split) => (
                              <option key={split}>{split}</option>
                            ))}
                          </select>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
          {plan.plots.length > 0 && (
            <p className="mt-2 text-xs text-muted">
              Angka kondisi adalah jumlah gambar menurut hasil ukur, bukan menurut nama file. Pilih petak test sebelum
              training pertama.
            </p>
          )}
          {plan.loose_videos.length > 0 && (
            <p className="mt-3 text-sm">
              Belum punya petak: {plan.loose_videos.slice(0, 5).join(', ')}
              {plan.loose_videos.length > 5 && `, dan ${plan.loose_videos.length - 5} video lain`}.{' '}
              <a className="underline" href={`#/proyek/${project.id}/video`}>
                Isi di tab Video
              </a>
            </p>
          )}
        </section>
      )}

      {plan && (
        <section aria-label="Kesiapan data">
          <h2 className="text-lg font-semibold">Kesiapan data</h2>
          <p className="mb-3 text-sm text-muted">
            {plan.checks.length - open.length} dari {plan.checks.length} terpenuhi. Angka targetnya rekomendasi awal, bukan
            standar baku, dan tidak menghalangi ekspor.
          </p>
          <ul className="max-w-4xl divide-y divide-line border-y border-line text-sm">
            {plan.checks.map((check) => (
              <li key={check.title} className="grid gap-x-4 gap-y-0.5 py-2 sm:grid-cols-[5.5rem_17rem_1fr]">
                <span className={`font-medium ${check.ok ? 'text-good' : 'text-bad'}`}>
                  {check.ok ? 'Terpenuhi' : 'Belum'}
                </span>
                <span>{check.title}</span>
                <span className="text-muted">{check.detail}</span>
              </li>
            ))}
          </ul>
          {plan.small > 0 && (
            <Button
              className="mt-3"
              onClick={() =>
                void act(async () => {
                  const count = await api<number>(`/projects/${project.id}/small-uncertain`, { method: 'POST' })
                  setMessage(`${count} kotak ditandai ragu`)
                })
              }
            >
              Tandai ragu {plan.small} kotak kecil
            </Button>
          )}
        </section>
      )}

      {reading && (
        <GuideDialog classes={project.classes} minSide={project.min_side} onClose={() => setReading(false)} />
      )}
      {unlocking && (
        <ConfirmDialog
          title="Buka kunci pembagian?"
          action="Buka kunci"
          onClose={() => setUnlocking(false)}
          onConfirm={() => {
            setUnlocking(false)
            void lock(false)
          }}
        >
          Mengganti petak test setelah melihat hasil training membuat angka akhirnya tidak lagi jujur. Buka kunci hanya
          jika belum ada model yang dinilai dengan petak test ini.
        </ConfirmDialog>
      )}
    </div>
  )
}
