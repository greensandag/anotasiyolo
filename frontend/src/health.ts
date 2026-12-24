import { create } from 'zustand'

export interface Health {
  status: 'ok' | 'error'
  version: string
  data_dir: string
  database: { ok: boolean; revision: string | null; latest_revision: string | null }
  tools: { ultralytics: string | null }
}

interface HealthState {
  health: Health | null
  failed: boolean
  loading: boolean
  check: () => Promise<void>
}

export const useHealth = create<HealthState>((set) => ({
  health: null,
  failed: false,
  loading: false,
  check: async () => {
    set({ loading: true })
    try {
      const response = await fetch('/health')
      // 503 tetap membawa rincian kesehatan, jadi isinya tetap dibaca.
      if (!response.ok && response.status !== 503) throw new Error(`HTTP ${response.status}`)
      set({ health: (await response.json()) as Health, failed: false, loading: false })
    } catch {
      set({ health: null, failed: true, loading: false })
    }
  },
}))
