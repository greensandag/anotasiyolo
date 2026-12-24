import { useSyncExternalStore } from 'react'
import { CONDITIONS, STATUSES, type Condition, type Filter, type Status } from './api'

/** Alamat: #/status, #/proyek/1, #/proyek/1/gambar/5?status=done&class_id=2 */
function subscribe(listener: () => void) {
  window.addEventListener('hashchange', listener)
  return () => window.removeEventListener('hashchange', listener)
}

export function useRoute() {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash)
  const [path = '', query = ''] = hash.replace(/^#\/?/, '').split('?')
  return { parts: path.split('/'), query: new URLSearchParams(query) }
}

export function navigate(path: string, replace = false) {
  if (replace) window.location.replace(`#${path}`)
  else window.location.hash = path
}

export function readFilter(query: URLSearchParams): Filter {
  const status = query.get('status') as Status
  const condition = query.get('condition') as Condition
  return {
    status: STATUSES.includes(status) ? status : '',
    classId: Number(query.get('class_id')) || '',
    videoId: query.has('video_id') ? Number(query.get('video_id')) || 0 : '',
    condition: CONDITIONS.includes(condition) ? condition : '',
  }
}
