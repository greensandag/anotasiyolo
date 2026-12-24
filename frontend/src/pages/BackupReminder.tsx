import { useEffect, useState } from 'react'
import { api, type BackupInfo } from '../api'

const WEEK = 7 * 24 * 3600 * 1000

/** Hanya muncul jika ada label yang belum aman di tempat lain. */
export function BackupReminder({ objects }: { objects: number }) {
  const [info, setInfo] = useState<BackupInfo | null>(null)
  useEffect(() => {
    if (objects)
      api<BackupInfo>('/backup')
        .then(setInfo)
        .catch(() => undefined)
  }, [objects])
  if (!info || !objects) return null
  const age = info.downloaded ? Date.now() - new Date(info.downloaded).getTime() : Infinity
  if (age < WEEK) return null
  return (
    <p className="mb-4 border-l-2 border-accent pl-3 text-sm" data-testid="backup-reminder">
      {info.downloaded
        ? `Cadangan terakhir ${Math.floor(age / WEEK)} minggu lalu.`
        : `${objects} kotak Anda belum pernah dicadangkan.`}{' '}
      <a href="#/cadangan" className="font-medium underline">
        Cadangkan sekarang
      </a>
    </p>
  )
}
