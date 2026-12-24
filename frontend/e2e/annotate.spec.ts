import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { drag, imageFrame, png, seedProject } from './helpers'

interface Detail {
  status: string
  version: number
  boxes: { class_id: number; x: number; y: number; w: number; h: number }[]
}
const detail = async (request: APIRequestContext, id: number) =>
  (await (await request.get(`/api/images/${id}`)).json()) as Detail

const saved = (page: Page) => expect(page.getByTestId('save-state')).toHaveText('Tersimpan')
const count = (page: Page, value: number) => expect(page.getByTestId('object-count')).toHaveText(String(value))

function expectBox(actual: { x: number; y: number; w: number; h: number } | undefined, expected: number[]) {
  const values = [actual!.x, actual!.y, actual!.w, actual!.h]
  values.forEach((value, i) => expect(Math.abs(value - expected[i]!)).toBeLessThan(1.5))
}

test('alur lengkap: proyek, kelas, impor, anotasi, ekspor', async ({ page, request }) => {
  await page.goto('/')
  await page.getByLabel('Nama proyek baru').fill('Alur lengkap')
  await page.getByLabel('Pakai pedoman kerusakan daun jagung').uncheck()
  await page.getByRole('button', { name: 'Buat proyek' }).click()
  await page.getByTestId('file-input').setInputFiles([
    ...[1, 2, 3].map((i) => ({ name: `citra-${i}.png`, mimeType: 'image/png', buffer: png(400, 300, i) })),
    { name: 'rusak.png', mimeType: 'image/png', buffer: Buffer.from('x') },
  ])
  const summary = page.getByRole('dialog', { name: 'Hasil impor' })
  await expect(summary).toContainText('3 gambar ditambahkan')
  await expect(summary).toContainText('rusak.png')
  await summary.getByRole('button', { name: 'Tutup' }).click()

  await page.getByRole('link', { name: /citra-1/ }).click()
  await page.getByLabel('Kelas baru').fill('bangunan')
  await page.keyboard.press('Enter')
  await page.getByLabel('Kelas baru').fill('jalan')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: /jalan 2/ })).toBeVisible()
  await expect(page.getByTestId('position')).toHaveText('1/3')

  const at = await imageFrame(page, 400, 300)
  await drag(page, at(50, 40), at(150, 120))
  await page.keyboard.press('2')
  await drag(page, at(390, 290), at(300, 200))
  await count(page, 2)
  await page.keyboard.press('Control+z')
  await count(page, 1)
  await page.keyboard.press('Control+y')
  await count(page, 2)
  await saved(page)
  const id = Number(/gambar\/(\d+)/.exec(page.url())![1])
  const first = await detail(request, id)
  expectBox(first.boxes[0], [50, 40, 100, 80])
  expectBox(first.boxes[1], [300, 200, 90, 90])
  expect(first.boxes[0]!.class_id).not.toBe(first.boxes[1]!.class_id)

  await page.keyboard.press('Enter')
  await expect(page.getByTestId('position')).toHaveText('2/3')
  await count(page, 0)
  await page.keyboard.press('n')
  await expect(page.getByTestId('position')).toHaveText('3/3')
  expect((await detail(request, id)).status).toBe('done')
  expect((await detail(request, id + 1)).status).toBe('no_objects')

  await page.getByRole('link', { name: 'Alur lengkap' }).click()
  await page.getByRole('link', { name: 'Ekspor' }).click()
  await expect(page.getByText('2 gambar siap diekspor')).toBeVisible()
  await page.getByRole('button', { name: 'Ekspor dataset' }).click()
  await expect(page.getByRole('heading', { name: 'Dataset siap dipakai' })).toBeVisible({ timeout: 60_000 })
  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: 'Unduh ZIP' }).click()
  expect((await download).suggestedFilename()).toBe('Alur-lengkap-yolo26.zip')
})

test('geser, ubah ukuran, dan batas gambar', async ({ page, request }) => {
  const project = await seedProject(request, 'Ubah box', { images: 1 })
  await page.goto(`/#/proyek/${project.id}/gambar/${project.images[0]}`)
  await expect(page.getByTestId('position')).toHaveText('1/1')
  const at = await imageFrame(page, 400, 300)
  await drag(page, at(50, 50), at(150, 150))
  await page.keyboard.press('v')
  await drag(page, at(100, 100), at(120, 90))
  await saved(page)
  expectBox((await detail(request, project.images[0]!)).boxes[0], [70, 40, 100, 100])

  await drag(page, at(170, 140), at(220, 200))
  await saved(page)
  expectBox((await detail(request, project.images[0]!)).boxes[0], [70, 40, 150, 160])

  // Didorong jauh keluar: box berhenti di tepi dan ukurannya tetap.
  await drag(page, at(100, 100), at(399, 299))
  await saved(page)
  expectBox((await detail(request, project.images[0]!)).boxes[0], [250, 140, 150, 160])

  await page.keyboard.press('Delete')
  await count(page, 0)
})

test('zoom tidak menggeser hasil gambar', async ({ page, request }) => {
  const project = await seedProject(request, 'Zoom', { images: 1 })
  await page.goto(`/#/proyek/${project.id}/gambar/${project.images[0]}`)
  await expect(page.getByTestId('position')).toHaveText('1/1')
  const at = await imageFrame(page, 400, 300)
  const [x, y] = at(200, 150)
  await page.mouse.move(x, y)
  for (let i = 0; i < 5; i++) await page.mouse.wheel(0, -100)
  await page.mouse.down()
  await page.mouse.move(x + 80, y + 60, { steps: 5 })
  await page.mouse.up()
  await saved(page)
  await count(page, 1)
  const [box] = (await detail(request, project.images[0]!)).boxes
  expect(Math.abs(box!.x - 200)).toBeLessThan(1)
  expect(Math.abs(box!.y - 150)).toBeLessThan(1)
  expect(Math.abs(box!.w / box!.h - 80 / 60)).toBeLessThan(0.05)
})

