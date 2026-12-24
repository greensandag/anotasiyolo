import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import { seedProject } from './helpers'

// Dijalankan terakhir: pemulihan mengganti data semua tes.
test('cadangkan, hapus proyek, lalu pulihkan', async ({ page, request }) => {
  const project = await seedProject(request, 'Berharga', { images: 1 })
  await request.put(`/api/images/${project.images[0]}/annotations`, {
    data: { version: 0, status: 'done', boxes: [{ class_id: project.classes[0], x: 5, y: 5, w: 50, h: 50 }] },
  })
  await page.goto('/')
  await expect(page.getByTestId('backup-reminder')).toContainText('belum pernah dicadangkan')
  await page.getByRole('link', { name: 'Cadangkan sekarang' }).click()
  const saving = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Cadangkan sekarang' }).click()
  const file = await saving
  expect(file.suggestedFilename()).toMatch(/^anotasiyolo-cadangan-\d{8}-\d{6}\.zip$/)
  await expect(page.getByText('Pindahkan ke Google Drive')).toBeVisible()
  const content = readFileSync(await file.path())

  await request.delete(project.url)
  await page.goto('/')
  await expect(page.getByRole('link', { name: 'Lanjutkan Berharga' })).toHaveCount(0)
  await expect(page.getByText('Berharga', { exact: true })).toHaveCount(0)
  await expect(page.getByTestId('backup-reminder')).toHaveCount(0)

  await page.goto('/#/cadangan')
  await page.getByTestId('restore-input').setInputFiles({ name: 'cadangan.zip', mimeType: 'application/zip', buffer: Buffer.from('salah') })
  await page.getByRole('dialog').getByRole('button', { name: 'Pulihkan' }).click()
  await expect(page.getByRole('alert')).toContainText('rusak atau bukan cadangan')
  await page.getByTestId('restore-input').setInputFiles({ name: 'cadangan.zip', mimeType: 'application/zip', buffer: content })
  await page.getByRole('dialog').getByRole('button', { name: 'Pulihkan' }).click()
  await expect(page.getByText('Berharga', { exact: true })).toBeVisible()
  const image = (await (await request.get(`/api/images/${project.images[0]}`)).json()) as { boxes: unknown[] }
  expect(image.boxes).toHaveLength(1)
})
