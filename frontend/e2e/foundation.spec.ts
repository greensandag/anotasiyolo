import { expect, test } from '@playwright/test'

test('aplikasi terbuka, sehat, dan tidak menghubungi internet', async ({ page, baseURL }) => {
  const outside: string[] = []
  page.on('request', (request) => {
    if (!request.url().startsWith(baseURL!) && !request.url().startsWith('data:')) outside.push(request.url())
  })
  await page.goto('/#/status')
  await expect(page.getByRole('heading', { name: 'Sistem siap' })).toBeVisible()
  await page.getByRole('button', { name: 'Periksa ulang' }).click()
  await expect(page.getByRole('heading', { name: 'Sistem siap' })).toBeVisible()
  expect(outside).toEqual([])
})
