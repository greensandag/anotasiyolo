import { beforeEach, expect, test, vi } from 'vitest'
import type { BoxData, ImageDetail, Status } from '../api'
import { readDraft, writeDraft } from './draft'
import { clipRect, isIgnored, rectFromPoints, scanCells } from './geometry'
import { useEditor } from './store'

/** Server tiruan dengan aturan versi yang sama seperti backend. */
const server = new Map<number, ImageDetail>()
let mode: 'ok' | 'offline' = 'ok'
let gate: Promise<void> | null = null

function reset(id: number, boxes: BoxData[] = [], status: Status = 'unannotated') {
  server.set(id, {
    id, project_id: 1, file_name: `${id}.jpg`, width: 100, height: 80, status, sha256: `sha${id}`, version: 0, boxes, video_id: null, timestamp_ms: null, brightness: null, blur: null, ignore_areas: [], scan: null,
  })
}

const fetchMock = vi.fn(async (url: string, options?: RequestInit) => {
  await gate
  if (mode === 'offline') throw new TypeError('offline')
  const image = server.get(Number(/images\/(\d+)/.exec(url)![1]))!
  if (options?.method !== 'PUT') return Response.json(image)
  const body = JSON.parse(options.body as string) as { version: number; status: Status; boxes: BoxData[] }
  if (body.version !== image.version) return Response.json({ detail: 'bentrok' }, { status: 409 })
  Object.assign(image, { version: image.version + 1, status: body.status, boxes: body.boxes })
  return Response.json({ version: image.version, status: image.status })
})

const editor = () => useEditor.getState()
const box = (x = 10): BoxData => ({ class_id: 1, x, y: 10, w: 20, h: 20, track: null, keyframe: true, uncertain: false })

beforeEach(async () => {
  vi.stubGlobal('fetch', fetchMock)
  localStorage.clear()
  mode = 'ok'
  gate = null
  for (const id of [1, 2]) reset(id)
  useEditor.setState({ image: null, save: 'saved' })
  await editor().load(1)
})

test('box dipotong ke tepi gambar', () => {
  expect(clipRect({ x: -5, y: 70, w: 20, h: 20 }, { width: 100, height: 80 })).toEqual({ x: 0, y: 70, w: 15, h: 10 })
  expect(clipRect({ x: 100, y: 0, w: 5, h: 5 }, { width: 100, height: 80 })).toBeNull()
  expect(rectFromPoints({ x: 9, y: 2 }, { x: 4, y: 8 })).toEqual({ x: 4, y: 2, w: 5, h: 6 })
})

test('perubahan tersimpan ke server dan draf dibersihkan', async () => {
  editor().add(1, box())
  expect(readDraft(server.get(1)!)?.boxes).toHaveLength(1)
  await editor().flush()
  expect(server.get(1)).toMatchObject({ version: 1, status: 'in_progress', boxes: [box()] })
  expect(readDraft(server.get(1)!)).toBeNull()
  expect(editor().save).toBe('saved')
})

test('undo dan redo minimal 100 langkah', async () => {
  for (let i = 0; i < 120; i++) editor().add(1, box(i / 2))
  for (let i = 0; i < 120; i++) editor().undo()
  expect(editor().boxes).toHaveLength(0)
  for (let i = 0; i < 120; i++) editor().redo()
  expect(editor().boxes).toHaveLength(120)
  await editor().flush()
  expect(server.get(1)!.boxes).toHaveLength(120)
})

test('perubahan selama penyimpanan berjalan ikut tersimpan', async () => {
  let open = () => {}
  gate = new Promise((resolve) => (open = resolve))
  editor().add(1, box(1))
  editor().add(1, box(2))
  gate = null
  open()
  await editor().flush()
  expect(server.get(1)!.boxes).toHaveLength(2)
})

test('pindah gambar menunggu penyimpanan', async () => {
  editor().add(1, box())
  await editor().load(2)
  expect(server.get(1)!.boxes).toHaveLength(1)
  expect(editor().image?.id).toBe(2)
  expect(editor().boxes).toHaveLength(0)
})

