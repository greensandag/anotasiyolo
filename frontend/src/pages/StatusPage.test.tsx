import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { useHealth, type Health } from '../health'
import { StatusPage } from './StatusPage'

const healthy: Health = {
  status: 'ok',
  version: '0.1.0',
  data_dir: '/data',
  database: { ok: true, revision: '0001', latest_revision: '0001' },
  tools: { ultralytics: null },
}

const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
const fetchMock = vi.fn<typeof fetch>()

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock)
  useHealth.setState({ health: null, failed: false, loading: false })
})

afterEach(() => {
  cleanup()
  fetchMock.mockReset()
})

test('menampilkan status dari server', async () => {
  fetchMock.mockResolvedValue(reply(healthy))
  render(<StatusPage />)
  expect(await screen.findByText('Sistem siap')).toBeTruthy()
  expect(screen.getByText('Siap, skema 0001')).toBeTruthy()
  expect(screen.getByText('Belum terpasang')).toBeTruthy()
})

test('menjelaskan database yang bermasalah (503)', async () => {
  const database = { ok: false, revision: null, latest_revision: '0001' }
  fetchMock.mockResolvedValue(reply({ ...healthy, status: 'error', database }, 503))
  render(<StatusPage />)
  expect(await screen.findByText('Skema tidak sesuai')).toBeTruthy()
})

test('pulih setelah server mati lalu diperiksa ulang', async () => {
  fetchMock.mockRejectedValueOnce(new TypeError('gagal'))
  render(<StatusPage />)
  expect(await screen.findByText('Server tidak menjawab')).toBeTruthy()
  fetchMock.mockResolvedValue(reply(healthy))
  fireEvent.click(screen.getByRole('button', { name: 'Periksa ulang' }))
  expect(await screen.findByText('Sistem siap')).toBeTruthy()
})
