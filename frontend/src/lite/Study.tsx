/** A price chart with studies, worked out on the device. */
import { useMemo, useState } from 'react'
import { format } from '../format'
import type { Block } from '../types'
import { bands, drawdown, facts, rsi, sma, type Point } from './maths'
import { Draw } from './parts'

const STUDIES = ['SMA 20', 'SMA 50', 'SMA 200', 'Bollinger', 'RSI', 'Drawdown'] as const
type Name = (typeof STUDIES)[number]
let chosen: Name[] = [] // stays when another security opens

/** ``data`` holds [time, close] or [time, open, high, low, close]. ``before`` is earlier history, so that averages start on time. */
export function Study({ name, title, data, before = [], candles = false, intraday = false }: { name: string; title: string; data: number[][]; before?: number[][]; candles?: boolean; intraday?: boolean }) {
  const [on, setOn] = useState(chosen)
  const toggle = (s: Name) => setOn((chosen = on.includes(s) ? on.filter((x) => x !== s) : [...on, s]))
  const { blocks, stats } = useMemo(() => {
    const all = [...before, ...data], close = all.map((d) => d[d.length - 1]), skip = before.length, time = (i: number) => all[i][0]
    const line = (label: string, v: (number | null)[], kind = 'line') => ({ name: label, kind, data: v.map((x, i) => [time(i), x]).filter(([, x], i) => x !== null && i >= skip) as Point[] })
    const over = on.flatMap((s) => { const n = /^SMA (\d+)$/.exec(s)?.[1]; if (n) return [line(s, sma(close, +n))]; if (s !== 'Bollinger') return []; const b = bands(close); return [line('Upper band', b.hi), line('Lower band', b.lo)] }).filter((s) => s.data.length)
    const out: Block[] = [{ type: 'chart', title, height: 300, mountain: !candles, intraday, series: [{ name, kind: data[0]?.length > 2 ? 'candles' : 'line', data }, ...over] }]
    if (on.includes('RSI')) out.push({ type: 'chart', title: 'RSI 14', height: 110, intraday, series: [line('RSI', rsi(close))] })
    if (on.includes('Drawdown')) out.push({ type: 'chart', title: 'Below the period’s high, %', height: 110, intraday, series: [{ name: 'Drawdown', kind: 'area', data: drawdown(close.slice(skip)).map((x, i) => [time(i + skip), x * 100]) }] })
    return { blocks: out, stats: facts(data.map((d) => [d[0], d[d.length - 1]])) }
  }, [name, title, data, before, candles, intraday, on])
  return (
    <>
      <div className="chips studies" role="group" aria-label="Studies">{STUDIES.map((s) => <button key={s} aria-pressed={on.includes(s)} onClick={() => toggle(s)}>{s}</button>)}</div>
      <Draw blocks={blocks} />
      {stats && <div className="ticket"><dl>{([['Period', stats.change, 'chgpct1'], ['Volatility', stats.vol, 'pct1'], ['Deepest fall', stats.fall, 'chgpct1'], ['Best step', stats.best, 'chgpct1'], ['Worst step', stats.worst, 'chgpct1']] as const).map(([k, v, f]) => <div key={k}><dt>{k}</dt><dd>{format(v, f)}</dd></div>)}</dl></div>}
    </>
  )
}
