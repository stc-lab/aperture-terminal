import { fill, format } from '../format'
import type { Block, Run } from '../types'
import { SERIES, trend } from './palette'

/** Bars either side of zero, or from the left when nothing is negative. Every value is printed. */
export function Rank({ block, run }: { block: Block; run: Run }) {
  const items = block.items as { id: string; label?: string; v: number }[]
  const oneWay = items.every((i) => i.v >= 0), plain = block.plain // plain: high is neither good nor bad
  const top = Math.max(...items.map((i) => Math.abs(i.v)), 1e-9)
  return (
    <section className="block"><header><h3>{block.title}</h3></header>
      <div className={`rank ${oneWay ? 'oneway' : ''}`}>{items.map((i) => (
        <button key={i.id} disabled={!block.link} onClick={(e) => run(fill(block.link, i), e.ctrlKey)}>
          <span>{i.label ?? i.id}</span>
          <i><u style={{ width: `${(Math.abs(i.v) / top) * (oneWay ? 100 : 50)}%`, [i.v < 0 ? 'right' : 'left']: oneWay ? 0 : '50%', background: plain ? SERIES[0] : trend(i.v < 0 ? -1 : 1, 1) }} /></i>
          <b className={plain ? '' : i.v < 0 ? 'down' : i.v > 0 ? 'up' : ''}>{format(i.v, block.fmt)}</b>
        </button>))}</div>
    </section>
  )
}
