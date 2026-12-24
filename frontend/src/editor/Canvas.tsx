import Konva from 'konva'
import { memo, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type Ref } from 'react'
import { Ellipse, Image as KonvaImage, Layer, Line, Rect, Stage, Transformer } from 'react-konva'
import { imageUrl, type LabelClass } from '../api'
import { rectFromPoints, type Cell } from './geometry'
import { useEditor, type Box } from './store'

Konva.dragButtons = [0]
Konva.dragDistance = 3

const MIN_SCALE = 0.02
const MAX_SCALE = 60
const MIN_DRAWN_PX = 3

export interface Ghost {
  track: number
  class_id: number
  rect: { x: number; y: number; w: number; h: number }
  /** Posisinya ditemukan di frame ini. Jika tidak, ini masih posisi lamanya. */
  found: boolean
}

export interface CanvasHandle {
  zoom: (factor: number) => void
  fit: () => void
  /** Perbesar ke sekitar kotak ini. */
  show: (rect: Cell) => void
}

interface Props {
  classes: LabelClass[]
  brightness: number
  contrast: number
  panning: boolean
  onZoom: (scale: number) => void
  /** Objek dari frame sebelumnya yang belum diteruskan ke frame ini. */
  ghosts: Ghost[]
  onReady: (imageId: number) => void
  /** Petak mode sisir yang sedang diperiksa. */
  cell: Cell | null
  /** Tempat yang ditunjuk oleh latihan. */
  target?: Cell | null
  onArea: (rect: Cell) => void
  handle: Ref<CanvasHandle>
}

const BoxShape = memo(function BoxShape(props: { box: Box; color: string; selected: boolean; interactive: boolean }) {
  const { box, color, selected, interactive } = props
  return (
    <Rect
      id={box.id}
      x={box.x}
      y={box.y}
      width={box.w}
      height={box.h}
      stroke={color}
      strokeWidth={selected ? 3 : box.keyframe ? 2 : 1}
      strokeScaleEnabled={false}
      dash={box.uncertain ? [3, 3] : undefined}
      fill={box.uncertain ? '#8888888c' : `${color}${selected ? '40' : '1a'}`}
      perfectDrawEnabled={false}
      shadowForStrokeEnabled={false}
      listening={interactive}
      draggable={interactive}
      onMouseDown={(event) => {
        if (event.evt.button !== 0) return
        const { select, selected: current } = useEditor.getState()
        if (event.evt.shiftKey || current.length !== 1 || current[0] !== box.id) select(box.id, event.evt.shiftKey)
      }}
      dragBoundFunc={function (this: Konva.Node, position) {
        const stage = this.getStage()!
        const image = useEditor.getState().image!
        const scale = stage.scaleX()
        const clamp = (value: number, origin: number, room: number) =>
          Math.min(Math.max(value, origin), origin + Math.max(0, room) * scale)
        return {
          x: clamp(position.x, stage.x(), image.width - box.w),
          y: clamp(position.y, stage.y(), image.height - box.h),
        }
      }}
      onDragEnd={(event) => {
        const { x, y } = event.target.position()
        useEditor.getState().change(box.id, { x, y, w: box.w, h: box.h })
      }}
      onTransformEnd={(event) => {
        const node = event.target
        const { x, y } = node.position()
        const rect = { x, y, w: node.width() * node.scaleX(), h: node.height() * node.scaleY() }
        node.scale({ x: 1, y: 1 })
        // React tidak menulis ulang nilai yang sama, jadi bentuk aslinya dikembalikan dulu.
        node.setAttrs({ x: box.x, y: box.y, width: box.w, height: box.h })
        useEditor.getState().change(box.id, rect)
      }}
    />
  )
})

/** Garis putus-putus. Diklik atau digeser berarti objeknya masih ada di frame ini. */
function GhostShape({ ghost, color, interactive }: { ghost: Ghost; color: string; interactive: boolean }) {
  const { x, y, w, h } = ghost.rect
  const adopt = (left: number, top: number) =>
    useEditor.getState().adopt([{ track: ghost.track, class_id: ghost.class_id, rect: { x: left, y: top, w, h } }])
  return (
    <Rect
      x={x}
      y={y}
      width={w}
      height={h}
      stroke={color}
      strokeWidth={2}
      strokeScaleEnabled={false}
      dash={ghost.found ? [8, 4] : [2, 6]}
      fill="#00000001"
      perfectDrawEnabled={false}
      listening={interactive}
      draggable={interactive}
      onClick={() => adopt(x, y)}
      onDragEnd={(event) => {
        const position = event.target.position()
        event.target.position({ x, y })
        adopt(position.x, position.y)
      }}
    />
  )
}

