import { useMemo, useState } from 'react'
import { fill, format } from '../format'
import type { Block, Run } from '../types'
import { trend } from './palette'
import { useWidth } from './Plot'

export type Tile = { id: string; label: string; sub?: string; group?: string; size: number; value: number | null }
export type Rect = { x: number; y: number; w: number; h: number }

/** Squarified layout: every rectangle's area is proportional to its size, and shapes stay close to square. Sizes must be sorted, largest first. */
export function squarify(sizes: number[], box: Rect): Rect[] {
  const total = sizes.reduce((a, b) => a + b, 0), out: Rect[] = []
  let { x, y, w, h } = box, i = 0
  const scale = total > 0 ? (w * h) / total : 0
  while (i < sizes.length) {
    const side = Math.min(w, h), areas: number[] = []
    let sum = 0, worst = Infinity
    while (i + areas.length < sizes.length) {
      const a = sizes[i + areas.length] * scale, s = sum + a, big = Math.max(areas[0] ?? a, a)
      const next = Math.max((side * side * big) / (s * s), (s * s) / (side * side * a))
      if (areas.length && next > worst) break
      areas.push(a); sum = s; worst = next
    }
    const deep = side > 0 ? sum / side : 0
    let at = 0
    for (const a of areas) {
      const along = deep > 0 ? a / deep : 0
      out.push(w < h ? { x: x + at, y, w: along, h: deep } : { x, y: y + at, w: deep, h: along })
      at += along
    }
    if (w < h) { y += deep; h -= deep } else { x += deep; w -= deep }
    i += areas.length
  }
  return out
}

const HEAD = 15
/** Tiles sized by one measure and coloured by another, optionally in named groups. */
export function Treemap({ block, run }: { block: Block; run: Run }) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const [asTable, setAsTable] = useState(false)
  const [tip, setTip] = useState<Tile | null>(null)
  const H: number = block.height ?? 300
  const all = useMemo(() => (block.items as Tile[]).filter((t) => t.size > 0).sort((a, b) => b.size - a.size), [block.items])
  const shape = all.map((t) => `${t.id}:${t.size}`).join()
  const room = Math.max(12, Math.floor((width * H) / 1000)) // below this a tile cannot be read or touched
  const laid = useMemo(() => {
    if (!width) return { tiles: [], heads: [] as (Rect & { name: string })[] }
    const shown = all.slice(0, room), box = { x: 0, y: 0, w: width, h: H }
    const names = [...new Set(shown.map((t) => t.group ?? ''))]
    if (names.length < 2) return { tiles: squarify(shown.map((t) => t.size), box).map((r, i) => ({ r, id: shown[i].id })), heads: [] }
    const groups = names.map((name) => { const items = shown.filter((t) => (t.group ?? '') === name); return { name, items, size: items.reduce((a, t) => a + t.size, 0) } }).sort((a, b) => b.size - a.size)
    const heads: (Rect & { name: string })[] = []
    const tiles = squarify(groups.map((g) => g.size), box).flatMap((r, k) => {
      const head = r.h > 46 && r.w > 50 ? HEAD : 0
      if (head) heads.push({ ...r, h: HEAD, name: groups[k].name })
      return squarify(groups[k].items.map((t) => t.size), { x: r.x + 1, y: r.y + head, w: Math.max(0, r.w - 2), h: Math.max(0, r.h - head - 1) }).map((q, i) => ({ r: q, id: groups[k].items[i].id }))
    })
    return { tiles, heads }
  }, [shape, width, H, room]) // eslint-disable-line react-hooks/exhaustive-deps
  const by = new Map(all.map((t) => [t.id, t]))
  const top: number = block.hi
  const open = (t: Tile, aside = false) => block.link && run(fill(block.link, t), aside)
  return (
    <section className="block treemap">
      <header><h3>{block.title}</h3>
        <span className="ramp"><span>{format(-top, block.fmt)}</span><i style={{ background: `linear-gradient(90deg, ${[-1, -0.5, 0, 0.5, 1].map((t) => trend(t * top, top)).join(',')})` }} /><span>{format(top, block.fmt)}</span></span>
        <button className="tool" onClick={() => setAsTable(!asTable)}>{asTable ? 'Map' : 'Table'}</button></header>
      <div ref={ref} className="tiles" style={asTable ? undefined : { height: H }} onPointerLeave={() => setTip(null)}>
        {asTable ? <div className="scroll tall"><table><thead><tr><th>Name</th><th className="num">{block.sizename}</th><th className="num">{block.valuename}</th></tr></thead>
          <tbody>{all.map((t) => <tr key={t.id}><td>{t.label} {t.sub}</td><td className="num">{format(t.size, 'big')}</td><td className="num">{format(t.value, block.fmt)}</td></tr>)}</tbody></table></div>
          : laid.tiles.map(({ r, id }) => {
            const t = by.get(id)
            if (!t) return null
            const font = Math.min(30, r.h / 2.6, (r.w - 4) / (Math.max(t.label.length, 4) * 0.6))
            return (
              <button key={id} style={{ left: r.x, top: r.y, width: Math.max(0, r.w - 1), height: Math.max(0, r.h - 1), background: trend(t.value, top) }} tabIndex={r.w * r.h > 1500 ? 0 : -1}
                aria-label={`${t.label} ${t.sub ?? ''} ${format(t.value, block.fmt)}`} onPointerEnter={(e) => e.pointerType === 'mouse' && setTip(t)} onClick={(e) => open(t, e.ctrlKey)}>
                {font >= 8 && <b style={{ fontSize: font }}>{t.label}</b>}
                {font >= 11 && r.h > font * 2.1 && <span style={{ fontSize: Math.max(10, font * 0.6) }}>{format(t.value, block.fmt)}</span>}
              </button>
            )
          })}
        {!asTable && laid.heads.map((h) => <i key={h.name} className="head" style={{ left: h.x, top: h.y, width: h.w - 1, height: h.h }}>{h.name}</i>)}
        {tip && !asTable && <div className="tip" style={{ right: 6, bottom: 6, top: 'auto' }}><b>{tip.label} {tip.sub}</b><div>{block.valuename} <b>{format(tip.value, block.fmt)}</b></div><div>{block.sizename} <b>{format(tip.size, 'big')}</b></div></div>}
      </div>
      {!asTable && <p className="caption">Size: {block.sizename}. Colour: {block.valuename}.{all.length > room && ` The largest ${room} of ${all.length} are drawn; the table has all.`}</p>}
    </section>
  )
}
