import { execFileSync } from 'node:child_process'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { drag, imageFrame, painted } from './helpers'

const backend = join(import.meta.dirname, '../../backend')
const python = join(backend, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python')

function makeVideo(name: string, seconds: number) {
  const path = join(mkdtempSync(join(tmpdir(), 'anotasiyolo-video-')), name)
  execFileSync(python, [join(backend, 'tests/make_video.py'), path, String(seconds)])
  return path
}

interface Box {
  x: number
  y: number
  w: number
  keyframe: boolean
}
const boxesOf = async (request: APIRequestContext, id: number) =>
  ((await (await request.get(`/api/images/${id}`)).json()) as { boxes: Box[] }).boxes

const saved = (page: Page) => expect(page.getByTestId('save-state')).toHaveText('Tersimpan')
const frame = (page: Page, number: number, total = 20) =>
  expect(page.getByTestId('frame-position')).toContainText(`Frame ${number}/${total},`)
const count = (page: Page, value: number) => expect(page.getByTestId('object-count')).toHaveText(String(value))

async function openVideo(page: Page, request: APIRequestContext, project: string, seconds = 4) {
  const { id } = (await (await request.post('/api/projects', { data: { name: project } })).json()) as { id: number }
  for (const name of ['ulat grayak', 'kutu daun']) await request.post(`/api/projects/${id}/classes`, { data: { name } })
  await page.goto(`/#/proyek/${id}/video`)
  await page.getByTestId('video-input').setInputFiles(makeVideo('ladang.avi', seconds))
  await page.getByLabel('Frame per detik').fill('5')
  await expect(page.getByText(`sekitar ${seconds * 5} frame`)).toBeVisible()
  await page.getByRole('button', { name: 'Ekstrak frame' }).click()
  await page.getByRole('link', { name: 'Mulai melabeli' }).last().click()
  await frame(page, 1, seconds * 5)
  const [video] = (await (await request.get(`/api/projects/${id}/videos`)).json()) as { id: number }[]
  const timeline = (await (await request.get(`/api/videos/${video!.id}/timeline`)).json()) as {
    frames: { id: number }[]
  }
  return { project: id, video: video!.id, frames: timeline.frames.map((item) => item.id) }
}

test('dua keyframe mengisi frame di antaranya', async ({ page, request }) => {
  const { frames } = await openVideo(page, request, 'Video interpolasi')
  const at = await imageFrame(page, 400, 300)
  await drag(page, at(40, 60), at(88, 96))
  await saved(page)

  // Sepuluh frame (2 detik) kemudian objek bergeser 60 piksel ke kanan dan 20 ke bawah.
  await page.keyboard.press('Shift+D')
  await frame(page, 11)
  await count(page, 0)
  await expect(page.getByText('Belum diteruskan')).toBeVisible()
  await page.keyboard.press('v')
  await painted(page)
  await drag(page, at(64, 78), at(124, 98))
  await count(page, 1)
  await saved(page)

  const middle = (await boxesOf(request, frames[5]!))[0]!
  expect(middle.keyframe).toBe(false)
  expect(Math.abs(middle.x - 70)).toBeLessThan(2)
  expect(Math.abs(middle.y - 70)).toBeLessThan(2)

  // Membatalkan keyframe kedua ikut membersihkan isian di antaranya.
  await page.keyboard.press('Control+z')
  await count(page, 0)
  await saved(page)
  expect(await boxesOf(request, frames[5]!)).toHaveLength(0)
  await page.keyboard.press('Control+y')
  await saved(page)
  expect(await boxesOf(request, frames[5]!)).toHaveLength(1)

  // Pilihan mengikuti objek yang sama saat pindah frame.
  await painted(page)
  await page.mouse.click(...at(124, 98))
  await expect(page.getByRole('heading', { name: 'Track 1. ulat grayak' })).toBeVisible()
  await page.keyboard.press('a')
  await frame(page, 10)
  await expect(page.getByText('hasil interpolasi')).toBeVisible()
})

test('ikuti otomatis, putar, lalu tandai selesai', async ({ page, request }) => {
  const { project, frames } = await openVideo(page, request, 'Video lacak')
  const at = await imageFrame(page, 400, 300)
  await drag(page, at(40, 60), at(88, 96))
  await saved(page)
  await page.keyboard.press('v')
  await painted(page)
  await page.mouse.click(...at(60, 80))
  await page.keyboard.press('t')
  await expect(page.getByText('Diikuti 19 frame')).toBeVisible({ timeout: 30_000 })
  for (const index of [5, 12, 19]) {
    const box = (await boxesOf(request, frames[index]!))[0]!
    expect(Math.abs(box.x - (40 + 6 * index))).toBeLessThan(4)
    expect(Math.abs(box.y - (60 + 2 * index))).toBeLessThan(4)
  }

  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  const started = Date.now()
  await page.keyboard.press('p')
  await frame(page, 20)
  // Video 4 detik diputar kira-kira pada kecepatan aslinya.
  expect(Date.now() - started).toBeGreaterThan(3000)
  expect(Date.now() - started).toBeLessThan(7000)
  await expect(page.getByRole('button', { name: 'Putar' })).toBeVisible()
  expect(errors).toEqual([])

  await page.goto(`/#/proyek/${project}/video`)
  await page.getByRole('button', { name: 'Tandai selesai' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Tandai selesai' }).click()
  await expect(page.getByText('1 track, 20/20 frame siap ekspor')).toBeVisible()
  await page.getByRole('link', { name: 'Ekspor', exact: true }).click()
  await page.getByRole('button', { name: 'Ekspor dataset' }).click()
  await expect(page.getByRole('alert')).toContainText('satu video')
})

test('objek hilang, pisah, gabung, dan hapus track', async ({ page, request }) => {
  const { frames } = await openVideo(page, request, 'Video track')
  const at = await imageFrame(page, 400, 300)
  await drag(page, at(40, 60), at(88, 96))
  await page.keyboard.press('Shift+D')
  await frame(page, 11)
  await page.getByRole('button', { name: 'Sudah hilang' }).click()
  await expect(page.getByText('Belum diteruskan')).toHaveCount(0)

  await drag(page, at(200, 60), at(250, 96))
  await saved(page)
  await page.keyboard.press('Shift+D')
  await frame(page, 20)
  await page.keyboard.press('f')
  await saved(page)
  await page.keyboard.press('Shift+A')
  await frame(page, 10)
  await page.keyboard.press('d')
  await page.keyboard.press('d')
  await page.keyboard.press('d')
  await frame(page, 13)
  await page.keyboard.press('v')
  await painted(page)
  await page.mouse.click(...at(225, 80))
  await expect(page.getByRole('heading', { name: 'Track 2. ulat grayak' })).toBeVisible()
  await page.getByRole('button', { name: 'Pisah di sini' }).click()
  await expect(page.getByRole('button', { name: '3. ulat grayak', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Track 3. ulat grayak' })).toHaveCount(0)
  await page.getByRole('button', { name: '3. ulat grayak', exact: true }).click()
  await page.getByRole('button', { name: 'Gabung' }).click()
  await page.getByRole('dialog').getByRole('combobox').selectOption({ label: '2. ulat grayak, frame 11 sampai 12' })
  await page.getByRole('button', { name: 'Gabungkan' }).click()
  await expect(page.getByRole('button', { name: '3. ulat grayak', exact: true })).toHaveCount(0)

  await page.getByRole('button', { name: '2. ulat grayak', exact: true }).click()
  await page.getByRole('button', { name: 'Hapus track' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Hapus track' }).click()
  await count(page, 0)
  expect(await boxesOf(request, frames[15]!)).toHaveLength(0)
  expect(await boxesOf(request, frames[0]!)).toHaveLength(1)
})