// Browser bisa mati sebelum simpanan sampai ke server, atau sesudahnya tetapi sebelum jawabannya diterima.
for (const reached of [false, true]) {
  test(`anotasi tidak hilang ketika browser ditutup mendadak, simpanan ${reached ? 'sudah' : 'belum'} sampai`, async ({
    context,
    page,
    request,
  }) => {
    const project = await seedProject(request, `Tutup mendadak ${reached}`, { images: 1 })
    const id = project.images[0]!
    const address = `/#/proyek/${project.id}/gambar/${id}`
    const arrived = new Promise<void>((resolve) => {
      void page.route('**/annotations', async (route) => {
        if (!reached) return route.abort()
        await route.fetch()
        resolve()
      })
    })
    await page.goto(address)
    const at = await imageFrame(page, 400, 300)
    await drag(page, at(50, 40), at(150, 120))
    await count(page, 1)
    if (reached) await arrived
    await page.close({ runBeforeUnload: false })
    expect((await detail(request, id)).boxes).toHaveLength(reached ? 1 : 0)

    const reopened = await context.newPage()
    await reopened.goto(address)
    await count(reopened, 1)
    await saved(reopened)
    await expect(reopened.getByRole('alert')).toHaveCount(0)
    await expect.poll(async () => (await detail(request, id)).boxes.length).toBe(1)
    expectBox((await detail(request, id)).boxes[0], [50, 40, 100, 80])
  })
}

test('klik sebelum gambar tampil tidak merusak editor', async ({ page, request }) => {
  const project = await seedProject(request, 'Gambar lambat', { images: 1 })
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.route(`**/api/images/${project.images[0]}`, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 600))
    await route.continue()
  })
  await page.goto(`/#/proyek/${project.id}/gambar/${project.images[0]}`)
  await expect(page.getByTestId('position')).toHaveText('1/1')
  await drag(page, [500, 300], [600, 400])
  const at = await imageFrame(page, 400, 300)
  await count(page, 0)
  await drag(page, at(50, 40), at(150, 120))
  await count(page, 1)
  expect(errors).toEqual([])
})

test('dua tab tidak saling menimpa', async ({ context, page, request }) => {
  const project = await seedProject(request, 'Dua tab', { images: 1 })
  const address = `/#/proyek/${project.id}/gambar/${project.images[0]}`
  const other = await context.newPage()
  for (const tab of [page, other]) {
    await tab.goto(address)
    await expect(tab.getByTestId('position')).toHaveText('1/1')
  }
  const at = await imageFrame(page, 400, 300)
  await drag(page, at(10, 10), at(60, 60))
  await saved(page)
  await drag(other, at(100, 100), at(200, 200))
  await expect(other.getByRole('alert')).toContainText('sudah diubah di tempat lain')
  await other.getByRole('button', { name: 'Pakai versi terbaru' }).click()
  await count(other, 1)
  expectBox((await detail(request, project.images[0]!)).boxes[0], [10, 10, 50, 50])
})

test('kelas: ubah nama, urutkan, gabung', async ({ page, request }) => {
  const project = await seedProject(request, 'Kelas', { images: 0, classes: ['a', 'b', 'c'] })
  await page.goto(`/#/proyek/${project.id}/kelas`)
  await page.getByRole('button', { name: 'Naikkan c' }).click()
  await expect(page.getByLabel(/^Nama kelas [abc]$/).nth(1)).toHaveValue('c')
  await page.getByLabel('Nama kelas a', { exact: true }).fill('atap')
  await page.keyboard.press('Enter')
  await expect(page.getByLabel('Nama kelas atap')).toBeVisible()
  await page.getByRole('button', { name: 'Gabung' }).nth(2).click()
  await page.getByRole('button', { name: 'Gabungkan' }).click()
  await expect(page.getByRole('button', { name: 'Gabung', exact: true })).toHaveCount(2)
})

test('kelas berikutnya bisa diketik sebelum server menjawab', async ({ page, request }) => {
  const project = await seedProject(request, 'Ketik cepat', { images: 1, classes: [] })
  await page.route('**/classes', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 400))
    await route.continue()
  })
  for (const [address, field, label] of [
    [`/#/proyek/${project.id}/gambar/${project.images[0]}`, 'Kelas baru', 'atap'],
    [`/#/proyek/${project.id}/kelas`, 'Nama kelas baru', 'pohon'],
  ] as const) {
    await page.goto(address)
    const input = page.getByLabel(field, { exact: true })
    await input.fill(`${label} satu`)
    const answered = page.waitForResponse('**/classes')
    await input.press('Enter')
    await input.fill(`${label} dua`)
    await answered
    await page.waitForTimeout(100)
    await expect(input).toHaveValue(`${label} dua`)
    // Nama yang ditolak dikembalikan ke isian supaya bisa diperbaiki.
    await input.fill(`${label} satu`)
    await input.press('Enter')
    await expect(page.getByRole('alert')).toContainText('sudah ada')
    await expect(input).toHaveValue(`${label} satu`)
  }
})
