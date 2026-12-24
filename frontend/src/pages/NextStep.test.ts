import { expect, test } from 'vitest'
import type { Plan, Project, Video } from '../api'
import { adviseNext } from './NextStep'

const project = (change: Partial<Project> = {}) =>
  ({ id: 1, guide: 'jagung', images: 10, videos: 1, next_image: null, status_counts: { done: 6, no_objects: 4 }, ...change }) as Project
const plan = (splits: (string | null)[], change: Partial<Plan> = {}) =>
  ({
    plots: splits.map((split, i) => ({ name: `L1_P0${i}`, split, videos: 1, photos: 0 })),
    locked: false,
    loose_videos: [],
    loose_photos: 0,
    ...change,
  }) as unknown as Plan
const video = (sample_fps: number | null) => ({ sample_fps }) as Video

test.each([
  ['proyek kosong', project({ images: 0, videos: 0 }), [], plan([]), 0, 'Impor video'],
  ['belum diekstrak', project({ images: 0 }), [video(null)], plan([]), 0, 'Ambil frame'],
  ['belum mulai', project({ next_image: 3, status_counts: {} }), [video(1)], plan([]), 1, 'Mulai melabeli'],
  ['setengah jalan', project({ next_image: 7 }), [video(1)], plan([]), 1, 'Lanjutkan melabeli'],
  ['tanpa petak', project(), [video(1)], plan([], { loose_videos: ['a.mp4'] }), 2, 'Isi petak'],
  ['petak kurang', project(), [video(1)], plan([null]), 2, 'Tambah video'],
  ['belum dibagi', project(), [video(1)], plan(['train', 'val', null]), 2, 'Bagi petak'],
  ['belum dikunci', project(), [video(1)], plan(['train', 'val', 'test']), 2, 'Buka tab Petak'],
  ['siap', project(), [video(1)], plan(['train', 'val', 'test'], { locked: true }), 3, 'Ekspor dataset YOLO'],
  ['tanpa pedoman', project({ guide: null }), [video(1)], null, 2, 'Ekspor dataset YOLO'],
] as const)('%s', (_, item, videos, plots, at, action) => {
  expect(adviseNext(item, [...videos], plots)).toMatchObject({ at, action })
})
