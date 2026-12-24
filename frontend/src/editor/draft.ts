import type { BoxData, ImageDetail, Status } from '../api'

/**
 * Salinan perubahan yang belum dikonfirmasi server. Ditulis langsung setiap kali ada perubahan,
 * jadi tetap ada walau browser ditutup sebelum penyimpanan selesai.
 */
export interface Draft {
  sha256: string
  version: number
  status: Status
  boxes: BoxData[]
}

const key = (imageId: number) => `anotasiyolo:draft:${imageId}`

export function writeDraft(imageId: number, draft: Draft) {
  try {
    localStorage.setItem(key(imageId), JSON.stringify(draft))
  } catch {
    // Penyimpanan penuh atau diblokir: penyimpanan ke server tetap berjalan.
  }
}

export function clearDraft(imageId: number) {
  try {
    localStorage.removeItem(key(imageId))
  } catch {
    // Lihat writeDraft.
  }
}

export function readDraft(image: ImageDetail): Draft | null {
  try {
    const draft = JSON.parse(localStorage.getItem(key(image.id)) ?? 'null') as Draft | null
    // ID bisa dipakai ulang setelah gambar dihapus, jadi isi gambarnya ikut dicocokkan.
    return draft?.sha256 === image.sha256 ? draft : null
  } catch {
    return null
  }
}
