import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test, type APIRequestContext } from '@playwright/test'
import { imageFrame, png, seedProject } from './helpers'

const LEAF = readFileSync(join(import.meta.dirname, '../../backend/app/latihan/daun-rusak.jpg'))

async function cornProject(request: APIRequestContext, name: string) {
  const project = (await (await request.post('/api/projects', { data: { name, guide: 'jagung' } })).json()) as {
    id: number
    classes: { id: number }[]
  }
  for (const [file, mimeType, buffer] of [
    ['daun.jpg', 'image/jpeg', LEAF],
    ['polos.png', 'image/png', png(400, 300, 1)],
  ] as const)
    await request.post(`/api/projects/${project.id}/images`, { multipart: { files: { name: file, mimeType, buffer } } })
  const ids = (await (await request.get(`/api/projects/${project.id}/image-ids`)).json()) as number[]
  return { ...project, ids }
}

test('titik mirip lubang diingatkan, diperiksa, dan dikotaki', async ({ page, request }) => {
  const project = await cornProject(request, 'Titik')
  await page.goto(`/#/proyek/${project.id}/gambar/${project.ids[0]}`)
  await imageFrame(page, 1600, 900)
  const panel = page.getByRole('region', { name: 'Titik mirip lubang' })
  await expect(panel).toBeVisible({ timeout: 15_000 })
  const hint = page.getByTestId('hint')

  // Selesai sekali: diingatkan. Tidak ada yang berubah.
  await page.keyboard.press('n')
  await expect(hint).toContainText('mirip lubang belum dikotaki')
  await expect(page.getByTestId('image-status')).toHaveText('Belum')

  await page.keyboard.press('c')
  await expect(hint).toContainText('Apakah ini kerusakan?')
  await page.keyboard.press('k')
  await expect(page.getByTestId('object-count')).toHaveText('1')
  // Sisanya dinyatakan bukan kerusakan, sampai habis.
  for (let i = 0; i < 8 && (await hint.textContent())!.includes('Apakah ini'); i++) await page.keyboard.press('c')
  await expect(panel).toHaveCount(0)
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('position')).toHaveText('2/2')
})

test('pengingat bisa dilewati dengan menekan sekali lagi', async ({ page, request }) => {
  const project = await cornProject(request, 'Lewati')
  await page.goto(`/#/proyek/${project.id}/gambar/${project.ids[0]}`)
  await imageFrame(page, 1600, 900)
  await expect(page.getByRole('region', { name: 'Titik mirip lubang' })).toBeVisible({ timeout: 15_000 })
  await page.keyboard.press('n')
  await expect(page.getByTestId('hint')).toContainText('N sekali lagi')
  await page.keyboard.press('n')
  await expect(page.getByTestId('position')).toHaveText('2/2')
})

test('proyek tanpa pedoman tidak dicarikan titik', async ({ page, request }) => {
  const project = await seedProject(request, 'Tanpa titik', { images: 1 })
  const asked: string[] = []
  page.on('request', (sent) => sent.url().includes('/spots') && asked.push(sent.url()))
  await page.goto(`/#/proyek/${project.id}/gambar/${project.images[0]}`)
  await imageFrame(page, 400, 300)
  await page.waitForTimeout(800)
  expect(asked).toEqual([])
})
