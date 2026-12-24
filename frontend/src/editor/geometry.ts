import type { BoxData, Status } from '../api'

export interface Size {
  width: number
  height: number
}
export interface Rect {
  x: number
  y: number
  w: number
  h: number
}

/** Potong ke batas gambar. null jika tidak ada luas yang tersisa. */
export function clipRect({ x, y, w, h }: Rect, { width, height }: Size): Rect | null {
  const left = Math.max(0, x)
  const top = Math.max(0, y)
  const right = Math.min(width, x + w)
  const bottom = Math.min(height, y + h)
  return right > left && bottom > top ? { x: left, y: top, w: right - left, h: bottom - top } : null
}

export function rectFromPoints(a: { x: number; y: number }, b: { x: number; y: number }): Rect {
  return { x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(a.x - b.x), h: Math.abs(a.y - b.y) }
}

/** IoU dua kotak, 0 sampai 1. */
export function overlap(a: Rect, b: Rect) {
  const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)
  const h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y)
  return w > 0 && h > 0 ? (w * h) / (a.w * a.h + b.w * b.h - w * h) : 0
}

export const touching = (a: Rect, b: Rect) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h

export const sameRect = (a: Rect, b: Rect) => a.x === b.x && a.y === b.y && a.w === b.w && a.h === b.h

export const sameBoxes = (a: BoxData[], b: BoxData[]) =>
  a.length === b.length && a.every((box, i) => {
    const other = b[i]!
    return (
      box.class_id === other.class_id &&
      box.track === other.track &&
      box.keyframe === other.keyframe &&
      box.uncertain === other.uncertain &&
      sameRect(box, other)
    )
  })

/** Aturan yang sama dengan settle_status di backend/app/api.py. */
export function settleStatus(status: Status, objects: number): Status {
  if (objects && (status === 'unannotated' || status === 'no_objects')) return 'in_progress'
  if (!objects && status === 'done') return 'in_progress'
  return status
}

export type Cell = Rect

/** Petak mode sisir, sekitar 3:2. Harus sama dengan scan_cells di backend/app/tiling.py. */
export function scanCells({ width, height }: Size, size: number): Cell[] {
  const columns = Math.ceil(width / size)
  const rows = Math.ceil(height / ((size * 2) / 3))
  // Python membulatkan .5 ke genap; meniru itu menjaga tepi petak tetap sama.
  const round = (value: number) => {
    const floor = Math.floor(value)
    return value - floor === 0.5 ? floor + (floor % 2) : Math.round(value)
  }
  const xs = Array.from({ length: columns + 1 }, (_, i) => round((i * width) / columns))
  const ys = Array.from({ length: rows + 1 }, (_, i) => round((i * height) / rows))
  return Array.from({ length: rows * columns }, (_, i) => {
    const c = i % columns
    const r = Math.floor(i / columns)
    return { x: xs[c]!, y: ys[r]!, w: xs[c + 1]! - xs[c]!, h: ys[r + 1]! - ys[r]! }
  })
}

export const scanColumns = (width: number, size: number) => Math.ceil(width / size)

/** Petak yang hampir seluruhnya area abaikan tidak perlu diperiksa. */
export function isIgnored(cell: Cell, areas: [number, number, number, number][]) {
  let inside = 0
  for (let i = 0; i < 100; i++) {
    const x = cell.x + (((i % 10) + 0.5) / 10) * cell.w
    const y = cell.y + ((Math.floor(i / 10) + 0.5) / 10) * cell.h
    if (areas.some(([ax, ay, aw, ah]) => x >= ax && x < ax + aw && y >= ay && y < ay + ah)) inside += 1
  }
  return inside >= 95
}
