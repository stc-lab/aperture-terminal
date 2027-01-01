/** Up to five securities side by side: growth of 100, risk figures and correlation. */
import { useMemo, useState } from 'react'
import { Heatmap } from '../blocks/Heatmap'
import { format, direction } from '../format'
import { COINS, daily, type Row } from './data'
import { align, correlation, facts, returns, type Point } from './maths'
import { Chips, Draw, run, State, useFeed, useLoad } from './parts'

const START = ['BTC', 'ETH', 'EURUSD', 'WTI']
const SPANS = { '3M': 92, '6M': 183, '1Y': 366 }
export function Compare({ rows, item }: { rows: Record<string, Row>; item: string }) {
  const { prices } = useFeed()
  const [span, setSpan] = useState<keyof typeof SPANS>('1Y')
  const able = [...Object.keys(COINS).filter((c) => prices[c]), ...Object.values(rows).filter((r) => r.w !== null).map((r) => r.symbol)] // daily prices only: rates and monthly figures have no daily return
  const asked = (item ? item.split(',') : START).filter((s, i, a) => a.indexOf(s) === i).slice(0, 5)
  const picked = item ? asked : asked.filter((s) => able.includes(s))
  const go = (list: string[]) => { location.hash = `#/compare/${list.join(',')}` }
  const key = picked.join()
  const got = useLoad(`compare ${key}`, async () => { const r = await Promise.allSettled(picked.map(daily)); return picked.map((s, i) => { const x = r[i]; return { s, data: x.status === 'fulfilled' ? x.value : [], error: x.status === 'rejected' ? String(x.reason.message) : '' } }) })
  const made = useMemo(() => {
    const good = got.data?.filter((g) => g.data.length) ?? []
    if (!good.length) return null
    const end = Math.max(...good.map((g) => g.data[g.data.length - 1][0])), cut = good.map((g) => g.data.filter((d) => d[0] >= end - SPANS[span] * 86400))
    const same = align(cut)
    if (same.t.length < 20) return null
    const r = same.v.map(returns)
    return { names: good.map((g) => g.s), days: same.t.length, stats: same.v.map((v) => facts(v.map((x, i) => [same.t[i], x] as Point))!), z: r.map((a) => r.map((b) => correlation(a, b))),
      chart: { type: 'chart', title: 'Growth of 100', height: 300, series: good.map((g, i) => ({ name: g.s, kind: 'line', data: same.v[i].map((x, k) => [same.t[k], (x / same.v[i][0]) * 100]) })) } }
  }, [got.data, span])
  const blocks = useMemo(() => (made ? [made.chart] : []), [made])
  return (
    <div>
      <div className="filters"><label>Add<select value="" disabled={picked.length >= 5} onChange={(e) => e.target.value && go([...picked, e.target.value])}><option value="">{picked.length >= 5 ? 'Five at most' : 'Choose a security'}</option>{able.filter((s) => !picked.includes(s)).map((s) => <option key={s} value={s}>{s} {COINS[s] ?? rows[s]?.name}</option>)}</select></label></div>
      <div className="picked">{picked.map((s) => <button key={s} aria-label={`Remove ${s}`} disabled={picked.length < 2} onClick={() => go(picked.filter((x) => x !== s))}>{s} ×</button>)}</div>
      <Chips all={Object.keys(SPANS) as (keyof typeof SPANS)[]} value={span} set={setSpan} />
      {got.data?.filter((g) => g.error).map((g) => <p key={g.s} className="notice">{g.s}: {g.error}</p>)}
      {made ? <>
        <Draw blocks={blocks} />
        <div className="scroll"><table><thead><tr><th>Security</th><th className="num">Change</th><th className="num">Volatility</th><th className="num">Deepest fall</th><th className="num">Worst day</th></tr></thead>
          <tbody>{made.names.map((s, i) => { const f = made.stats[i]; return <tr key={s}><td>{s}</td><td className={`num ${direction(f.change)}`}>{format(f.change, 'chgpct1')}</td><td className="num">{format(f.vol, 'pct1')}</td><td className="num">{format(f.fall, 'chgpct1')}</td><td className="num">{format(f.worst, 'chgpct1')}</td></tr> })}</tbody></table></div>
        {made.names.length > 1 && <Heatmap block={{ type: 'heatmap', title: 'How closely they move together', x: made.names, y: made.names, z: made.z, lo: -1, hi: 1, fmt: 'num2', diverging: true, rowlink: '{y} GP' }} run={run} />}
        <p className="source">Uses the {made.days} days that every one of them has. Coins trade at weekends and currencies do not, so only shared days count. 1 means they always move the same way, 0 means no link, −1 means opposite. Past figures, not a forecast.</p>
      </> : got.data ? <p className="state muted">Not enough shared days to compare.</p> : <State error={got.error} retry={got.retry} />}
    </div>
  )
}
