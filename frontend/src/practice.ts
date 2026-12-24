import { useState } from 'react'
import { api, messageOf, type Project } from './api'
import { navigate } from './router'

/** Siapkan proyek latihan dari awal, lalu buka gambar pertamanya. */
export function useStartPractice() {
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState('')
  async function start() {
    setStarting(true)
    setError('')
    try {
      const project = await api<Project>('/practice', { method: 'POST' })
      navigate(`/proyek/${project.id}/gambar/${project.next_image}`)
    } catch (reason) {
      setError(messageOf(reason))
      setStarting(false)
    }
  }
  return { start, starting, error }
}
