import { expect, test, type APIRequestContext } from '@playwright/test'
import { drag, imageFrame, painted, seedProject } from './helpers'

interface Detail {
  status: string
  boxes: { x: number; y: number; w: number; h: number; uncertain: boolean }[]
  ignore_areas: number[][]
  scan: { size: number; done: number[] } | null
}
const detail = async (request: APIRequestContext, id: number) =>
  (await (await request.get(`/api/images/${id}`)).json()) as Detail

test('area abaikan dan tanda ragu', async ({ page, request }) => {
  const project = await seedProject(request, 'Abaikan', { images: 1 })
  const id = project.images[0]!
  await page.goto(`/#/proyek/${project.id}/gambar/${id}`)
  const at = await imageFrame(page, 400, 300)
  await page.keyboard.press('i')
  await painted(page)
  await drag(page, at(0, 250), at(400, 300))
  const panel = page.getByRole('region', { name: 'Area abaikan' })
  await expect(panel.getByRole('button', { name: 'Hapus' })).toHaveCount(1)
  const [area] = (await detail(request, id)).ignore_areas
  expect(Math.abs(area![1]! - 250)).toBeLessThan(2)

  await page.keyboard.press('b')
  await painted(page)
  await drag(page, at(50, 50), at(90, 90))
  await page.keyboard.press('u')
  await expect(page.getByText('(ragu)')).toBeVisible()
  await expect(page.getByTestId('save-state')).toHaveText('Tersimpan')
  expect((await detail(request, id)).boxes[0]!.uncertain).toBe(true)
  await page.keyboard.press('u')
  await expect(page.getByText('(ragu)')).toHaveCount(0)
  await page.keyboard.press('Control+z')
  await expect(page.getByText('(ragu)')).toBeVisible()

  await panel.getByRole('button', { name: 'Hapus' }).click()
  await expect.poll(async () => (await detail(request, id)).ignore_areas).toEqual([])
})

test('mode sisir memeriksa semua petak lalu lanjut ke gambar berikutnya', async ({ page, request }) => {
  const project = await seedProject(request, 'Sisir', { images: 2, size: [1600, 1000] })
  const [first, second] = project.images
  // Petak 960: 2 x 2. Baris bawah hampir seluruhnya area abaikan.
  await request.put(`/api/images/${first}/ignore-areas`, { data: { areas: [[800, 500, 800, 500]] } })
  await page.goto(`/#/proyek/${project.id}/gambar/${first}`)
  await imageFrame(page, 1600, 1000)
  await expect(page.getByTestId('scan-progress')).toHaveText('1/4 bagian')
  await page.keyboard.press('x')
  await painted(page)
  // Petak pertama (800 x 500) kini memenuhi layar; gambar box di tengahnya.
  const area = (await page.getByTestId('canvas').boundingBox())!
  const [cx, cy] = [area.x + area.width / 2, area.y + area.height / 2]
  await drag(page, [cx - 30, cy - 20], [cx + 30, cy + 20])
  await expect(page.getByTestId('object-count')).toHaveText('1')
  await expect(page.getByTestId('save-state')).toHaveText('Tersimpan')
  const [box] = (await detail(request, first!)).boxes
  expect(Math.abs(box!.x + box!.w / 2 - 400)).toBeLessThan(2)
  expect(Math.abs(box!.y + box!.h / 2 - 250)).toBeLessThan(2)

  for (const progress of ['2/4 bagian', '3/4 bagian', '4/4 bagian']) {
    await page.keyboard.press('Enter')
    await expect(page.getByTestId('scan-progress')).toHaveText(progress)
  }
  await expect(page.getByTestId('hint')).toContainText('Semua bagian sudah diperiksa.')
  expect((await detail(request, first!)).scan).toEqual({ size: 960, done: [0, 1, 2, 3] })
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('position')).toHaveText('2/2')
  await expect(page.getByTestId('scan-progress')).toHaveText('0/4 bagian')
  expect((await detail(request, first!)).status).toBe('done')
  // Mode sisir tetap aktif. Enter beruntun tidak boleh menandai gambar kosong sebagai bersih.
  for (let i = 0; i < 4; i++) await page.keyboard.press('Enter')
  await expect(page.getByTestId('scan-progress')).toHaveText('4/4 bagian')
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('hint')).toContainText('tekan N')
  expect((await detail(request, second!)).status).toBe('unannotated')
  await page.keyboard.press('n')
  await expect.poll(async () => (await detail(request, second!)).status).toBe('no_objects')
  await page.goto(`/#/proyek/${project.id}`)
  await expect(page.getByText('Sudah disisir')).toHaveCount(2)
})

test('uji label: label pertama tersembunyi, lalu dibandingkan', async ({ page, request }) => {
  const project = await seedProject(request, 'Uji label', { images: 3 })
  for (const id of project.images)
    await request.put(`/api/images/${id}/annotations`, {
      data: { version: 0, status: 'done', boxes: [{ class_id: project.classes[0], x: 50, y: 50, w: 100, h: 80 }] },
    })
  await page.goto(`/#/proyek/${project.id}/uji`)
  await page.getByLabel('Nama pelabel').fill('Pelabel kedua')
  await page.getByLabel('Bagian gambar (%)').fill('67')
  await page.getByRole('button', { name: 'Buat uji' }).click()
  await expect(page.getByText('0/2 gambar selesai')).toBeVisible()
  await page.getByRole('link', { name: 'Mulai melabeli' }).click()
  await expect(page.getByText('label pertama disembunyikan')).toBeVisible()
  const at = await imageFrame(page, 400, 300)
  await expect(page.getByTestId('object-count')).toHaveText('0')
  await drag(page, at(50, 50), at(150, 130))
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('position')).toHaveText('2/2')
  await imageFrame(page, 400, 300)
  await expect(page.getByTestId('object-count')).toHaveText('0')
  await drag(page, at(250, 200), at(300, 250))
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('image-status')).toHaveText('Selesai')
  await expect(page.getByTestId('save-state')).toHaveText('Tersimpan')

  await page.getByRole('link', { name: 'Uji label', exact: true }).click()
  await expect(page.getByText('2/2 gambar selesai')).toBeVisible()
  const total = page.getByRole('row', { name: /^Semua/ })
  await expect(total).toContainText('0,50')
  await page.getByRole('button', { name: 'Bandingkan' }).click()
  await expect(page.getByRole('img', { name: 'Perbandingan label' }).locator('rect')).toHaveCount(2)
  for (const id of project.images) expect((await detail(request, id)).boxes).toHaveLength(1)
})
