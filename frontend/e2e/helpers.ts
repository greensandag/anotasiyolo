import { crc32, deflateSync } from 'node:zlib'
import type { APIRequestContext, Page } from '@playwright/test'

/** PNG berisi gradasi; `seed` membuat isinya berbeda. */
export function png(width: number, height: number, seed: number) {
  const rows = Buffer.alloc((width * 3 + 1) * height)
  for (let y = 0; y < height; y++) {
    const start = y * (width * 3 + 1) + 1
    for (let x = 0; x < width; x++) {
      rows[start + x * 3] = (x * 255) / width
      rows[start + x * 3 + 1] = (y * 255) / height
      rows[start + x * 3 + 2] = seed * 40
    }
  }
  const chunk = (type: string, data: Buffer) => {
    const body = Buffer.concat([Buffer.from(type), data])
    const size = Buffer.alloc(4)
    const check = Buffer.alloc(4)
    size.writeUInt32BE(data.length)
    check.writeUInt32BE(crc32(body))
    return Buffer.concat([size, body, check])
  }
  const header = Buffer.alloc(13)
  header.writeUInt32BE(width, 0)
  header.writeUInt32BE(height, 4)
  header.set([8, 2, 0, 0, 0], 8)
  return Buffer.concat([
    Buffer.from('89504e470d0a1a0a', 'hex'),
    chunk('IHDR', header),
    chunk('IDAT', deflateSync(rows, { level: 1 })),
    chunk('IEND', Buffer.alloc(0)),
  ])
}

export async function seedProject(
  request: APIRequestContext,
  name: string,
  { images = 3, classes = ['bangunan', 'jalan'], size = [400, 300] as [number, number] } = {},
) {
  const project = (await (await request.post('/api/projects', { data: { name } })).json()) as { id: number }
  const url = `/api/projects/${project.id}`
  for (const label of classes) await request.post(`${url}/classes`, { data: { name: label } })
  for (let i = 0; i < images; i++)
    await request.post(`${url}/images`, {
      multipart: { files: { name: `${i}.png`, mimeType: 'image/png', buffer: png(...size, i) } },
    })
  const page = (await (await request.get(`${url}/images`)).json()) as { items: { id: number }[] }
  const detail = (await (await request.get(url)).json()) as { classes: { id: number }[] }
  return { id: project.id, url, images: page.items.map((item) => item.id), classes: detail.classes.map((c) => c.id) }
}

/** Letak gambar di layar setelah dipaskan, dihitung seperti di Canvas.tsx. */
export async function imageFrame(page: Page, width: number, height: number) {
  await page.locator('[data-testid=canvas][data-ready=true]').waitFor()
  const area = (await page.getByTestId('canvas').boundingBox())!
  const scale = Math.min((area.width - 32) / width, (area.height - 32) / height)
  const left = area.x + (area.width - width * scale) / 2
  const top = area.y + (area.height - height * scale) / 2
  return (x: number, y: number) => [left + x * scale, top + y * scale] as const
}

export async function drag(page: Page, from: readonly [number, number], to: readonly [number, number]) {
  await page.mouse.move(...from)
  await page.mouse.down()
  await page.mouse.move((from[0] + to[0]) / 2, (from[1] + to[1]) / 2, { steps: 4 })
  await page.mouse.move(...to, { steps: 4 })
  await page.mouse.up()
}

/** Tunggu kanvas digambar ulang. Konva baru mengenali klik setelah itu, sekitar 16 ms. */
export async function painted(page: Page) {
  // Sebelum gambarnya tampil, kanvas sengaja mengabaikan objek.
  await page.locator('[data-testid=canvas][data-ready=true]').waitFor()
  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
}