test('perubahan saat gambar berikutnya diunduh tidak salah tempat', async () => {
  const loading = editor().load(2)
  editor().add(1, box())
  await loading
  await editor().flush()
  expect(server.get(1)!.boxes).toHaveLength(1)
  expect(server.get(2)!.boxes).toHaveLength(0)
  expect(editor().image?.id).toBe(2)
})

test('server mati: draf dipulihkan saat gambar dibuka lagi', async () => {
  mode = 'offline'
  editor().add(1, box())
  await editor().flush()
  expect(editor().save).toBe('error')
  mode = 'ok'
  useEditor.setState({ image: null })
  await editor().load(1)
  expect(editor().boxes).toHaveLength(1)
  await editor().flush()
  expect(server.get(1)!.boxes).toHaveLength(1)
})

test('draf yang bertabrakan tidak dipakai diam-diam', async () => {
  writeDraft(1, { sha256: 'sha1', version: 0, status: 'in_progress', boxes: [box(1), box(2)] })
  Object.assign(server.get(1)!, { version: 5, boxes: [box(3)] })
  await editor().load(1)
  expect(editor().boxes).toHaveLength(1)
  expect(editor().recovery?.boxes).toHaveLength(2)
  editor().resolveRecovery(true)
  await editor().flush()
  expect(server.get(1)!.boxes).toHaveLength(2)
})

test('draf gambar lain dengan ID yang sama diabaikan', async () => {
  writeDraft(1, { sha256: 'lain', version: 0, status: 'in_progress', boxes: [box()] })
  await editor().load(1)
  expect(editor().boxes).toHaveLength(0)
  expect(editor().recovery).toBeNull()
})

test('konflik dua tab: timpa atau pakai versi terbaru', async () => {
  for (const choice of ['overwrite', 'discard'] as const) {
    reset(1)
    await editor().load(1)
    Object.assign(server.get(1)!, { version: 3, boxes: [box(5), box(6), box(7)] })
    editor().add(1, box())
    await editor().flush()
    expect(editor().save).toBe('conflict')
    await editor()[choice]()
    expect(editor().save).toBe('saved')
    expect(server.get(1)!.boxes).toHaveLength(choice === 'overwrite' ? 1 : 3)
    expect(editor().boxes).toHaveLength(choice === 'overwrite' ? 1 : 3)
  }
})

test('salin ke gambar lain mempertahankan posisi', async () => {
  editor().add(1, box())
  editor().copy()
  await editor().load(2)
  editor().paste()
  expect(editor().boxes[0]).toMatchObject(box())
  editor().paste()
  expect(editor().boxes).toHaveLength(2)
})

test('objek terkunci tidak terhapus atau berganti kelas', () => {
  editor().add(1, box())
  const id = editor().boxes[0]!.id
  editor().toggle('locked', id)
  editor().select(id)
  editor().remove([id])
  editor().setClass(2)
  expect(editor().boxes[0]!.class_id).toBe(1)
})

test('tanda ragu berlaku untuk box terpilih atau yang terakhir digambar', async () => {
  editor().add(1, box(1))
  editor().add(1, box(30))
  editor().toggleUncertain()
  expect(editor().boxes.map((item) => item.uncertain)).toEqual([false, true])
  editor().selectAll()
  editor().toggleUncertain()
  expect(editor().boxes.map((item) => item.uncertain)).toEqual([true, true])
  editor().toggleUncertain()
  editor().undo()
  await editor().flush()
  expect(server.get(1)!.boxes.map((item) => item.uncertain)).toEqual([true, true])
})

test('petak sisir menutupi gambar tepat sekali', () => {
  for (const [width, height, size] of [[3840, 2160, 960], [1920, 1080, 640], [401, 299, 200]] as const) {
    const cells = scanCells({ width, height }, size)
    expect(cells.reduce((sum, cell) => sum + cell.w * cell.h, 0)).toBe(width * height)
  }
  expect(scanCells({ width: 3840, height: 2160 }, 960)).toHaveLength(16)
  const cell = { x: 0, y: 100, w: 100, h: 100 }
  expect(isIgnored(cell, [[0, 90, 200, 200]])).toBe(true)
  expect(isIgnored(cell, [[0, 150, 200, 200]])).toBe(false)
})
