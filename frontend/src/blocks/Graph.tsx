import { useMemo } from 'react'
import type { Block, Run } from '../types'
import { GRID, INK, MUTED, SERIES, SURFACE } from './palette'
import { useWidth } from './Plot'

type N = { id: string; kind: string; x: number; y: number }

/** Small deterministic force layout: the same data always gives the same picture. */
function layout(block: Block, w: number, h: number): Map<string, N> {
  const nodes: N[] = block.nodes.map((n: any, i: number) => {
    const a = i * 2.399963
    const r = Math.sqrt(i / block.nodes.length)
    return { ...n, x: w / 2 + Math.cos(a) * r * w * 0.4, y: h / 2 + Math.sin(a) * r * h * 0.4 }
  })
  const by = new Map(nodes.map((n) => [n.id, n]))
  const ideal = Math.sqrt((w * h) / nodes.length) * 0.5
  for (let t = 160; t > 0; t--) {
    const move = new Map(nodes.map((n) => [n.id, [(w / 2 - n.x) * 0.02, (h / 2 - n.y) * 0.03]]))
    for (const a of nodes) for (const b of nodes) if (a !== b) {
      const [dx, dy] = [a.x - b.x || 0.1, (a.y - b.y) * 1.6 || 0.1]
      const f = (ideal * ideal) / (dx * dx + dy * dy + 40)
      const m = move.get(a.id)!
      m[0] += dx * f * 0.3
      m[1] += dy * f * 0.3
    }
    for (const e of block.edges) {
      const [a, b] = [by.get(e.src), by.get(e.dst)]
      if (!a || !b) continue
      const [dx, dy] = [b.x - a.x, b.y - a.y]
      const k = ((Math.hypot(dx, dy) - ideal) / (Math.hypot(dx, dy) || 1)) * 0.08
      move.get(a.id)![0] += dx * k; move.get(a.id)![1] += dy * k
      move.get(b.id)![0] -= dx * k; move.get(b.id)![1] -= dy * k
    }
    for (const n of nodes) {
      const [mx, my] = move.get(n.id)!
      const cap = Math.min(1, (t * 0.4) / (Math.hypot(mx, my) || 1))
      n.x = Math.max(50, Math.min(w - 50, n.x + mx * cap))
      n.y = Math.max(14, Math.min(h - 20, n.y + my * cap))
    }
  }
  return by
}

export function Graph({ block, run }: { block: Block; run: Run }) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const H = Math.min(520, 220 + block.nodes.length * 6)
  const at = useMemo(() => (width ? layout(block, width, H) : null), [block, width, H])
  const kinds = [...new Set(block.nodes.map((n: any) => n.kind))].sort() as string[]
  return (
    <section className="block"><header><h3>{block.title}</h3></header>
      <div className="legend">{kinds.map((k, i) => <span key={k}><i style={{ background: SERIES[i] ?? MUTED }} />{k}</span>)}</div>
      <div ref={ref} className="plotarea">
        {at && (
          <svg width={width} height={H} role="group" aria-label="Relationship graph; the table below lists the same links">
            {block.edges.map((e: any, i: number) => {
              const [a, b] = [at.get(e.src), at.get(e.dst)]
              return a && b && <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={e.verified ? MUTED : GRID} strokeOpacity={0.6} strokeDasharray={e.verified ? undefined : '4 3'}><title>{`${e.src} ${e.rel} ${e.dst}`}</title></line>
            })}
            {[...at.values()].map((n) => (
              <g key={n.id} className="node" onClick={(e) => run(`GRAPH '${n.id.replaceAll("'", ' ')}'`, e.ctrlKey)}>
                <circle cx={n.x} cy={n.y} r={n.id === block.centre ? 8 : 5} fill={SERIES[kinds.indexOf(n.kind)] ?? MUTED} stroke={SURFACE} strokeWidth={2} />
                <text x={n.x} y={n.y + (n.id === block.centre ? 19 : 15)} textAnchor="middle" fill={INK}>{n.id.length > 24 ? n.id.slice(0, 23) + '…' : n.id}</text>
                <title>{`${n.id} (${n.kind})`}</title>
              </g>
            ))}
          </svg>
        )}
      </div>
    </section>
  )
}
