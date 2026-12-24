import { expect, test } from 'vitest'
import { planBatches } from './upload'

test('file dibagi menurut jumlah dan ukuran tanpa ada yang hilang', () => {
  const small = Array.from({ length: 45 }, (_, i) => ({ name: `${i}.jpg`, size: 10 }))
  expect(planBatches(small).map((batch) => batch.length)).toEqual([20, 20, 5])
  const large = Array.from({ length: 3 }, (_, i) => ({ name: `${i}.zip`, size: 90 * 1024 * 1024 }))
  expect(planBatches(large).map((batch) => batch.length)).toEqual([1, 1, 1])
  expect(planBatches([])).toEqual([])
})
