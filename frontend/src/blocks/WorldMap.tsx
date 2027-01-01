import { useEffect, useState } from 'react'
import { country, fill, format } from '../format'
import type { Block, Run } from '../types'
import { shade } from './palette'

let outlines: Promise<Record<string, string>> | null = null

/** World map coloured by one figure per country. Equal Earth projection, so areas keep their true proportions. */
export function WorldMap({ block, run }: { block: Block; run: Run }) {
  const [shapes, setShapes] = useState<Record<string, string> | null>(null)
  const [tip, setTip] = useState('')
  useEffect(() => { let on = true; (outlines ??= import('./world.json').then((m) => m.default)).then((s) => on && setShapes(s), () => { outlines = null }); return () => { on = false } }, [])
  const values = new Map<string, { v: number; y: string }>(block.values.map((x: any) => [x.c, x]))
  const { lo, hi, fmt, diverging } = block
  const at = values.get(tip)
  const can = (c: string) => block.link && values.has(c) && (!block.only || block.only.includes(c))
  return (
    <section className="block worldmap">
      <header><h3>{block.title}</h3><span className="ramp"><span>≤ {format(lo, fmt)}</span><i style={{ background: `linear-gradient(90deg, ${[0, 0.25, 0.5, 0.75, 1].map((t) => shade(lo + (hi - lo) * t, lo, hi, diverging)).join(',')})` }} /><span>≥ {format(hi, fmt)}</span></span></header>
      <div className="plotarea" onPointerLeave={() => setTip('')}>
        <svg viewBox="0 0 1000 432" role="img" aria-label={`${block.title} by country. The table lists every value.`}>
          {shapes && Object.entries(shapes).map(([c, d]) => {
            const x = values.get(c)
            return <path key={c} d={d} fill={x ? shade(x.v, lo, hi, diverging) : '#0d0d0d'} className={can(c) ? 'open' : ''} stroke={c === tip ? '#fff' : '#000'} strokeWidth={c === tip ? 1.6 : 0.7} onPointerMove={() => setTip(c)} onClick={(e) => can(c) && run(fill(block.link, { c }), e.ctrlKey)} />
          })}
        </svg>
        <p className="caption">{tip && !tip.startsWith('-') ? <><b>{country(tip)}</b> {at ? <>{format(at.v, fmt)} <span>in {String(at.y).slice(0, 4)}</span></> : 'no recent figure'}</> : 'Touch or point at a country. Near-black means no recent figure. Outlines: Natural Earth.'}</p>
      </div>
    </section>
  )
}
