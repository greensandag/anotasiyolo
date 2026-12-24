import { useRef } from 'react'
import { formatDuration, STATUS_LABEL, type LabelClass, type Status, type Timeline } from '../api'
import { Button } from '../ui'

const statusColor: Record<Status, string> = {
  unannotated: 'var(--line)',
  in_progress: '#4a86c5',
  needs_review: '#d99a1c',
  done: 'var(--good)',
  no_objects: 'color-mix(in srgb, var(--good) 45%, transparent)',
}

interface Props {
  timeline: Timeline
  classes: LabelClass[]
  index: number
  playing: boolean
  /** Track objek yang sedang dipilih. */
  active: number | null
  onSeek: (index: number) => void
  onPlay: () => void
  onPick: (track: number, index: number) => void
}

/** Kumpulkan frame berurutan yang statusnya sama, supaya ribuan frame tetap ringan digambar. */
function statusRuns(frames: Timeline['frames']) {
  const runs: { status: Status; from: number; to: number }[] = []
  frames.forEach(({ status }, index) => {
    const last = runs.at(-1)
    if (last?.status === status) last.to = index
    else runs.push({ status, from: index, to: index })
  })
  return runs
}

export function TimelinePanel({ timeline, classes, index, playing, active, onSeek, onPlay, onPick }: Props) {
  const { frames, tracks } = timeline
  const strip = useRef<HTMLDivElement>(null)
  const byId = new Map(classes.map((label) => [label.id, label]))
  const percent = (value: number) => `${(value / frames.length) * 100}%`
  const span = (from: number, to: number) => ({ left: percent(from), width: percent(to - from + 1) })

  function seek(clientX: number) {
    const bounds = strip.current!.getBoundingClientRect()
    const position = Math.floor(((clientX - bounds.left) / bounds.width) * frames.length)
    onSeek(Math.min(frames.length - 1, Math.max(0, position)))
  }

  return (
    <section className="flex max-h-56 shrink-0 flex-col border-t border-line bg-panel text-sm" aria-label="Garis waktu">
      <div className="flex items-center gap-3 px-3 py-2">
        <Button className="w-20" title="P" onClick={onPlay}>
          {playing ? 'Jeda' : 'Putar'}
        </Button>
        <span className="text-muted tabular-nums" data-testid="frame-position">
          Frame {index + 1}/{frames.length}, {formatDuration(frames[index]?.timestamp_ms ?? 0)}
        </span>
        <span className="ml-auto flex flex-wrap gap-x-3 text-xs text-muted">
          {(Object.keys(statusColor) as Status[]).map((status) => (
            <span key={status} className="flex items-center gap-1">
              <span className="size-2.5 rounded-sm" style={{ background: statusColor[status] }} />
              {STATUS_LABEL[status]}
            </span>
          ))}
        </span>
      </div>
      <div className="flex min-h-0 overflow-y-auto pb-2">
        <div className="w-36 shrink-0 pl-3">
          <div className="sticky top-0 z-10 h-5 bg-panel text-xs text-muted">Status</div>
          {tracks.map((item, number) => (
            <button
              key={item.track}
              type="button"
              aria-pressed={active === item.track}
              className="block h-5 w-full truncate rounded-l px-1 text-left text-xs hover:bg-canvas focus-visible:outline-2 focus-visible:outline-accent aria-pressed:bg-canvas aria-pressed:font-semibold"
              onClick={() => onPick(item.track, nearest(item.ranges, index))}
            >
              {number + 1}. {byId.get(item.class_id)?.name}
            </button>
          ))}
        </div>
        <div
          ref={strip}
          data-testid="timeline-strip"
          className="relative mr-3 min-w-0 flex-1 cursor-pointer touch-none"
          onPointerDown={(event) => {
            event.currentTarget.setPointerCapture(event.pointerId)
            seek(event.clientX)
          }}
          onPointerMove={(event) => event.buttons === 1 && seek(event.clientX)}
        >
          <div className="sticky top-0 z-10 h-5 bg-panel">
            {statusRuns(frames).map((run) => (
              <span
                key={run.from}
                className="absolute top-1 h-3"
                style={{ ...span(run.from, run.to), background: statusColor[run.status] }}
              />
            ))}
          </div>
          {tracks.map((item) => {
            const color = byId.get(item.class_id)?.color ?? '#888888'
            return (
              <div key={item.track} className={`relative h-5 ${active === item.track ? 'bg-canvas' : ''}`}>
                {item.ranges.map(([from, to]) => (
                  <span
                    key={from}
                    className="absolute top-1.5 h-2 rounded-sm opacity-45"
                    style={{ ...span(from, to), background: color }}
                  />
                ))}
                {item.keyframes.map((frame) => (
                  <span
                    key={frame}
                    className="absolute top-1 h-3 w-1 -translate-x-1/2 rounded-sm"
                    style={{ left: percent(frame + 0.5), background: color }}
                  />
                ))}
              </div>
            )
          })}
          <span
            className="pointer-events-none absolute inset-y-0 z-20 w-0.5 -translate-x-1/2 bg-accent"
            style={{ left: percent(index + 0.5) }}
          />
        </div>
      </div>
    </section>
  )
}

/** Frame terdekat tempat objek terlihat. */
function nearest(ranges: [number, number][], index: number) {
  let best = ranges[0]![0]
  for (const [from, to] of ranges) {
    const candidate = Math.min(to, Math.max(from, index))
    if (Math.abs(candidate - index) < Math.abs(best - index)) best = candidate
  }
  return best
}
