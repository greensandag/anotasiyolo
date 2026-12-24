import type { ImportReport } from '../api'

const MAX_FILES = 20
const MAX_BYTES = 100 * 1024 * 1024
const MAX_LISTED = 200

/** Kirim bertahap: kemajuan terlihat, dan satu kegagalan tidak membatalkan semuanya. */
export function planBatches<T extends { name: string; size: number }>(files: T[]): T[][] {
  const batches: T[][] = []
  let current: T[] = []
  let bytes = 0
  for (const file of files) {
    if (current.length && (current.length >= MAX_FILES || bytes + file.size > MAX_BYTES)) {
      batches.push(current)
      current = []
      bytes = 0
    }
    current.push(file)
    bytes += file.size
  }
  if (current.length) batches.push(current)
  return batches
}

export function mergeReports(a: ImportReport | null, b: ImportReport): ImportReport {
  if (!a) return b
  const problems = [...a.problems, ...b.problems].slice(0, MAX_LISTED)
  const problem_count = a.problem_count + b.problem_count
  return {
    added: a.added + b.added,
    labeled: a.labeled + b.labeled,
    rotated: a.rotated + b.rotated,
    duplicates: a.duplicates + b.duplicates,
    missing_labels: a.missing_labels + b.missing_labels,
    orphan_labels: a.orphan_labels + b.orphan_labels,
    clipped: a.clipped + b.clipped,
    classes_added: [...a.classes_added, ...b.classes_added],
    problem_count,
    problems,
    problems_hidden: problem_count - problems.length,
  }
}
