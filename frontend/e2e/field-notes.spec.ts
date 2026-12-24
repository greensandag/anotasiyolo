import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'

test('catatan lapangan dan pemilih frame', async ({ page, request }, info) => {
  const { id } = (await (await request.post('/api/projects', { data: { name: 'Catatan', guide: 'jagung' } })).json()) as {
    id: number
  }
  const python = process.platform === 'win32' ? '../backend/.venv/Scripts/python.exe' : '../backend/.venv/bin/python'
  const files = [2, 3].map((seconds) => {
    const path = info.outputPath(`${seconds}.avi`)
    execFileSync(python, ['../backend/tests/make_video.py', path, String(seconds)])
    return { name: `L1_P0${seconds}_20270110_siang_tajam_1${seconds}0cm.avi`, mimeType: 'video/avi', buffer: readFileSync(path) }
  })
  await page.goto(`/#/proyek/${id}/video`)
  await page.getByTestId('video-input').setInputFiles(files)
  const rows = page.getByRole('listitem').filter({ hasText: '_siang_tajam_' })
  await expect(rows).toHaveCount(2)

  // Jaraknya sudah terbaca dari nama file.
  await rows.nth(0).getByRole('button', { name: 'Catatan lapangan' }).click()
  await expect(page.getByLabel('Jarak ke tajuk')).toHaveValue('120')
  await page.getByLabel('Shutter').fill('1000')
  await page.getByLabel('ISO').fill('200')
  await page.getByLabel('Angin').selectOption('lemah')
  await page.getByRole('button', { name: 'Simpan catatan' }).click()
  await expect(rows.nth(0)).toContainText('120 cm, 1/1000, ISO 200, angin lemah')

  // Video berikutnya menyalin, kecuali jarak yang tertulis di namanya sendiri.
  await rows.nth(1).getByRole('button', { name: 'Catatan lapangan' }).click()
  await page.getByRole('button', { name: /^Salin dari/ }).click()
  await page.getByRole('button', { name: 'Simpan catatan' }).click()
  await expect(rows.nth(1)).toContainText('130 cm, 1/1000, ISO 200, angin lemah')

  // Latar video uji ini diam, jadi hampir semua framenya kembar.
  await expect(rows.nth(0).getByLabel('Cara mengambil frame')).toHaveValue('auto')
  await rows.nth(0).getByRole('button', { name: 'Ekstrak frame' }).click()
  await expect(page.getByText('Sisanya hampir kembar')).toBeVisible()
  await expect(rows.nth(0)).toContainText('/1 frame siap ekspor')
  await page.goto(`/#/proyek/${id}/petak`)
  await expect(page.getByText('Semua video punya catatan')).toBeVisible()
})
