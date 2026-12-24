import { useEffect, useState } from 'react'
import { api, messageOf, type Status } from '../api'
import { navigate } from '../router'
import { Button, Dialog, ErrorNote } from '../ui'

/** Muncul setelah gambar terakhir di daftar ditandai. */
export function FinishDialog(props: {
  projectId: number
  videoId: number | null
  onOpen: (id: number) => void
  onClose: () => void
}) {
  const { projectId, videoId } = props
  const [found, setFound] = useState<{ total: number; empty: number; unfinished: number[] } | null>(null)
  const [error, setError] = useState('')
  const source = videoId === null ? '' : `&video_id=${videoId}`

  useEffect(() => {
    const count = (status: Status | '') =>
      api<number[]>(`/projects/${projectId}/image-ids?${status && `status=${status}`}${source}`).then((ids) => ids.length)
    Promise.all([
      count(''),
      count('no_objects'),
      api<number[]>(`/projects/${projectId}/image-ids?unfinished=true${source}`),
    ])
      .then(([total, empty, unfinished]) => setFound({ total, empty, unfinished }))
      .catch((reason: unknown) => setError(messageOf(reason)))
  }, [projectId, source])

  if (!found)
    return error ? (
      <Dialog title="Sudah di gambar terakhir" onClose={props.onClose}>
        <ErrorNote>{error}</ErrorNote>
      </Dialog>
    ) : null
  const left = found.unfinished.length
  const what = videoId === null ? 'gambar' : 'frame'
  const back = `/proyek/${projectId}${videoId === null ? '' : '/video'}`
  return (
    <Dialog title={left ? `Masih ada ${left} ${what} yang belum selesai` : videoId === null ? 'Semua gambar selesai' : 'Video ini selesai dilabeli'} onClose={props.onClose}>
      <div className="space-y-3 text-sm">
        {left ? (
          <p>
            Ini {what} terakhir di daftar, tetapi {left} dari {found.total} {what} terlewat atau perlu ditinjau lagi.
          </p>
        ) : (
          <p>
            Semua {found.total} {what} sudah siap diekspor dan tersimpan otomatis. Halaman proyek akan menunjukkan langkah
            berikutnya.
          </p>
        )}
        {found.empty > 0 && (
          <p>
            {found.empty} {what} ditandai tanpa objek.{' '}
            <a className="underline" href={`#/proyek/${projectId}?status=no_objects${source}`}>
              Periksa sekali lagi
            </a>{' '}
            bila ada yang ditandai terlalu cepat.
          </p>
        )}
      </div>
      <div className="mt-5 flex flex-wrap justify-end gap-2">
        <Button onClick={props.onClose}>Tetap di sini</Button>
        {left ? (
          <Button variant="primary" autoFocus onClick={() => props.onOpen(found.unfinished[0]!)}>
            Buka yang belum selesai
          </Button>
        ) : (
          <Button variant="primary" autoFocus onClick={() => navigate(back)}>
            Kembali ke proyek
          </Button>
        )}
      </div>
    </Dialog>
  )
}
