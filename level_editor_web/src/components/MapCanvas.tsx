import { useEffect, useMemo, useRef, useState } from 'react'
import { boundsOf, buildLayers, type Marker } from '../lib/geometry'

interface Props {
  line: any
  title: string
}

/** 俯视图：x 横、z 纵。滚轮缩放，拖拽平移，悬浮看详情。 */
export function MapCanvas({ line, title }: Props) {
  const layers = useMemo(() => buildLayers(line), [line])
  const bounds = useMemo(() => boundsOf(layers), [layers])
  const [off, setOff] = useState<[number, number]>([0, 0])
  const [zoom, setZoom] = useState(1)
  const [hidden, setHidden] = useState<Set<string>>(new Set())
  const [hover, setHover] = useState<{ x: number; y: number; m: Marker; color: string } | null>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const drag = useRef<{ x: number; y: number; ox: number; oy: number } | null>(null)

  // 换线路时复位视角
  useEffect(() => {
    setOff([0, 0])
    setZoom(1)
    setHover(null)
  }, [title])

  const visible = layers.filter((l) => !hidden.has(l.key))

  useEffect(() => {
    const cv = canvasRef.current
    if (!cv) return
    const dpr = window.devicePixelRatio || 1
    const w = cv.clientWidth
    const h = cv.clientHeight
    cv.width = w * dpr
    cv.height = h * dpr
    const ctx = cv.getContext('2d')!
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, w, h)
    ctx.fillStyle = '#0f172a'
    ctx.fillRect(0, 0, w, h)

    if (!bounds) {
      ctx.fillStyle = '#64748b'
      ctx.font = '13px system-ui'
      ctx.fillText('这条线路没有可画的坐标数据', 16, 28)
      return
    }

    const pad = 28
    const sx = (w - pad * 2) / (bounds.maxX - bounds.minX)
    const sz = (h - pad * 2) / (bounds.maxZ - bounds.minZ)
    const base = Math.min(sx, sz)
    const s = base * zoom
    const cx = (bounds.minX + bounds.maxX) / 2
    const cz = (bounds.minZ + bounds.maxZ) / 2
    const toX = (x: number) => w / 2 + (x - cx) * s + off[0]
    // z 轴翻转，让画面朝向和游戏里的俯视一致
    const toY = (z: number) => h / 2 - (z - cz) * s + off[1]

    // 网格：每 10 个游戏单位
    ctx.strokeStyle = '#1e293b'
    ctx.lineWidth = 1
    const step = 10
    for (let x = Math.floor(bounds.minX / step) * step; x <= bounds.maxX; x += step) {
      ctx.beginPath()
      ctx.moveTo(toX(x), 0)
      ctx.lineTo(toX(x), h)
      ctx.stroke()
    }
    for (let z = Math.floor(bounds.minZ / step) * step; z <= bounds.maxZ; z += step) {
      ctx.beginPath()
      ctx.moveTo(0, toY(z))
      ctx.lineTo(w, toY(z))
      ctx.stroke()
    }

    for (const l of visible) {
      ctx.strokeStyle = l.color
      ctx.fillStyle = l.color + '33'
      ctx.lineWidth = 1.5
      for (const p of l.polys) {
        ctx.beginPath()
        p.pts.forEach((pt, i) => (i ? ctx.lineTo(toX(pt[0]), toY(pt[2])) : ctx.moveTo(toX(pt[0]), toY(pt[2]))))
        if (p.closed) {
          ctx.closePath()
          ctx.fill()
        }
        ctx.stroke()
      }
      ctx.fillStyle = l.color
      for (const m of l.markers) {
        const px = toX(m.pos[0])
        const py = toY(m.pos[2])
        ctx.beginPath()
        ctx.arc(px, py, 3, 0, Math.PI * 2)
        ctx.fill()
      }
    }
  }, [layers, bounds, off, zoom, hidden, visible])

  function pick(ev: React.MouseEvent) {
    const cv = canvasRef.current
    if (!cv || !bounds) return
    const r = cv.getBoundingClientRect()
    const mx = ev.clientX - r.left
    const my = ev.clientY - r.top
    const pad = 28
    const base = Math.min((r.width - pad * 2) / (bounds.maxX - bounds.minX), (r.height - pad * 2) / (bounds.maxZ - bounds.minZ))
    const s = base * zoom
    const cx = (bounds.minX + bounds.maxX) / 2
    const cz = (bounds.minZ + bounds.maxZ) / 2
    let best: { d: number; m: Marker; color: string } | null = null
    for (const l of visible) {
      for (const m of l.markers) {
        const px = r.width / 2 + (m.pos[0] - cx) * s + off[0]
        const py = r.height / 2 - (m.pos[2] - cz) * s + off[1]
        const d = Math.hypot(px - mx, py - my)
        if (d < 8 && (!best || d < best.d)) best = { d, m, color: l.color }
      }
    }
    setHover(best ? { x: mx, y: my, m: best.m, color: best.color } : null)
  }

  return (
    <div className="canvas-wrap">
      <div className="legend">
        {layers.map((l) => (
          <button
            key={l.key}
            className={'chip' + (hidden.has(l.key) ? ' off' : '')}
            style={{ borderColor: l.color }}
            onClick={() => {
              const n = new Set(hidden)
              n.has(l.key) ? n.delete(l.key) : n.add(l.key)
              setHidden(n)
            }}
          >
            <span className="dot" style={{ background: l.color }} />
            {l.name}
            <em>{l.markers.length || l.polys.length}</em>
          </button>
        ))}
        <span className="spacer" />
        <button className="chip" onClick={() => { setOff([0, 0]); setZoom(1) }}>复位视角</button>
      </div>
      <div className="canvas-box">
        <canvas
          ref={canvasRef}
          onWheel={(e) => {
            setZoom((z) => Math.min(40, Math.max(0.2, z * (e.deltaY < 0 ? 1.15 : 1 / 1.15))))
          }}
          onMouseDown={(e) => (drag.current = { x: e.clientX, y: e.clientY, ox: off[0], oy: off[1] })}
          onMouseUp={() => (drag.current = null)}
          onMouseLeave={() => { drag.current = null; setHover(null) }}
          onMouseMove={(e) => {
            if (drag.current) {
              setOff([drag.current.ox + (e.clientX - drag.current.x), drag.current.oy + (e.clientY - drag.current.y)])
            } else {
              pick(e)
            }
          }}
        />
        {hover && (
          <div className="tip" style={{ left: hover.x + 12, top: hover.y + 12, borderColor: hover.color }}>
            <b>{hover.m.label}</b>
            <div className="mono">
              x {hover.m.pos[0].toFixed(2)} · y {hover.m.pos[1].toFixed(2)} · z {hover.m.pos[2].toFixed(2)}
            </div>
            {hover.m.detail && <div className="mono dim">{hover.m.detail}</div>}
          </div>
        )}
      </div>
    </div>
  )
}
