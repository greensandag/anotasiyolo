import { expect, test, type Page } from '@playwright/test'
import { drag, imageFrame, png, seedProject } from './helpers'

/** Letak titik gambar di layar, dari zoom yang ditetapkan CanvasHandle.show. */
async function shown(page: Page, target: { x: number; y: number; w: number; h: number }) {
  const area = (await page.getByTestId('canvas').boundingBox())!
  const scale = Math.min(area.width / Math.max(target.w * 5, 160), area.height / Math.max(target.h * 5, 120))
  const left = area.x + area.width * 0.6 - (target.x + target.w / 2) * scale
  const top = area.y + area.height * 0.4 - (target.y + target.h / 2) * scale
  return (x: number, y: number) => [left + x * scale, top + y * scale] as const
}

test('latihan: setiap langkah diperiksa sampai selesai', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Mulai latihan' }).click()
  const panel = page.getByRole('region', { name: 'Latihan' })
  const next = () => panel.getByRole('button', { name: /^(Lanjut|Selesai)$/ }).click()
  await imageFrame(page, 1600, 900)

  await expect(panel).toContainText('Perbesar gambar')
  for (let i = 0; i < 3; i++) await page.keyboard.press('+')
  await expect(panel).toContainText('Bagus')
  await next()

  const hole = { x: 1011, y: 495, w: 54, h: 43 }
  let at = await shown(page, hole)
  await page.waitForTimeout(200)
  await drag(page, at(985, 470), at(1100, 570))
  await expect(panel).toContainText('terlalu longgar')
  await page.keyboard.press('Control+z')
  await drag(page, at(1011, 495), at(1065, 538))
  await expect(panel).toContainText('Pas.')
  await next()

  at = await shown(page, { x: 132, y: 43, w: 95, h: 125 })
  await page.waitForTimeout(200)
  await drag(page, at(132, 43), at(227, 168))
  await expect(panel).toContainText('masih berkelas lubang')
  await page.keyboard.press('Control+z')
  await page.keyboard.press('2')
  await drag(page, at(132, 43), at(227, 168))
  await expect(panel).toContainText('Benar.')
  await next()

  at = await shown(page, { x: 354, y: 329, w: 15, h: 19 })
  await page.waitForTimeout(200)
  await drag(page, at(353, 328), at(370, 349))
  await expect(panel).toContainText('Sekarang tekan U')
  await page.keyboard.press('u')
  await expect(panel).toContainText('Tepat.')
  await next()

  at = await shown(page, hole)
  await page.waitForTimeout(200)
  await page.keyboard.press('v')
  await drag(page, at(1038, 516), at(1045, 520))
  await expect(panel).toContainText('Berhasil.')
  await next()

  await page.keyboard.press('Enter')
  await expect(panel).toContainText('Gambar pertama selesai')
  await next()
  await expect(panel).toContainText('Gambar tanpa kerusakan')
  await imageFrame(page, 570, 400)
  await page.keyboard.press('n')
  await expect(panel).toContainText('Gambar bersih juga penting')
  await next()
  await expect(panel).toContainText('Latihan selesai')
  await panel.getByRole('button', { name: 'Buat proyek saya' }).click()
  await expect(page.getByLabel('Nama proyek baru')).toBeVisible()
  // Proyek latihan tidak mengotori daftar proyek.
  await expect(page.getByRole('link', { name: /Latihan melabeli/ })).toHaveCount(0)
})

test('proyek menunjukkan langkah berikutnya sampai semuanya selesai', async ({ page, request }) => {
  const project = await seedProject(request, 'Langkah', { images: 2 })
  await page.goto(`/#/proyek/${project.id}`)
  const steps = page.getByRole('region', { name: 'Langkah berikutnya' })
  await steps.getByRole('link', { name: 'Mulai melabeli' }).click()
  const at = await imageFrame(page, 400, 300)
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('hint')).toContainText('Belum ada kotak')
  await drag(page, at(50, 50), at(120, 120))
  await expect(page.getByTestId('hint')).toContainText('Sudah semua? Tekan Enter')
  await page.keyboard.press('n')
  await expect(page.getByTestId('hint')).toContainText('Masih ada 1 kotak')
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('position')).toHaveText('2/2')
  await expect(page.getByTestId('object-count')).toHaveText('0')
  await page.keyboard.press('n')
  const dialog = page.getByRole('dialog', { name: 'Semua gambar selesai' })
  await expect(dialog).toContainText('1 gambar ditandai tanpa objek')
  await dialog.getByRole('button', { name: 'Kembali ke proyek' }).click()
  await expect(steps).toContainText('Dataset siap diekspor')
})

test('gambar yang terlewat diberitahukan di akhir daftar', async ({ page, request }) => {
  const project = await seedProject(request, 'Terlewat', { images: 2 })
  await page.goto(`/#/proyek/${project.id}/gambar/${project.images[1]}`)
  await imageFrame(page, 400, 300)
  await expect(page.getByTestId('object-count')).toHaveText('0')
  await page.keyboard.press('n')
  await page.getByRole('button', { name: 'Buka yang belum selesai' }).click()
  await expect(page.getByTestId('position')).toHaveText('1/2')
})

test('foto bisa diseret ke halaman, dan panduan terbuka', async ({ page, request }) => {
  const project = await seedProject(request, 'Seret', { images: 0 })
  await page.goto(`/#/proyek/${project.id}`)
  await expect(page.getByText('Seret foto ke sini')).toBeVisible()
  const data = await page.evaluateHandle((bytes) => {
    const transfer = new DataTransfer()
    transfer.items.add(new File([new Uint8Array(bytes)], 'seret.png', { type: 'image/png' }))
    return transfer
  }, [...png(60, 40, 1)])
  await page.getByText('Seret foto ke sini').dispatchEvent('drop', { dataTransfer: data })
  await expect(page.getByRole('dialog', { name: 'Hasil impor' })).toContainText('1 gambar ditambahkan')
  await page.getByRole('dialog').getByRole('button', { name: 'Tutup' }).click()
  await page.getByRole('link', { name: 'Panduan' }).click()
  await expect(page.getByRole('heading', { name: 'Membagi data' })).toBeVisible()
})
