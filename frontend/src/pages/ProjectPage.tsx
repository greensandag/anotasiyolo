import { useCallback, useEffect, useState } from 'react'
import { api, messageOf, type Filter, type Project } from '../api'
import { ErrorNote, Page } from '../ui'
import { AgreementTab } from './AgreementTab'
import { ClassesTab } from './ClassesTab'
import { ConditionsTab } from './ConditionsTab'
import { ExportTab } from './ExportTab'
import { GalleryTab } from './GalleryTab'
import { NextStep } from './NextStep'
import { PlanTab } from './PlanTab'
import { VideoTab } from './VideoTab'

const tabs = [
  ['', 'Gambar'],
  ['video', 'Video'],
  ['kelas', 'Kelas'],
  ['kondisi', 'Kondisi'],
  ['petak', 'Petak'],
  ['uji', 'Uji label'],
  ['ekspor', 'Ekspor'],
] as const

export function ProjectPage({ projectId, tab, filter }: { projectId: number; tab: string; filter: Filter }) {
  const [project, setProject] = useState<Project | null>(null)
  const [error, setError] = useState('')

  const reload = useCallback(
    () =>
      api<Project>(`/projects/${projectId}`)
        .then(setProject)
        .catch((reason: unknown) => setError(messageOf(reason))),
    [projectId],
  )
  useEffect(() => {
    void reload()
  }, [reload])

  return (
    <Page>
      <ErrorNote>{error}</ErrorNote>
      {project && (
        <main>
          <a href="#/" className="text-sm text-muted hover:text-ink">
            Semua proyek
          </a>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight break-words">{project.name}</h1>
          {project.guide !== 'latihan' && <NextStep project={project} tab={tab} />}
          <nav className="mt-5 mb-6 flex gap-6 overflow-x-auto border-b border-line">
            {tabs.map(([key, label]) => (
              <a
                key={key}
                href={`#/proyek/${projectId}${key && `/${key}`}`}
                aria-current={tab === key ? 'page' : undefined}
                className="border-b-2 whitespace-nowrap border-transparent pb-2 text-sm font-medium text-muted hover:text-ink aria-[current]:border-accent aria-[current]:text-ink"
              >
                {label}
              </a>
            ))}
          </nav>
          {tab === 'video' ? (
            <VideoTab project={project} reload={reload} />
          ) : tab === 'kelas' ? (
            <ClassesTab project={project} onChange={setProject} />
          ) : tab === 'kondisi' ? (
            <ConditionsTab project={project} onChange={setProject} reload={reload} />
          ) : tab === 'petak' ? (
            <PlanTab project={project} reload={reload} />
          ) : tab === 'uji' ? (
            <AgreementTab project={project} />
          ) : tab === 'ekspor' ? (
            <ExportTab project={project} />
          ) : (
            <GalleryTab project={project} filter={filter} reload={reload} />
          )}
        </main>
      )}
    </Page>
  )
}
