import { create } from 'zustand'
import { api, ApiError, messageOf, resourceOf, type BoxData, type Area, type ImageDetail, type Status } from '../api'
import { clearDraft, readDraft, writeDraft, type Draft } from './draft'
import { clipRect, sameBoxes, settleStatus, type Rect } from './geometry'

export interface Box extends BoxData {
  id: string
}
export type Tool = 'select' | 'box' | 'ignore'
export type SaveState = 'saved' | 'saving' | 'error' | 'conflict'

const HISTORY_LIMIT = 200
const RETRY_MS = 3000

interface EditorState {
  image: ImageDetail | null
  loadError: string
  boxes: Box[]
  status: Status
  past: Box[][]
  future: Box[][]
  selected: string[]
  hidden: string[]
  locked: string[]
  tool: Tool
  classId: number | null
  /** Milik proyek: box dengan sisi pendek di bawah ini otomatis ragu. */
  minSide: number
  save: SaveState
  saveError: string
  /** Perubahan lama yang bertabrakan dengan isi server; pengguna yang memilih. */
  recovery: Draft | null
  /** Naik setiap kali isi server berubah, supaya garis waktu dimuat ulang. */
  saves: number
  lastAdded: string | null
  /** Track yang dipilih begitu frame berikutnya terbuka. */
  wantedTrack: number | null

  load: (imageId: number) => Promise<void>
  flush: () => Promise<void>
  overwrite: () => Promise<void>
  discard: () => Promise<void>
  /** Ambil ulang gambar ini setelah server mengubahnya, misalnya oleh pelacakan. */
  reload: () => Promise<void>
  resolveRecovery: (restore: boolean) => void

  setTool: (tool: Tool) => void
  setClass: (classId: number) => void
  setStatus: (status: Status) => void
  select: (id: string | null, add?: boolean) => void
  selectAll: () => void
  toggle: (list: 'hidden' | 'locked', id: string) => void

  add: (classId: number, rect: Rect) => void
  /** Letakkan objek dari frame sebelumnya di frame ini sebagai keyframe. */
  adopt: (objects: { track: number; class_id: number; rect: Rect }[]) => void
  change: (id: string, rect: Rect) => void
  remove: (ids: string[]) => void
  /** Tandai ragu, atau batalkan. Tanpa pilihan, berlaku untuk box yang terakhir digambar. */
  toggleUncertain: () => void
  saveAreas: (areas: Area[]) => Promise<void>
  undo: () => void
  redo: () => void
  copy: () => void
  paste: () => void
}

let nextId = 0
const withIds = (boxes: BoxData[]): Box[] =>
  boxes.map(({ class_id, x, y, w, h, track, keyframe, uncertain }) => ({
    id: `b${nextId++}`,
    class_id,
    x,
    y,
    w,
    h,
    track: track ?? null,
    keyframe: keyframe ?? true,
    uncertain: uncertain ?? false,
  }))
const plain = (boxes: Box[]): BoxData[] =>
  boxes.map(({ class_id, x, y, w, h, track, keyframe, uncertain }) => ({
    class_id,
    x,
    y,
    w,
    h,
    track,
    keyframe,
    uncertain,
  }))

/** Nomor acak, supaya klien bisa membuat track tanpa bertanya ke server. */
export const newTrack = () => 1 + Math.floor(Math.random() * (Number.MAX_SAFE_INTEGER - 1))

let clipboard: { imageId: number; videoId: number | null; boxes: BoxData[] } | null = null

const blank = {
  loadError: '',
  boxes: [] as Box[],
  past: [] as Box[][],
  future: [] as Box[][],
  selected: [] as string[],
  lastAdded: null as string | null,
  hidden: [] as string[],
  locked: [] as string[],
  save: 'saved' as SaveState,
  saveError: '',
  recovery: null,
}

