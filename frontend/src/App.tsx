import { lazy, Suspense } from 'react'
import { BackupPage } from './pages/BackupPage'
import { HelpPage } from './pages/HelpPage'
import { ProjectPage } from './pages/ProjectPage'
import { ProjectsPage } from './pages/ProjectsPage'
import { StatusPage } from './pages/StatusPage'
import { readFilter, useRoute } from './router'

const Editor = lazy(() => import('./editor/Editor'))

export default function App() {
  const { parts, query } = useRoute()
  const [section, projectId, sub, imageId] = parts
  if (section === 'status') return <StatusPage />
  if (section === 'cadangan') return <BackupPage />
  if (section === 'panduan') return <HelpPage />
  if (section === 'proyek' && Number(projectId)) {
    if (sub === 'gambar' && Number(imageId)) {
      return (
        <Suspense fallback={null}>
          <Editor key={projectId} projectId={Number(projectId)} imageId={Number(imageId)} filter={readFilter(query)} />
        </Suspense>
      )
    }
    if (sub === 'uji' && Number(imageId)) {
      return (
        <Suspense fallback={null}>
          <Editor
            key={`uji ${projectId}`}
            projectId={Number(projectId)}
            imageId={-Number(imageId)}
            filter={readFilter(query)}
          />
        </Suspense>
      )
    }
    return <ProjectPage key={projectId} projectId={Number(projectId)} tab={sub ?? ''} filter={readFilter(query)} />
  }
  return <ProjectsPage />
}
