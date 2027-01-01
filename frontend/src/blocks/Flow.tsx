import { useMemo } from 'react'
import { format } from '../format'
import type { Block } from '../types'
import { INK, MUTED } from './palette'
import { useWidth } from './Plot'

type Node = { id: string; label: string; value: number; col: number; tone: 'in' | 'cost' | 'keep' }
type Link = { from: string; to: string; value: number }
const TONES = { in: '#338ced', cost: '#d8433c', keep: '#1da652' }

/** Money flow: the width of every band is proportional to its amount. */
export function Flow({ block }: { block: Block }) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const H = 300, BAR = 9, GAP = 24
  const drawn = useMemo(() => {
    const nodes = block.nodes as Node[], links = block.links as Link[], cols = Math.max(...nodes.map((n) => n.col)) + 1
    const stacks = Array.from({ length: cols }, (_, c) => nodes.filter((n) => n.col === c))
    const k = Math.min(...stacks.map((s) => (H - 26 - GAP * (s.length - 1)) / s.reduce((a, n) => a + n.value, 0)))
    const step = (width - 104 - BAR) / Math.max(1, cols - 1)
    const at = new Map<string, { x: number; y: number; h: number; out: number; in: number }>()
    for (const [c, s] of stacks.entries()) { let y = 14; for (const n of s) { at.set(n.id, { x: 2 + c * step, y, h: Math.max(1, n.value * k), out: 0, in: 0 }); y += n.value * k + GAP } }
    const bands = links.map((l) => {
      const a = at.get(l.from)!, b = at.get(l.to)!, h = l.value * k, y1 = a.y + a.out, y2 = b.y + b.in, x1 = a.x + BAR, mid = (x1 + b.x) / 2
      a.out += h; b.in += h
      return { l, d: `M${x1},${y1}C${mid},${y1} ${mid},${y2} ${b.x},${y2}V${y2 + h}C${mid},${y2 + h} ${mid},${y1 + h} ${x1},${y1 + h}Z` }
    })
    return { at, bands, by: new Map(nodes.map((n) => [n.id, n])), nodes }
  }, [block, width])
  const total = Math.max(...drawn.nodes.map((n) => n.value))
  return (
    <section className="block flow"><header><h3>{block.title}</h3></header>
      <div ref={ref} className="plotarea">
        {width > 200 && (
          <svg width={width} height={H} role="img" aria-label={`${block.title}: ${drawn.nodes.map((n) => `${n.label} ${format(n.value, 'big')}`).join(', ')}`}>
            {drawn.bands.map(({ l, d }, i) => <path key={i} d={d} fill={TONES[drawn.by.get(l.to)!.tone]} opacity={0.36}><title>{`${drawn.by.get(l.from)!.label} to ${drawn.by.get(l.to)!.label}: ${format(l.value, 'big')}`}</title></path>)}
            {drawn.nodes.map((n) => {
              const p = drawn.at.get(n.id)!, y = p.y + Math.max(9, Math.min(p.h / 2, 40))
              return <g key={n.id}><rect x={p.x} y={p.y} width={BAR} height={p.h} fill={TONES[n.tone]} />
                <g className="halo"><text x={p.x + BAR + 4} y={y} fill={INK}>{n.label}</text><text x={p.x + BAR + 4} y={y + 13} fill={MUTED}>{format(n.value, 'big')} · {format(n.value / total, 'pct0')}</text></g></g>
            })}
          </svg>
        )}
      </div>
    </section>
  )
}
