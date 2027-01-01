import { csv, download, fill, format } from '../format'
import type { Block, Run } from '../types'
import { heat } from './palette'

export function Heatmap({ block, run }: { block: Block; run: Run }) {
  const z = block.z as (number | null)[][]
  const all = z.flat().filter((v): v is number => v !== null)
  const lo = block.lo ?? Math.min(...all)
  const hi = block.hi ?? Math.max(...all)
  const small = block.x.length > 14
  const save = () => download('aperture-matrix.csv', csv([{ key: '_', label: '' }, ...block.x.map((x: string, i: number) => ({ key: `c${i}`, label: x }))], z.map((r, j) => ({ _: block.y[j], ...Object.fromEntries(r.map((v, i) => [`c${i}`, v])) }))))
  return (
    <section className="block">
      <header>
        <h3>{block.title}</h3>
        {all.length > 0 && <span className="ramp"><span>{format(lo, block.fmt)}</span><i style={{ background: `linear-gradient(90deg, ${[0, 0.25, 0.5, 0.75, 1].map((t) => heat(lo + (hi - lo) * t, lo, hi, block.diverging)).join(',')})` }} /><span>{format(hi, block.fmt)}</span></span>}
        <button className="tool" onClick={save}>CSV</button>
      </header>
      <div className="scroll">
        <table className={`heat ${small ? 'small' : ''}`}>
          <thead><tr><th />{block.x.map((x: string, i: number) => <th key={i}>{x}</th>)}</tr></thead>
          <tbody>
            {z.map((row, j) => (
              <tr key={j}>
                <th>{block.rowlink ? <button className="link" onClick={(e) => run(fill(block.rowlink, { y: block.y[j] }), e.ctrlKey)}>{block.y[j]}</button> : block.y[j]}</th>
                {row.map((v, i) => <td key={i} style={v === null ? undefined : { background: heat(v, lo, hi, block.diverging) }} title={`${block.y[j]}, ${block.x[i]}: ${format(v, block.fmt)}`}>{v === null ? '' : format(v, block.fmt)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}