export const useEditor = create<EditorState>((set, get) => {
  // Nomor perubahan terakhir dan nomor yang sudah dikonfirmasi server.
  let edits = 0
  let savedEdits = 0
  let running: Promise<void> | null = null
  let retry: ReturnType<typeof setTimeout> | undefined
  let loadToken = 0

  function storeDraft() {
    const { image, status, boxes } = get()
    if (image) writeDraft(image.id, { sha256: image.sha256, version: image.version, status, boxes: plain(boxes) })
  }

  function changed() {
    edits += 1
    storeDraft()
    void get().flush()
  }

  async function saveLoop() {
    while (savedEdits !== edits) {
      const { image, boxes, status } = get()
      if (!image) return
      const sending = edits
      set({ save: 'saving' })
      try {
        const result = await api<{ version: number; status: Status; boxes?: BoxData[] }>(`${resourceOf(image.id)}/annotations`, {
          method: 'PUT',
          json: { version: image.version, status, boxes: plain(boxes) },
        })
        savedEdits = sending
        if (get().image?.id !== image.id) return
        // Area abaikan atau petak sisir bisa berubah selama penyimpanan berjalan.
        set({ image: { ...get().image!, version: result.version }, saves: get().saves + 1 })
        if (edits === sending) {
          clearDraft(image.id)
          set({ save: 'saved', saveError: '', status: result.status })
          if (image.video_id && result.boxes) mergeServerBoxes(result.boxes)
        } else storeDraft()
      } catch (reason) {
        const status = reason instanceof ApiError ? reason.status : 0
        set({ save: status === 409 ? 'conflict' : 'error', saveError: messageOf(reason) })
        // 4xx tidak akan berhasil jika dikirim ulang apa adanya.
        if (status === 0 || status >= 500) retry = setTimeout(() => void get().flush(), RETRY_MS)
        return
      }
    }
  }

  /** Server menentukan box mana yang keyframe dan di mana letak hasil interpolasinya. */
  function mergeServerBoxes(incoming: BoxData[]) {
    const { boxes } = get()
    if (sameBoxes(plain(boxes), incoming)) return
    const ids = new Map(boxes.map((box) => [box.track, box.id]))
    set({ boxes: withIds(incoming).map((box) => ({ ...box, id: ids.get(box.track) ?? box.id })) })
  }

  const isSmall = ({ w, h }: Rect) => Math.min(w, h) < get().minSide

  function commit(boxes: Box[], selected = get().selected) {
    const { boxes: before, past, status } = get()
    const ids = new Set(boxes.map((box) => box.id))
    set({
      boxes,
      past: [...past, before].slice(-HISTORY_LIMIT),
      future: [],
      selected: selected.filter((id) => ids.has(id)),
      status: settleStatus(status, boxes.length),
    })
    changed()
  }

  function travel(from: 'past' | 'future', to: 'past' | 'future') {
    const state = get()
    const boxes = state[from].at(-1)
    if (!boxes) return
    const ids = new Set(boxes.map((box) => box.id))
    set({
      boxes,
      [from]: state[from].slice(0, -1),
      [to]: [...state[to], state.boxes],
      selected: state.selected.filter((id) => ids.has(id)),
      status: settleStatus(state.status, boxes.length),
    })
    changed()
  }

  return {
    ...blank,
    image: null,
    saves: 0,
    wantedTrack: null,
    status: 'unannotated',
    tool: 'box',
    classId: null,
    minSide: 0,

    load: async (imageId) => {
      const token = ++loadToken
      if (get().image?.id !== imageId) await get().flush()
      try {
        const image = await api<ImageDetail>(resourceOf(imageId))
        // Pengguna masih bisa mengedit gambar lama selama gambar baru diunduh.
        if (get().image?.id !== imageId) await get().flush()
        if (token !== loadToken) return
        clearTimeout(retry)
        savedEdits = edits
        const boxes = withIds(image.boxes)
        // Di video yang sama, pilihan dan kunci mengikuti objeknya dari frame ke frame.
        const before = get()
        const follows = image.video_id !== null && before.image?.video_id === image.video_id
        const carry = (list: string[]) => {
          if (!follows) return []
          const tracks = before.boxes.filter((box) => list.includes(box.id)).map((box) => box.track)
          return boxes.filter((box) => tracks.includes(box.track)).map((box) => box.id)
        }
        set({
          ...blank,
          image,
          boxes,
          status: image.status,
          selected:
            before.wantedTrack === null
              ? carry(before.selected)
              : boxes.filter((box) => box.track === before.wantedTrack).map((box) => box.id),
          wantedTrack: null,
          hidden: carry(before.hidden),
          locked: carry(before.locked),
        })
        const draft = readDraft(image)
        if (!draft) return
        if (draft.status === image.status && sameBoxes(draft.boxes, image.boxes)) clearDraft(image.id)
        else if (draft.version === image.version) get().resolveRecovery(true)
        else set({ recovery: draft })
      } catch (reason) {
        if (token === loadToken) set({ ...blank, image: null, loadError: messageOf(reason) })
      }
    },

    flush: () => {
      clearTimeout(retry)
      if (get().save === 'conflict') return Promise.resolve()
      running ??= saveLoop().finally(() => {
        running = null
      })
      return running
    },

    overwrite: async () => {
      const { image } = get()
      if (!image) return
      try {
        const latest = await api<ImageDetail>(resourceOf(image.id))
        set({ image: { ...image, version: latest.version }, save: 'error' })
        storeDraft()
        await get().flush()
      } catch (reason) {
        set({ saveError: messageOf(reason) })
      }
    },

    discard: async () => {
      const { image } = get()
      if (!image) return
      clearDraft(image.id)
      savedEdits = edits
      await get().load(image.id)
    },

    reload: async () => {
      const { image } = get()
      if (!image) return
      await get().flush()
      if (get().image?.id === image.id && get().save === 'saved') await get().load(image.id)
      set({ saves: get().saves + 1 })
    },

    resolveRecovery: (restore) => {
      const { image } = get()
      if (!image) return
      const draft = get().recovery ?? readDraft(image)
      set({ recovery: null })
      if (restore && draft) {
        set({ status: draft.status })
        commit(withIds(draft.boxes))
        set({ status: settleStatus(draft.status, draft.boxes.length) })
      } else clearDraft(image.id)
    },

    setTool: (tool) => set(tool === 'select' ? { tool } : { tool, selected: [] }),

    setClass: (classId) => {
      const { selected, boxes, locked } = get()
      set({ classId })
      const affected = new Set(selected.filter((id) => !locked.includes(id)))
      if (boxes.some((box) => affected.has(box.id) && box.class_id !== classId))
        commit(boxes.map((box) => (affected.has(box.id) ? { ...box, class_id: classId } : box)))
    },

    setStatus: (status) => {
      const settled = settleStatus(status, get().boxes.length)
      if (settled === get().status) return
      set({ status: settled })
      changed()
    },

    select: (id, add = false) => {
      const { selected } = get()
      if (id === null) return set({ selected: [] })
      if (!add) return set({ selected: [id] })
      set({ selected: selected.includes(id) ? selected.filter((other) => other !== id) : [...selected, id] })
    },

    selectAll: () => {
      const { boxes, hidden, locked } = get()
      const usable = boxes.filter((box) => !hidden.includes(box.id) && !locked.includes(box.id))
      set({ tool: 'select', selected: usable.map((box) => box.id) })
    },

    toggle: (list, id) => {
      const current = get()[list]
      const next = current.includes(id) ? current.filter((other) => other !== id) : [...current, id]
      set({ [list]: next, selected: get().selected.filter((other) => other !== id) })
    },

    add: (classId, rect) => {
      const { image, boxes } = get()
      const clipped = image && clipRect(rect, image)
      if (!clipped) return
      const track = image.video_id ? newTrack() : null
      const added = withIds([{ class_id: classId, ...clipped, track, keyframe: true, uncertain: isSmall(clipped) }])
      commit([...boxes, ...added])
      set({ lastAdded: added[0]!.id })
    },

    adopt: (objects) => {
      const { image, boxes } = get()
      if (!image?.video_id) return
      const present = new Set(boxes.map((box) => box.track))
      const added = withIds(
        objects.flatMap(({ track, class_id, rect }) => {
          const clipped = present.has(track) ? null : clipRect(rect, image)
          return clipped ? [{ class_id, ...clipped, track, keyframe: true, uncertain: isSmall(clipped) }] : []
        }),
      )
      if (added.length) commit([...boxes, ...added], added.map((box) => box.id))
    },

    change: (id, rect) => {
      const { image, boxes } = get()
      const clipped = image && clipRect(rect, image)
      // Jika tidak ada luas tersisa, salinan array baru mengembalikan bentuk semula di kanvas.
      if (!clipped) return set({ boxes: [...boxes] })
      commit(
        boxes.map((box) => {
          if (box.id !== id) return box
          // Hanya saat ukurannya baru melewati batas; tanda yang dibuka pengguna tidak dipasang lagi.
          const uncertain = box.uncertain || (isSmall(clipped) && !isSmall(box))
          return { ...box, ...clipped, keyframe: true, uncertain }
        }),
      )
    },

    remove: (ids) => {
      const { boxes, locked } = get()
      const removable = new Set(ids.filter((id) => !locked.includes(id)))
      if (removable.size) commit(boxes.filter((box) => !removable.has(box.id)))
    },

    toggleUncertain: () => {
      const { boxes, selected, locked, lastAdded } = get()
      const ids = (selected.length ? selected : lastAdded ? [lastAdded] : []).filter((id) => !locked.includes(id))
      const chosen = boxes.filter((box) => ids.includes(box.id))
      if (!chosen.length) return
      const uncertain = !chosen.every((box) => box.uncertain)
      commit(boxes.map((box) => (ids.includes(box.id) ? { ...box, uncertain, keyframe: true } : box)))
    },

    saveAreas: async (areas) => {
      const { image } = get()
      if (!image || image.id < 0) return
      const saved = await api<Area[]>(`/images/${image.id}/ignore-areas`, { method: 'PUT', json: { areas } })
      const current = get().image
      if (current?.id === image.id) set({ image: { ...current, ignore_areas: saved } })
    },

    undo: () => travel('past', 'future'),
    redo: () => travel('future', 'past'),

    copy: () => {
      const { image, boxes, selected } = get()
      const chosen = selected.length ? boxes.filter((box) => selected.includes(box.id)) : boxes
      if (image && chosen.length) clipboard = { imageId: image.id, videoId: image.video_id, boxes: plain(chosen) }
    },

    paste: () => {
      const { image, boxes } = get()
      if (!image || !clipboard) return
      // Di gambar yang sama, geser sedikit supaya salinannya terlihat.
      const shift = clipboard.imageId === image.id ? Math.max(4, image.width * 0.01) : 0
      const present = new Set(boxes.map((box) => box.track))
      const source = clipboard.videoId
      const pasted = withIds(
        clipboard.boxes.flatMap((box) => {
          const clipped = clipRect({ ...box, x: box.x + shift, y: box.y + shift }, image)
          // Ditempel di frame lain dari video yang sama berarti objek yang sama.
          const same = image.video_id !== null && source === image.video_id && !present.has(box.track)
          const track = image.video_id === null ? null : same ? box.track : newTrack()
          return clipped ? [{ class_id: box.class_id, ...clipped, track, keyframe: true, uncertain: box.uncertain }] : []
        }),
      )
      if (!pasted.length) return
      set({ tool: 'select' })
      commit([...boxes, ...pasted], pasted.map((box) => box.id))
    },
  }
})