export function Canvas({ classes, brightness, contrast, panning, onZoom, ghosts, onReady, cell, target, onArea, handle }: Props) {
  const { image, boxes, selected, hidden, locked, tool, classId } = useEditor()
  const container = useRef<HTMLDivElement>(null)
  const stageRef = useRef<Konva.Stage>(null)
  const imageLayer = useRef<Konva.Layer>(null)
  const boxLayer = useRef<Konva.Layer>(null)
  const transformer = useRef<Konva.Transformer>(null)
  const preview = useRef<Konva.Rect>(null)
  const vertical = useRef<Konva.Line>(null)
  const horizontal = useRef<Konva.Line>(null)
  const ghostList = useRef(ghosts)
  ghostList.current = ghosts
  const drawing = useRef<{ x: number; y: number } | null>(null)
  const moving = useRef<{ x: number; y: number } | null>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [bitmap, setBitmap] = useState<{ id: number; videoId: number | null; element: HTMLImageElement } | null>(null)
  const [failed, setFailed] = useState(false)

  // Sebelum gambarnya tampil, klik diabaikan: pengguna belum melihat apa yang ditandai.
  const ready = image !== null && bitmap?.id === image.id
  // Frame lama tetap tampil sampai frame berikutnya siap, supaya pemutaran tidak berkedip.
  const visible = image && bitmap && (ready || (image.video_id !== null && bitmap.videoId === image.video_id))
  const canDraw = ready && !panning && (tool === 'ignore' || (tool === 'box' && classId !== null))
  const colors = useMemo(() => new Map(classes.map((label) => [label.id, label.color])), [classes])

  useLayoutEffect(() => {
    const element = container.current!
    const observer = new ResizeObserver(() => setSize({ width: element.clientWidth, height: element.clientHeight }))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!image) return
    const element = new window.Image()
    setFailed(false)
    element.onload = () => {
      setBitmap({ id: image.id, videoId: image.video_id, element })
      onReady(image.id)
    }
    element.onerror = () => setFailed(true)
    element.src = imageUrl(image, 'file')
    return () => {
      element.onload = element.onerror = null
    }
    // Versi berubah setiap menyimpan; gambarnya tidak.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [image?.id, image?.sha256, onReady])

  const setView = useCallback(
    (scale: number, x: number, y: number) => {
      const stage = stageRef.current
      if (!stage) return
      stage.scale({ x: scale, y: scale })
      stage.position({ x, y })
      // Di atas 2x, piksel ditampilkan apa adanya supaya tepi objek jelas.
      imageLayer.current?.imageSmoothingEnabled(scale < 2)
      stage.batchDraw()
      onZoom(scale)
    },
    [onZoom],
  )

  // Zoom dan posisi dipertahankan selama masih di video yang sama.
  const view = image && (image.video_id ? `video ${image.video_id}` : `gambar ${image.id}`)
  const fit = useCallback(() => {
    if (!image || !size.width) return
    const { x, y, w, h } = cell ?? { x: 0, y: 0, w: image.width, h: image.height }
    // Di mode sisir, sedikit bagian petak sebelah tetap terlihat.
    const margin = cell ? 72 : 32
    const scale = Math.min((size.width - margin) / w, (size.height - margin) / h)
    setView(scale, size.width / 2 - (x + w / 2) * scale, size.height / 2 - (y + h / 2) * scale)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, size, setView, cell])

  const zoomAt = useCallback(
    (factor: number, point: { x: number; y: number }) => {
      const stage = stageRef.current
      if (!stage) return
      const before = stage.scaleX()
      const scale = Math.min(MAX_SCALE, Math.max(MIN_SCALE, before * factor))
      const ratio = scale / before
      setView(scale, point.x - (point.x - stage.x()) * ratio, point.y - (point.y - stage.y()) * ratio)
    },
    [setView],
  )

  useLayoutEffect(fit, [fit])
  useImperativeHandle(
    handle,
    () => ({
      fit,
      zoom: (factor) => zoomAt(factor, { x: size.width / 2, y: size.height / 2 }),
      show: ({ x, y, w, h }) => {
        // Sekitarnya ikut terlihat, dan sudut kiri bawah disisakan untuk panel latihan.
        const scale = Math.min(size.width / Math.max(w * 5, 160), size.height / Math.max(h * 5, 120))
        setView(scale, size.width * 0.6 - (x + w / 2) * scale, size.height * 0.4 - (y + h / 2) * scale)
      },
    }),
    [fit, zoomAt, setView, size],
  )

  useEffect(() => {
    const canvas = imageLayer.current?.getNativeCanvasElement()
    if (canvas) canvas.style.filter = `brightness(${brightness}%) contrast(${contrast}%)`
  }, [brightness, contrast])

  // Pegangan ubah ukuran hanya untuk satu box terpilih yang tidak dikunci.
  useEffect(() => {
    const id = selected.length === 1 && tool === 'select' && !locked.includes(selected[0]!) ? selected[0] : null
    const node = id ? boxLayer.current?.findOne(`#${id}`) : null
    transformer.current?.nodes(node ? [node] : [])
  }, [selected, tool, locked, hidden, boxes])

  const pointer = useCallback((event: MouseEvent) => {
    const stage = stageRef.current!
    const bounds = container.current!.getBoundingClientRect()
    const limit = useEditor.getState().image!
    const scale = stage.scaleX()
    return {
      x: Math.min(limit.width, Math.max(0, (event.clientX - bounds.left - stage.x()) / scale)),
      y: Math.min(limit.height, Math.max(0, (event.clientY - bounds.top - stage.y()) / scale)),
    }
  }, [])

  // Di window, supaya gerakan yang keluar dari kanvas tetap terbaca.
  useEffect(() => {
    function move(event: MouseEvent) {
      const stage = stageRef.current
      const current = useEditor.getState().image
      if (!stage || !current) return
      if (moving.current) {
        stage.position({ x: event.clientX - moving.current.x, y: event.clientY - moving.current.y })
        stage.batchDraw()
        return
      }
      if (!canDraw) return
      const point = pointer(event)
      vertical.current?.points([point.x, 0, point.x, current.height])
      horizontal.current?.points([0, point.y, current.width, point.y])
      if (drawing.current) {
        const { x, y, w, h } = rectFromPoints(drawing.current, point)
        preview.current?.setAttrs({ x, y, width: w, height: h, visible: true })
      }
    }
    function up(event: MouseEvent) {
      moving.current = null
      const start = drawing.current
      if (!start) return
      drawing.current = null
      preview.current?.visible(false)
      const scale = stageRef.current!.scaleX()
      const rect = rectFromPoints(start, pointer(event))
      if (rect.w * scale < MIN_DRAWN_PX || rect.h * scale < MIN_DRAWN_PX) {
        // Klik biasa di atas usulan berarti menerimanya, tanpa harus berganti alat.
        const under = ghostList.current.findLast(
          ({ rect: r }) => start.x >= r.x && start.x <= r.x + r.w && start.y >= r.y && start.y <= r.y + r.h,
        )
        if (under && useEditor.getState().tool === 'box') useEditor.getState().adopt([under])
        return
      }
      const { tool: active, classId: label, add } = useEditor.getState()
      if (active === 'ignore') onArea(rect)
      else if (label !== null) add(label, rect)
    }
    function cancel(event: KeyboardEvent) {
      if (event.key !== 'Escape') return
      drawing.current = null
      preview.current?.visible(false)
    }
    window.addEventListener('mousemove', move)
    window.addEventListener('mouseup', up)
    window.addEventListener('keydown', cancel)
    return () => {
      window.removeEventListener('mousemove', move)
      window.removeEventListener('mouseup', up)
      window.removeEventListener('keydown', cancel)
    }
  }, [canDraw, pointer, onArea])

  // Pindah gambar di tengah menggambar membatalkan box yang belum jadi.
  useEffect(() => {
    drawing.current = null
    preview.current?.visible(false)
  }, [image?.id])

  // Box kecil digambar paling atas supaya tetap bisa diklik di dalam box besar.
  const ordered = useMemo(
    () => boxes.filter((box) => !hidden.includes(box.id)).sort((a, b) => b.w * b.h - a.w * a.h),
    [boxes, hidden],
  )
  const selectedSet = new Set(selected)
  const lockedSet = new Set(locked)

  return (
    <div
      ref={container}
      data-testid="canvas"
      data-ready={ready}
      className={`relative min-h-0 min-w-0 flex-1 overflow-hidden ${panning ? 'cursor-grab' : canDraw ? 'cursor-crosshair' : ready ? '' : 'cursor-progress'}`}
    >
      {failed && <p className="absolute inset-0 grid place-items-center text-bad">File gambar tidak bisa dibuka.</p>}
      <Stage
        ref={stageRef}
        width={size.width}
        height={size.height}
        onWheel={(event) => {
          event.evt.preventDefault()
          const point = stageRef.current!.getPointerPosition()
          if (point) zoomAt(Math.exp(-Math.max(-100, Math.min(100, event.evt.deltaY)) * 0.002), point)
        }}
        onMouseDown={(event) => {
          const { button, clientX, clientY } = event.evt
          const stage = stageRef.current!
          const onEmpty = event.target === stage
          if (button === 1 || (button === 0 && (panning || (!canDraw && onEmpty)))) {
            event.evt.preventDefault()
            moving.current = { x: clientX - stage.x(), y: clientY - stage.y() }
            if (button === 0 && !panning && tool === 'select') useEditor.getState().select(null)
          } else if (button === 0 && canDraw) drawing.current = pointer(event.evt)
        }}
      >
        <Layer ref={imageLayer} listening={false}>
          {visible && (
            <KonvaImage image={bitmap.element} width={image.width} height={image.height} perfectDrawEnabled={false} />
          )}
        </Layer>
        <Layer ref={boxLayer}>
          {ghosts.map((ghost) => (
            <GhostShape
              key={ghost.track}
              ghost={ghost}
              color={colors.get(ghost.class_id) ?? '#888888'}
              interactive={ready && tool === 'select' && !panning}
            />
          ))}
          {ordered.map((box) => (
            <BoxShape
              key={box.id}
              box={box}
              color={colors.get(box.class_id) ?? '#888888'}
              selected={selectedSet.has(box.id)}
              interactive={tool === 'select' && !panning && !lockedSet.has(box.id)}
            />
          ))}
          <Transformer
            ref={transformer}
            rotateEnabled={false}
            flipEnabled={false}
            keepRatio={false}
            ignoreStroke
            anchorSize={9}
            borderEnabled={false}
            anchorStroke="#1b2225"
          />
        </Layer>
        <Layer listening={false}>
          {visible &&
            image.ignore_areas.map(([x, y, w, h], index) => (
              <Rect key={index} x={x} y={y} width={w} height={h} fill="#727272d0" stroke="#ffffff" strokeWidth={1} strokeScaleEnabled={false} />
            ))}
          {visible && cell && (
            <>
              <Rect width={image.width} height={cell.y} fill="#00000099" />
              <Rect y={cell.y + cell.h} width={image.width} height={image.height - cell.y - cell.h} fill="#00000099" />
              <Rect y={cell.y} width={cell.x} height={cell.h} fill="#00000099" />
              <Rect x={cell.x + cell.w} y={cell.y} width={image.width - cell.x - cell.w} height={cell.h} fill="#00000099" />
            </>
          )}
          {visible && target && (
            <Ellipse
              x={target.x + target.w / 2}
              y={target.y + target.h / 2}
              radiusX={target.w}
              radiusY={target.h}
              stroke="#ffd23f"
              strokeWidth={3}
              strokeScaleEnabled={false}
            />
          )}
          <Line ref={vertical} points={[]} stroke="#ffffffb0" strokeWidth={1} strokeScaleEnabled={false} visible={canDraw} />
          <Line ref={horizontal} points={[]} stroke="#ffffffb0" strokeWidth={1} strokeScaleEnabled={false} visible={canDraw} />
          <Rect
            ref={preview}
            visible={false}
            stroke={tool === 'ignore' ? '#ffffff' : (classId !== null && colors.get(classId)) || '#888888'}
            strokeWidth={2}
            strokeScaleEnabled={false}
          />
        </Layer>
      </Stage>
    </div>
  )
}
