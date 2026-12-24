import { expect, test } from '@playwright/test'
import { drag, imageFrame, png } from './helpers'

test('pedoman jagung: dari proyek baru sampai ekspor menurut petak', async ({ page, request }) => {
  await page.goto('/')
  await page.getByLabel('Nama proyek baru').fill('Pedoman jagung')
  await page.getByRole('button', { name: 'Buat proyek' }).click()
  await expect(page.getByRole('heading', { name: 'Pedoman jagung' })).toBeVisible()
  const id = Number(page.url().split('/').at(-1))
  const url = `/api/projects/${id}`
  for (const [index, plot] of ['L1_P01', 'L1_P2', 'L2_P03'].entries())
    await request.post(`${url}/images`, {
      multipart: { files: { name: `${plot}_a.png`, mimeType: 'image/png', buffer: png(400, 300, index) } },
    })
  await page.reload()
  await page.getByRole('link', { name: /L1_P01_a/ }).first().click()

  const at = await imageFrame(page, 400, 300)
  await expect(page.getByText('Jaringan daun hilang')).toBeVisible()
  await page.keyboard.press('g')
  await expect(page.getByTestId('guide')).toContainText('Sisi pendek di bawah 12 piksel')
  for (const picture of await page.getByTestId('guide').locator('img').all())
    expect(await picture.evaluate((image: HTMLImageElement) => image.decode().then(() => image.naturalWidth))).toBeGreaterThan(500)
  await page.getByRole('button', { name: 'Tutup' }).click()

  await drag(page, at(20, 20), at(28, 60))
  await expect(page.getByText('(ragu)')).toHaveCount(1)
  await drag(page, at(100, 100), at(160, 160))
  await expect(page.getByTestId('object-count')).toHaveText('2')
  await expect(page.getByText('(ragu)')).toHaveCount(1)
  for (let i = 0; i < 2; i++) {
    await page.keyboard.press('Enter')
    await expect(page.getByTestId('position')).toHaveText(`${i + 2}/3`)
    // Tunggu gambar berikutnya benar-benar terbuka sebelum menggambar.
    await expect(page.getByTestId('object-count')).toHaveText('0')
    await imageFrame(page, 400, 300)
    await drag(page, at(100, 100), at(160, 160))
    await expect(page.getByTestId('object-count')).toHaveText('1')
  }
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('image-status')).toHaveText('Selesai')
  await expect(page.getByTestId('save-state')).toHaveText('Tersimpan')

  await page.goto(`/#/proyek/${id}/petak`)
  for (const [plot, split] of [['L1_P01', 'train'], ['L1_P02', 'val'], ['L2_P03', 'test']] as const) {
    await page.getByLabel(`Split ${plot}`).selectOption(split)
    await expect(page.getByLabel(`Split ${plot}`)).toHaveValue(split)
  }
  await page.getByRole('button', { name: 'Kunci pembagian' }).click()
  await expect(page.getByText('Pembagian terkunci')).toBeVisible()
  await expect(page.getByLabel('Split L2_P03')).toBeDisabled()

  await page.getByRole('link', { name: 'Ekspor', exact: true }).click()
  await expect(page.getByLabel(/Menurut rencana petak/)).toBeChecked()
  await expect(page.getByText('Pembagiannya sudah dikunci')).toBeVisible()
  await page.getByRole('button', { name: 'Ekspor dataset' }).click()
  await expect(page.getByRole('link', { name: 'Unduh ZIP' })).toBeVisible({ timeout: 30_000 })
})

test('proyek lama: pedoman diterapkan tanpa mengubah kelas yang ada', async ({ page, request }) => {
  const project = (await (await request.post('/api/projects', { data: { name: 'Proyek lama' } })).json()) as { id: number }
  await request.post(`/api/projects/${project.id}/classes`, { data: { name: 'kerusakan' } })
  await page.goto(`/#/proyek/${project.id}/petak`)
  await page.getByRole('button', { name: 'Terapkan pedoman' }).click()
  await expect(page.getByRole('button', { name: 'Baca pedoman' })).toBeVisible()
  await page.getByRole('link', { name: 'Kelas', exact: true }).click()
  await expect(page.getByLabel('Nama kelas kerusakan')).toHaveValue('kerusakan')
  await expect(page.getByLabel('Definisi tepi_rusak')).toHaveValue(/Tepi daun terpotong/)
})
