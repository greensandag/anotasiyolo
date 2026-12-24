import { expect, test } from '@playwright/test'
import { imageFrame, painted, seedProject } from './helpers'

test('kondisi: ukur, ubah batas, saring, dan lihat box', async ({ page, request }) => {
  const project = await seedProject(request, 'Kondisi', { images: 3 })
  await request.put(`/api/images/${project.images[0]}/annotations`, {
    data: {
      version: 0,
      status: 'done',
      boxes: [{ class_id: project.classes[0], x: 100, y: 100, w: 80, h: 60 }],
    },
  })
  await page.goto(`/#/proyek/${project.id}/kondisi`)
  await expect(page.getByRole('img', { name: 'Sebaran kecerahan dan blur 3 gambar' })).toBeVisible()
  const dark = page.getByLabel('Gelap jika kecerahan di bawah')
  await dark.focus()
  await dark.press('End')
  await expect
    .poll(async () => ((await (await request.get(project.url)).json()) as { dark_below: number }).dark_below)
    .toBe(255)
  await page.getByRole('link', { name: /Gelap, kabur/ }).click()
  await expect(page.getByLabel('Filter kondisi')).toHaveValue('gelap-kabur')
  await page.getByLabel('Filter kondisi').selectOption('terang-tajam')
  await expect(page.getByText('Tidak ada gambar yang cocok')).toBeVisible()

  await page.goto(`/#/proyek/${project.id}/gambar/${project.images[0]}`)
  const at = await imageFrame(page, 400, 300)
  await page.keyboard.press('v')
  await painted(page)
  await page.mouse.click(...at(140, 130))
  await expect(page.getByRole('region', { name: 'Kondisi' })).toContainText('Box terpilih: gelap')
})

test('ekspor dengan tile', async ({ page, request }) => {
  const project = await seedProject(request, 'Tile', { images: 4, size: [900, 700] })
  for (const id of project.images)
    await request.put(`/api/images/${id}/annotations`, {
      data: {
        version: 0,
        status: 'done',
        boxes: project.classes.map((class_id, i) => ({ class_id, x: 50 + 600 * i, y: 80, w: 40, h: 30 })),
      },
    })
  await page.goto(`/#/proyek/${project.id}/ekspor`)
  await page.getByLabel('Potong gambar besar').check()
  await page.getByLabel(/Ukuran tile/).fill('100')
  await expect(page.getByText('Ukuran tile harus 160 sampai 4096 piksel.')).toBeVisible()
  await page.getByLabel(/Ukuran tile/).fill('320')
  await page.getByRole('button', { name: 'Ekspor dataset' }).click()
  await expect(page.getByRole('heading', { name: 'Dataset siap dipakai' })).toBeVisible({ timeout: 60_000 })
  const result = page.getByRole('region', { name: 'Hasil ekspor' })
  await expect(result).toContainText('Tile per kondisi')
  await expect(result).toContainText('imgsz=320')
  await expect(result).toContainText('evaluasi_per_kondisi.py')
})
