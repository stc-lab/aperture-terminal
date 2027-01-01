import { useEffect, useRef, useState } from 'react'
import { format } from '../format'
import type { Block } from '../types'
import { color, GRID, INK, MUTED, SURFACE } from './palette'
import { scale, tickLabel } from './scale'

type S = { name: string; kind: string; x: (number | string)[]; y: (number | null)[]; y2?: (number | null)[]; labels?: string[]; tone?: string; big?: boolean }

export function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null)
  const [w, setW] = useState(0)
  useEffect(() => {
    const o = new ResizeObserver(([e]) => setW(Math.floor(e.contentRect.width)))
    if (ref.current) o.observe(ref.current)
    return () => o.disconnect()
  }, [])
  return [ref, w]
}

/** Plot with a numeric or categorical x axis: lines, bars, bands, areas and scatter. */
export function Plot({ block }: { block: Block }) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const [hover, setHover] = useState<number | null>(null)
  const [asTable, setAsTable] = useState(false)
  const series = block.series as S[]
  const cats = typeof series.find((s) => s.x.length)?.x[0] === 'string' ? [...new Set(series.flatMap((s) => s.x as string[]))] : null
  const H: number = block.height
  const longest = cats ? Math.max(...cats.map((c) => c.length)) : 0
  const tilt = cats !== null && width > 0 && (longest * 6.2 + 8) * cats.length > width - 60
  const bottom = tilt ? Math.min(78, 14 + longest * 4.4) : block.xlabel ? 32 : 20
  const box = { l: 52, r: 12, t: 8, b: H - bottom }
  const xs = cats ? [] : (series.flatMap((s) => s.x) as number[]).filter(Number.isFinite)
  const ys = series.flatMap((s) => [...s.y, ...(s.y2 ?? [])]).filter((v): v is number => v !== null)
  const bars = series.filter((s) => s.kind === 'bar')
  if (!ys.length) return <section className="block"><header><h3>{block.title}</h3></header><p className="muted pad">No observations.</p></section>
  let lo = Math.min(...ys), hi = Math.max(...ys)
  if (bars.length || series.some((s) => s.kind === 'area')) { lo = Math.min(0, lo); hi = Math.max(0, hi) }
  const pad = (hi - lo || Math.abs(hi) || 1) * 0.06
  const Y = scale(lo === 0 ? 0 : lo - pad, hi === 0 ? 0 : hi + pad, box.b, box.t)
  const slot = cats ? (width - box.l - box.r) / cats.length : 0
  const n = Math.max(...series.map((s) => s.x.length))
  const barGap = !cats && bars.length ? (Math.max(...xs) - Math.min(...xs)) / Math.max(1, n - 1) / 2 : 0
  const X = cats ? null : scale(Math.min(...xs) - barGap, Math.max(...xs) + barGap, box.l, width - box.r, block.logx, Math.max(3, Math.floor(width / 90)))
  const px = (v: number | string) => (cats ? box.l + (cats.indexOf(v as string) + 0.5) * slot : X!(v as number))
  const bw = Math.max(1, (cats ? slot : (width - box.l - box.r) / n) * 0.82 - 1)
  const side = cats && bars.length > 1 && bars.every((s) => !s.tone) ? bars.length : 1 // several bar series stand side by side
  const path = (s: S, key: 'y' | 'y2' = 'y') => {
    let d = '', pen = false
    s.x.forEach((x, i) => {
      const v = s[key]![i]
      if (v === null) { pen = false; return }
      d += `${pen ? 'L' : 'M'}${px(x).toFixed(1)},${Y(v).toFixed(1)}`
      pen = true
    })
    return d
  }
  const tones = series.map((s, i) => color(i, s.tone))
  // The hover point is the nearest x across all series.
  const keys = cats ?? [...new Set(xs)].sort((a, b) => a - b)
  const near = hover === null ? null : keys.reduce<number | string>((b, k) => (Math.abs(px(k) - hover) < Math.abs(px(b) - hover) ? k : b), keys[0])
  const readout = near === null ? [] : series.flatMap((s, i) => {
    const k = s.x.indexOf(near as never)
    return k < 0 || s.y[k] === null ? [] : [{ i, name: s.labels?.[k] ?? s.name, text: s.y2 ? `${format(s.y[k], 'num')} to ${format(s.y2[k], 'num')}` : format(s.y[k], Math.abs(s.y[k]!) >= 1e5 ? 'big' : 'num') }]
  })
  const step = cats && !tilt ? 1 : cats ? Math.max(1, Math.ceil(12 / slot)) : 1
  return (
    <section className="block plot">
      <header><h3>{block.title}</h3><button className="tool" onClick={() => setAsTable(!asTable)}>{asTable ? 'Chart' : 'Table'}</button></header>
      {series.length > 1 && <div className="legend">{series.map((s, i) => <span key={i}><i style={{ background: tones[i], opacity: s.kind === 'band' ? 0.5 : 1 }} />{s.name}</span>)}</div>}
      <div ref={ref} className="plotarea">
        {asTable ? (
          <div className="scroll tall"><table><thead><tr><th>{block.xlabel || 'x'}</th>{series.map((s) => <th key={s.name} className="num">{s.name}</th>)}</tr></thead>
            <tbody>{keys.slice(0, 500).map((k) => <tr key={k}><td>{typeof k === 'number' ? format(k, 'num') : k}</td>{series.map((s, i) => { const j = s.x.indexOf(k as never); return <td key={i} className="num">{j < 0 ? '–' : format(s.y[j], 'num')}{j >= 0 && s.y2 ? ` to ${format(s.y2[j], 'num')}` : ''}</td> })}</tr>)}</tbody></table></div>
        ) : width > 60 && (
          <svg width={width} height={H} role="img" aria-label={`${block.title || series[0].name}. Use the Table button for the values.`} onPointerMove={(e) => setHover(e.clientX - e.currentTarget.getBoundingClientRect().left)} onPointerLeave={() => setHover(null)}>
            {Y.ticks.map((t) => <g key={t}><line x1={box.l} x2={width - box.r} y1={Y(t)} y2={Y(t)} stroke={t === 0 ? MUTED : GRID} /><text x={box.l - 5} y={Y(t) + 3} textAnchor="end">{tickLabel(t)}</text></g>)}
            {cats ? cats.map((c, i) => i % step === 0 && (tilt
              ? <text key={c} transform={`translate(${px(c) + 3},${box.b + 10}) rotate(-45)`} textAnchor="end">{c}</text>
              : <text key={c} x={px(c)} y={box.b + 13} textAnchor="middle">{c}</text>))
              : X!.ticks.map((t) => <text key={t} x={X!(t)} y={box.b + 13} textAnchor="middle">{tickLabel(t)}</text>)}
            {block.xlabel && !cats && <text x={(box.l + width - box.r) / 2} y={H - 4} textAnchor="middle" className="axis">{block.xlabel}</text>}
            {block.ylabel && <text transform={`translate(10,${(box.t + box.b) / 2}) rotate(-90)`} textAnchor="middle" className="axis">{block.ylabel}</text>}
            {series.map((s, i) => {
              if (s.kind === 'bar') return <g key={i} fill={tones[i]}>{s.x.map((x, k) => s.y[k] !== null && <rect key={k} x={px(x) - bw / 2 + (side > 1 ? (bars.indexOf(s) * bw) / side : 0)} width={Math.max(1, bw / side - (side > 1 ? 1 : 0))} y={Math.min(Y(0), Y(s.y[k]!))} height={Math.max(0.5, Math.abs(Y(s.y[k]!) - Y(0)))} rx={bw > 8 ? 2 : 0} opacity={near !== null && near !== x ? 0.6 : 1} />)}</g>
              if (s.kind === 'band') return <path key={i} fill={tones[i]} opacity={0.22} d={path(s) + s.x.map((_, k) => s.x.length - 1 - k).filter((k) => s.y2![k] !== null).map((k) => `L${px(s.x[k]).toFixed(1)},${Y(s.y2![k]!).toFixed(1)}`).join('') + 'Z'} />
              if (s.kind === 'area') return <g key={i}><path d={`${path(s)}L${px(s.x[s.x.length - 1])},${Y(0)}L${px(s.x[0])},${Y(0)}Z`} fill={tones[i]} opacity={0.18} /><path d={path(s)} fill="none" stroke={tones[i]} strokeWidth={2} /></g>
              if (s.kind === 'scatter') return <g key={i}>{s.x.map((x, k) => s.y[k] !== null && <g key={k}><circle cx={px(x)} cy={Y(s.y[k]!)} r={s.big || s.labels ? 4 : 2} fill={tones[i]} opacity={s.labels ? 1 : 0.45} stroke={s.labels ? SURFACE : 'none'} strokeWidth={2} />{s.labels && <text x={px(x) + (px(x) > width - 110 ? -7 : 7)} textAnchor={px(x) > width - 110 ? 'end' : 'start'} y={Y(s.y[k]!) + 3} fill={INK}>{s.labels[k]}</text>}</g>)}</g>
              return <path key={i} d={path(s)} fill="none" stroke={tones[i]} strokeWidth={2} strokeLinejoin="round" />
            })}
            {typeof block.mark === 'number' && X && block.mark >= Math.min(...xs) && block.mark <= Math.max(...xs) && <line x1={X(block.mark)} x2={X(block.mark)} y1={box.t} y2={box.b} stroke={MUTED} strokeDasharray="2 3" />}
            {near !== null && <line x1={px(near)} x2={px(near)} y1={box.t} y2={box.b} stroke={MUTED} opacity={0.6} />}
          </svg>
        )}
        {near !== null && !asTable && readout.length > 0 && (
          <div className="tip" style={px(near) > width / 2 ? { right: width - px(near) + 10 } : { left: px(near) + 10 }}>
            <b>{typeof near === 'number' ? format(near, 'num') : near}</b>
            {readout.map((r) => <div key={r.i}><i style={{ background: tones[r.i] }} />{r.name} <b>{r.text}</b></div>)}
          </div>
        )}
      </div>
    </section>
  )
}
