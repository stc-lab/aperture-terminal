/** What the portfolio holds and how today's holdings would have moved over the past year. */
import { useMemo } from 'react'
import { Treemap } from '../blocks/Treemap'
import { format } from '../format'
import { COINS, daily, type Row } from './data'
import { align, facts, returns, type Point } from './maths'
import { Draw, run, State, useLoad } from './parts'
import type { Line } from './store'

/** Daily dollars for one unit of an asset. Currencies come from the daily rates, turned round where the pair is quoted the other way. */
async function history(asset: string, rows: Record<string, Row>): Promise<Point[]> {
  if (Object.hasOwn(COINS, asset) && !rows[`${asset}USD`]) return daily(asset)
  if (rows[`${asset}USD`]) return daily(`${asset}USD`)
  return (await daily(`USD${asset}`)).map(([t, v]) => [t, 1 / v])
}
export function Risk({ lines, rows, currency }: { lines: Line[]; rows: Record<string, Row>; currency: string }) {
  const held = new Map<string, number>()
  for (const l of lines) if (l.value) held.set(l.asset, (held.get(l.asset) ?? 0) + l.qty)
  const moving = [...held.keys()].filter((a) => a !== 'USD'), key = [...held].join()
  const past = useLoad(`risk ${key}`, async () => {
    const all = await Promise.all(moving.map((a) => history(a, rows)))
    const since = Date.now() / 1000 - 366 * 86400, same = align(all.map((p) => p.filter((d) => d[0] >= since)))
    return same.t.map((t, i) => [t, moving.reduce((sum, a, k) => sum + held.get(a)! * same.v[k][i], held.get('USD') ?? 0)] as Point)
  })
  const stats = past.data ? facts(past.data) : null
  const blocks = useMemo(() => (past.data?.length ? [{ type: 'chart', title: 'Today’s holdings over the past year, USD', height: 220, mountain: true, series: [{ name: 'Value', kind: 'line', data: past.data }] }] : []), [past.data])
  const tiles = [...held.keys()].map((a) => { const own = lines.filter((l) => l.asset === a && l.value), value = own.reduce((s, l) => s + l.value!, 0), day = own.every((l) => l.day === null) ? null : own.reduce((s, l) => s + (l.day ?? 0), 0); return { id: a, label: a, sub: COINS[a] ?? '', size: value, value: day === null ? null : day / (value - day) } })
  if (!held.size) return null
  const bad = past.data && past.data.length > 20 ? returns(past.data.map((d) => d[1])).sort((a, b) => a - b) : []
  return (
    <>
      <Treemap block={{ type: 'treemap', title: 'Positions by value', sizename: `value, ${currency}`, valuename: '24h change', fmt: 'chgpct', hi: 0.06, height: 150, items: tiles }} run={run} />
      {moving.length > 0 && (past.data ? <>
        <Draw blocks={blocks} />
        {stats && <div className="ticket"><dl>{([['Year', stats.change, 'chgpct1'], ['Volatility', stats.vol, 'pct1'], ['Deepest fall', stats.fall, 'chgpct1'], ['Worst day', stats.worst, 'chgpct1'], ['One day in 20 lost at least', -bad[Math.floor(bad.length * 0.05)], 'pct1']] as const).map(([k, v, f]) => <div key={k}><dt>{k}</dt><dd>{format(v, f)}</dd></div>)}</dl></div>}
        <p className="source">This holds today’s amounts for the whole year, so it shows how risky they are. It is not your own record.</p>
      </> : <State error={past.error} retry={past.retry} />)}
    </>
  )
}
