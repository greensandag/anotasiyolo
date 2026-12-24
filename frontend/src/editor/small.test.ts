import { beforeEach, expect, test, vi } from 'vitest'
import type { ImageDetail } from '../api'
import { useEditor } from './store'

const image = { id: 1, width: 400, height: 300, version: 0, video_id: null, sha256: 'a', ignore_areas: [] } as unknown as ImageDetail

beforeEach(() => {
  vi.stubGlobal('fetch', () => new Promise(() => undefined))
  useEditor.setState({ image, boxes: [], past: [], future: [], selected: [], locked: [], minSide: 12 })
})
const only = () => useEditor.getState().boxes[0]!

test('kotak kecil langsung ragu, dan pengguna bisa membatalkannya', () => {
  const editor = useEditor.getState()
  editor.add(1, { x: 10, y: 10, w: 40, h: 11 })
  expect(only().uncertain).toBe(true)
  editor.toggleUncertain()
  expect(only().uncertain).toBe(false)
  editor.change(only().id, { x: 12, y: 10, w: 40, h: 11 })
  expect(only().uncertain).toBe(false)
})

test('batasnya tepat 12 piksel, dan berlaku saat box dikecilkan', () => {
  const editor = useEditor.getState()
  editor.add(1, { x: 10, y: 10, w: 12, h: 12 })
  expect(only().uncertain).toBe(false)
  editor.change(only().id, { x: 10, y: 10, w: 12, h: 8 })
  expect(only().uncertain).toBe(true)
})

test('tanpa batas, tidak ada yang ditandai', () => {
  useEditor.setState({ minSide: 0 })
  useEditor.getState().add(1, { x: 10, y: 10, w: 2, h: 2 })
  expect(only().uncertain).toBe(false)
})
