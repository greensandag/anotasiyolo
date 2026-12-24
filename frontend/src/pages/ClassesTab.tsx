import { useState, type FormEvent } from 'react'
import { api, messageOf, type LabelClass, type Project } from '../api'
import { Button, ConfirmDialog, Dialog, ErrorNote, inputStyle } from '../ui'

export function ClassesTab({ project, onChange }: { project: Project; onChange: (project: Project) => void }) {
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const [merging, setMerging] = useState<LabelClass | null>(null)
  const [removing, setRemoving] = useState<LabelClass | null>(null)

  async function run(path: string, options: Parameters<typeof api>[1]) {
    setError('')
    try {
      onChange(await api<Project>(path, options))
      return true
    } catch (reason) {
      setError(messageOf(reason))
      return false
    }
  }

  async function add(event: FormEvent) {
    event.preventDefault()
    // Dikosongkan sebelum server menjawab, supaya ketikan berikutnya tidak ikut terhapus.
    setName('')
    if (!(await run(`/projects/${project.id}/classes`, { json: { name } }))) setName((typed) => typed || name)
  }

  function move(index: number, step: number) {
    const ids = project.classes.map((label) => label.id)
    const [moved] = ids.splice(index, 1)
    ids.splice(index + step, 0, moved!)
    void run(`/projects/${project.id}/classes/order`, { method: 'PUT', json: { ids } })
  }

  return (
    <div className="max-w-3xl">
      <form onSubmit={add} className="mb-3 flex gap-2">
        <input
          className={`${inputStyle} min-w-0 flex-1 sm:max-w-sm`}
          placeholder="Nama kelas baru"
          aria-label="Nama kelas baru"
          maxLength={100}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <Button type="submit" variant="primary" disabled={!name.trim()}>
          Tambah kelas
        </Button>
      </form>
      <ErrorNote>{error}</ErrorNote>
      <p className="mb-4 text-sm text-muted">
        Nomor di kiri adalah indeks kelas di file label. Mengubah urutan mengubah nomor itu pada ekspor berikutnya.
      </p>
      <ul className="divide-y divide-line border-y border-line empty:hidden">
        {project.classes.map((label, index) => (
          <li key={label.id} className="flex flex-wrap items-center gap-2 py-2">
            <span className="w-6 text-right text-sm text-muted tabular-nums">{index}</span>
            <input
              // Pemilih warna mengirim banyak perubahan saat digeser; simpan hanya hasil akhirnya.
              key={label.color}
              type="color"
              aria-label={`Warna ${label.name}`}
              defaultValue={label.color}
              className="size-8 cursor-pointer rounded bg-transparent"
              onBlur={(event) => {
                if (event.target.value !== label.color)
                  void run(`/classes/${label.id}`, { method: 'PATCH', json: { color: event.target.value } })
              }}
            />
            <input
              key={label.name}
              aria-label={`Nama kelas ${label.name}`}
              className={`${inputStyle} min-w-0 flex-1 basis-40`}
              defaultValue={label.name}
              maxLength={100}
              onKeyDown={(event) => event.key === 'Enter' && event.currentTarget.blur()}
              onBlur={(event) => {
                const input = event.target
                const next = input.value.trim()
                if (!next) input.value = label.name
                else if (next !== label.name)
                  void run(`/classes/${label.id}`, { method: 'PATCH', json: { name: next } }).then((ok) => {
                    if (!ok) input.value = label.name
                  })
              }}
            />
            <span className="order-last basis-full pl-18">
              <input
                key={label.description}
                aria-label={`Definisi ${label.name}`}
                className={`${inputStyle} w-full`}
                placeholder="Definisi: apa yang termasuk, dan batasnya dengan kelas lain"
                defaultValue={label.description}
                maxLength={500}
                title={label.description}
                onKeyDown={(event) => event.key === 'Enter' && event.currentTarget.blur()}
                onBlur={(event) => {
                  const description = event.target.value.trim()
                  if (description !== label.description)
                    void run(`/classes/${label.id}`, { method: 'PATCH', json: { description } })
                }}
              />
            </span>
            <span className="w-20 text-right text-sm text-muted tabular-nums">{label.objects} objek</span>
            <span className="flex">
              <Button variant="quiet" aria-label={`Naikkan ${label.name}`} disabled={index === 0} onClick={() => move(index, -1)}>
                ↑
              </Button>
              <Button
                variant="quiet"
                aria-label={`Turunkan ${label.name}`}
                disabled={index === project.classes.length - 1}
                onClick={() => move(index, 1)}
              >
                ↓
              </Button>
              <Button variant="quiet" disabled={project.classes.length < 2} onClick={() => setMerging(label)}>
                Gabung
              </Button>
              <Button variant="quiet" onClick={() => setRemoving(label)}>
                Hapus
              </Button>
            </span>
          </li>
        ))}
      </ul>
      {merging && (
        <MergeDialog
          label={merging}
          others={project.classes.filter((other) => other.id !== merging.id)}
          onClose={() => setMerging(null)}
          onMerge={async (into) => {
            setMerging(null)
            await run(`/classes/${merging.id}/merge`, { json: { into } })
          }}
        />
      )}
      {removing && (
        <ConfirmDialog
          title={`Hapus kelas ${removing.name}?`}
          action="Hapus kelas"
          onClose={() => setRemoving(null)}
          onConfirm={() => {
            setRemoving(null)
            void run(`/classes/${removing.id}?with_objects=true`, { method: 'DELETE' })
          }}
        >
          {removing.objects > 0
            ? `${removing.objects} objek dengan kelas ini ikut terhapus permanen. Untuk mempertahankannya, pakai Gabung.`
            : 'Kelas ini belum dipakai objek mana pun.'}
        </ConfirmDialog>
      )}
    </div>
  )
}

function MergeDialog(props: {
  label: LabelClass
  others: LabelClass[]
  onClose: () => void
  onMerge: (into: number) => Promise<void>
}) {
  const [into, setInto] = useState(props.others[0]!.id)
  return (
    <Dialog title={`Gabung kelas ${props.label.name}`} onClose={props.onClose}>
      <label className="text-sm">
        {props.label.objects} objek dipindahkan ke kelas:
        <select
          className={`${inputStyle} mt-2 block w-full`}
          value={into}
          onChange={(event) => setInto(Number(event.target.value))}
        >
          {props.others.map((other) => (
            <option key={other.id} value={other.id}>
              {other.name}
            </option>
          ))}
        </select>
      </label>
      <p className="mt-3 text-sm text-muted">Kelas {props.label.name} dihapus setelahnya. Ini tidak bisa dibatalkan.</p>
      <div className="mt-5 flex justify-end gap-2">
        <Button onClick={props.onClose}>Batal</Button>
        <Button variant="primary" onClick={() => void props.onMerge(into)}>
          Gabungkan
        </Button>
      </div>
    </Dialog>
  )
}
