import { useState } from 'react'
import { api, messageOf, WEATHERS, WINDS, type Video, type VideoNotes } from '../api'
import { Button, Dialog, ErrorNote, inputStyle } from '../ui'

const FIELDS = [
  ['distance_cm', 'Jarak ke tajuk (cm)', 'Dari kamera ke daun teratas, bukan ke tanah.', '150', 1],
  ['speed', 'Kecepatan (m/s)', '0 bila melayang.', '0.5', 'any'],
  ['shutter', 'Shutter (1/...)', 'Isi 1000 untuk 1/1000 detik. Kosongkan bila otomatis.', '1000', 1],
  ['iso', 'ISO', 'Kosongkan bila otomatis.', '100', 1],
] as const

const number = (value: number) => String(value).replace('.', ',')

/** Satu baris, misalnya "150 cm, 1/1000, ISO 100, angin lemah". */
export function summarize(notes: VideoNotes | null) {
  if (!notes) return ''
  return [
    notes.distance_cm !== null && `${notes.distance_cm} cm`,
    notes.speed !== null && `${number(notes.speed)} m/s`,
    notes.shutter !== null && `1/${notes.shutter}`,
    notes.iso !== null && `ISO ${notes.iso}`,
    notes.wind && `angin ${notes.wind}`,
    notes.weather,
    notes.text && `“${notes.text}”`,
  ]
    .filter(Boolean)
    .join(', ')
}

type Draft = Record<keyof VideoNotes, string>
const toDraft = (notes: Partial<VideoNotes> | null): Draft => {
  const text = (key: keyof VideoNotes) => String(notes?.[key] ?? '')
  return {
    distance_cm: text('distance_cm'),
    speed: text('speed'),
    shutter: text('shutter'),
    iso: text('iso'),
    wind: text('wind'),
    weather: text('weather'),
    text: text('text'),
  }
}

export function NotesDialog(props: { video: Video; previous: Video | null; onClose: () => void; onSaved: () => void }) {
  const { video, previous } = props
  const [draft, setDraft] = useState(() => toDraft(video.notes ?? { distance_cm: video.named_distance }))
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const set = (key: keyof Draft) => (event: { target: { value: string } }) =>
    setDraft({ ...draft, [key]: event.target.value })

  async function save() {
    setSaving(true)
    setError('')
    const value = (key: 'distance_cm' | 'speed' | 'shutter' | 'iso') => (draft[key] === '' ? null : Number(draft[key]))
    try {
      await api(`/videos/${video.id}`, {
        method: 'PATCH',
        json: {
          notes: {
            distance_cm: value('distance_cm'),
            speed: value('speed'),
            shutter: value('shutter'),
            iso: value('iso'),
            wind: draft.wind || null,
            weather: draft.weather || null,
            text: draft.text,
          },
        },
      })
      props.onSaved()
    } catch (reason) {
      setError(messageOf(reason))
      setSaving(false)
    }
  }

  return (
    <Dialog title="Catatan lapangan" onClose={props.onClose}>
      <form
        className="space-y-4 text-sm"
        onSubmit={(event) => {
          event.preventDefault()
          void save()
        }}
      >
        <p className="text-muted">
          {video.file_name}. Isi yang Anda tahu saja; yang kosong tetap kosong di hasil ekspor.
        </p>
        {previous && (
          <Button
            onClick={() =>
              // Jarak di nama file video ini lebih bisa dipercaya daripada milik video sebelumnya.
              setDraft({
                ...toDraft(previous.notes),
                ...(video.named_distance ? { distance_cm: String(video.named_distance) } : {}),
                text: draft.text,
              })
            }
          >
            Salin dari {previous.file_name.length > 34 ? `${previous.file_name.slice(0, 32)}…` : previous.file_name}
          </Button>
        )}
        <div className="grid gap-3 sm:grid-cols-2">
          {FIELDS.map(([key, label, hint, example, step]) => (
            <label key={key}>
              {label}
              <input
                type="number"
                min={key === 'speed' ? 0 : 1}
                step={step}
                placeholder={example}
                className={`${inputStyle} mt-1 block w-full`}
                value={draft[key]}
                onChange={set(key)}
              />
              <span className="mt-1 block text-xs text-muted">{hint}</span>
            </label>
          ))}
          <label>
            Angin
            <select className={`${inputStyle} mt-1 block w-full`} value={draft.wind} onChange={set('wind')}>
              <option value="">Tidak dicatat</option>
              {Object.entries(WINDS).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Cuaca
            <select className={`${inputStyle} mt-1 block w-full`} value={draft.weather} onChange={set('weather')}>
              <option value="">Tidak dicatat</option>
              {Object.entries(WEATHERS).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <label className="block">
          Catatan lain
          <textarea
            rows={2}
            maxLength={1000}
            placeholder="Misalnya: varietas, umur tanaman, daun basah"
            className={`${inputStyle} mt-1 block w-full`}
            value={draft.text}
            onChange={set('text')}
          />
        </label>
        <ErrorNote>{error}</ErrorNote>
        <div className="flex justify-end gap-2">
          <Button onClick={props.onClose}>Batal</Button>
          <Button type="submit" variant="primary" disabled={saving}>
            Simpan catatan
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
