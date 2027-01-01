import { useEffect, useRef, useState } from 'react'
import { format } from '../format'
import type { Block } from '../types'
import { heat, MUTED, SURFACE } from './palette'
import { useWidth } from './Plot'

/** Rotatable wireframe drawn far-to-near on a canvas. The heatmap beside it carries the exact values. */
export function Surface({ block }: { block: Block }) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const canvas = useRef<HTMLCanvasElement>(null)
  const [view, setView] = useState({ yaw: 0.7, pitch: 0.5 })
  const drag = useRef<{ x: number; y: number } | null>(null)
  const H = 320
  useEffect(() => {
    const el = canvas.current
    if (!el || !width) return
    const dpr = devicePixelRatio || 1
    el.width = width * dpr
    el.height = H * dpr
    const g = el.getContext('2d')
    if (!g) return
    g.scale(dpr, dpr)
    g.clearRect(0, 0, width, H)
    const z = block.z as (number | null)[][]
    const flat = z.flat().filter((v): v is number => v !== null)
    if (!flat.length) return
    const [lo, hi] = [Math.min(...flat), Math.max(...flat)]
    const [ny, nx] = [z.length, z[0].length]
    const size = Math.min(width * 0.42, 185)
    const [cy, sy, cp, sp] = [Math.cos(view.yaw), Math.sin(view.yaw), Math.cos(view.pitch), Math.sin(view.pitch)]
    const project = (i: number, j: number, v: number) => {
      const [a, b, c] = [(i / (nx - 1) - 0.5) * 2, (j / Math.max(1, ny - 1) - 0.5) * 2, ((v - lo) / (hi - lo || 1) - 0.5) * 1.1]
      const [x, d] = [a * cy - b * sy, a * sy + b * cy]
      return { x: width / 2 + (x * size) / 1.2, y: H / 2 + ((d * sp - c * cp) * size) / 1.5, d: d * cp + c * sp }
    }
    const quads = []
    for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
      const v = [z[j][i], z[j][i + 1], z[j + 1][i + 1], z[j + 1][i]]
      if (v.some((q) => q === null)) continue
      const c = v as number[]
      const p = [project(i, j, c[0]), project(i + 1, j, c[1]), project(i + 1, j + 1, c[2]), project(i, j + 1, c[3])]
      quads.push({ p, d: p.reduce((s, q) => s + q.d, 0), v: (c[0] + c[1] + c[2] + c[3]) / 4 })
    }
    quads.sort((a, b) => a.d - b.d)
    for (const q of quads) {
      g.beginPath()
      q.p.forEach((p, k) => (k ? g.lineTo(p.x, p.y) : g.moveTo(p.x, p.y)))
      g.closePath()
      g.fillStyle = heat(q.v, lo, hi, false)
      g.fill()
      g.strokeStyle = SURFACE
      g.stroke()
    }
    g.fillStyle = MUTED
    g.font = "12px 'IBM Plex Sans Condensed', sans-serif"
    const label = (i: number, j: number, t: string) => { const p = project(i, j, lo); g.fillText(t, Math.max(4, Math.min(width - 70, p.x)), Math.min(H - 4, p.y + 14)) }
    label(0, 0, block.x[0])
    label(nx - 1, 0, block.x[nx - 1])
    label(0, ny - 1, block.y[ny - 1])
    g.fillText(`${format(lo, 'num1')} to ${format(hi, 'num1')}`, 8, 14)
  }, [block, width, view])
  return (
    <section className="block"><header><h3>{block.title}</h3></header>
      <div ref={ref}>
        <canvas
          ref={canvas} tabIndex={0} role="img" aria-label="Rotatable surface. Exact values are in the table below. Arrow keys rotate." style={{ width: '100%', height: H, cursor: 'grab', touchAction: 'none' }}
          onPointerDown={(e) => { drag.current = { x: e.clientX, y: e.clientY }; e.currentTarget.setPointerCapture(e.pointerId) }}
          onPointerMove={(e) => {
            if (!drag.current) return
            const [dx, dy] = [e.clientX - drag.current.x, e.clientY - drag.current.y]
            drag.current = { x: e.clientX, y: e.clientY }
            setView((v) => ({ yaw: v.yaw + dx * 0.01, pitch: Math.max(0.1, Math.min(1.4, v.pitch + dy * 0.01)) }))
          }}
          onPointerUp={() => (drag.current = null)}
          onKeyDown={(e) => {
            const d = { ArrowLeft: [-0.1, 0], ArrowRight: [0.1, 0], ArrowUp: [0, 0.1], ArrowDown: [0, -0.1] }[e.key]
            if (d) { e.preventDefault(); setView((v) => ({ yaw: v.yaw + d[0], pitch: Math.max(0.1, Math.min(1.4, v.pitch + d[1])) })) }
          }}
        />
      </div>
    </section>
  )
}
