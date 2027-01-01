/** Landing pages: one picture per section, and all of them on Home. They draw without the chart library, so they open quickly. */
import { useMemo, useRef, useState, type ReactNode } from 'react'
import { Plot } from '../blocks/Plot'
import { Rank } from '../blocks/Rank'
import { Spark } from '../blocks/Table'
import { Treemap } from '../blocks/Treemap'
import { WorldMap } from '../blocks/WorldMap'
import { country, direction, format } from '../format'
import type { Block } from '../types'
import { COINS, view, type Index, type Price, type Row, oncePerCompany } from './data'
import { Chips, Notes, run, State, Strip, useFeed, useLoad } from './parts'

export function CoinMap({ height = 260 }: { height?: number }) {
  const { prices, state } = useFeed()
  const sizes = useRef<Record<string, number>>({}) // fixed while the page is open, so that tiles do not jump with every trade
  const items = Object.keys(COINS).flatMap((c) => {
    const p = prices[c]
    if (!p?.volume) return []
    return [{ id: c, label: c, sub: COINS[c], size: (sizes.current[c] ??= p.volume * p.last), value: p.open ? p.last / p.open - 1 : null }]
  })
  if (!items.length) return <p className="state muted">{state === 'failed' ? 'Coinbase cannot be reached, so there is no crypto map. Trying again.' : 'Loading crypto prices'}</p>
  return <Treemap block={{ type: 'treemap', title: 'Crypto, 24 hours, live', sizename: 'value traded, USD', valuename: '24h change', fmt: 'chgpct', hi: 0.06, height, link: '{id} GP', items }} run={run} />
}

const PAINT = { growth: ['Revenue growth', 0.25], margin: ['Operating margin', 0.4], roic: ['Return on capital', 0.4] } as const
export function CompanyMap({ index, height = 320, sector = '' }: { index?: Index; height?: number; sector?: string }) {
  const [by, setBy] = useState<keyof typeof PAINT>('growth')
  const items = useMemo(() => oncePerCompany((index?.companies ?? []).filter((c) => (c.revenue ?? 0) > 0 && (!sector || c.sector === sector))).map((c) => ({ id: c.symbol, label: c.symbol, sub: c.name, group: c.sector, size: c.revenue!, value: c[by] ?? null })), [index, by, sector])
  if (!items.length) return null
  const [name, hi] = PAINT[by]
  return <><div className="chips" role="group" aria-label="Colour by">{(Object.keys(PAINT) as (typeof by)[]).map((k) => <button key={k} aria-pressed={k === by} onClick={() => setBy(k)}>{PAINT[k][0]}</button>)}</div>
    <Treemap block={{ type: 'treemap', title: 'US companies by revenue', sizename: 'revenue, USD', valuename: name.toLowerCase(), fmt: 'chgpct1', hi, height, link: '{id} FA', items }} run={run} /></>
}

const SHOWS = { growth: 'Growth', inflation: 'Inflation', unemployment: 'Jobless', income: 'Income', balance: 'Current a/c', ageing: 'Over 65' }
export function EconomyMap({ index, ranked = false }: { index?: Index; ranked?: boolean }) {
  const all = (Object.keys(SHOWS) as (keyof typeof SHOWS)[]).filter((k) => index?.pages.includes(`WMAP.${k}`))
  const [pick, setShow] = useState<keyof typeof SHOWS>('growth')
  const show = all.includes(pick) ? pick : all[0]
  const v = useLoad(`map ${show}`, () => (show ? view(`WMAP.${show}`) : Promise.resolve(null)))
  const only = index?.pages.filter((p) => p.startsWith('ECO.')).map((p) => p.slice(4))
  const map = v.data?.blocks.find((b) => b.type === 'map')
  if (!index || !show) return null
  return <><Chips all={all.map((k) => SHOWS[k])} value={SHOWS[show]} set={(n) => setShow(all.find((k) => SHOWS[k] === n)!)} label="Figure" />
    {map ? <WorldMap block={{ ...map, link: 'ECO {c}', only }} run={run} /> : <State error={v.error} retry={v.retry} />}
    {ranked && map && <Rank block={{ type: 'rank', title: 'Major economies', plain: true, fmt: map.fmt, link: 'ECO {id}', items: map.values.filter((x: { c: string }) => only!.includes(x.c)).map((x: { c: string; v: number; y: string }) => ({ id: x.c, label: country(x.c), v: x.v })) }} run={run} />}
    {ranked && v.data && <Notes v={v.data} />}</>
}

const NAMES: Record<string, string> = { VIX: 'VIX volatility', OFRFSI: 'Financial stress', CFNG: 'Crypto fear & greed', US10Y: 'US 10-year yield', SOFR: 'Overnight rate', GOLD: 'Gold, monthly' }
/** Where today's level sits between the lowest and highest of the last three months. */
function Gauges({ rows }: { rows: Record<string, Row> }) {
  const shown = ['VIX', 'OFRFSI', 'CFNG', 'US10Y', 'SOFR', 'GOLD'].map((s) => rows[s]).filter((r) => r?.spark.length > 1)
  return <div className="gauges">{shown.map((r) => {
    const lo = Math.min(...r.spark), hi = Math.max(...r.spark), at = hi > lo ? (r.last - lo) / (hi - lo) : 0.5
    return <a key={r.symbol} href={`#/markets/${r.symbol}`}><span title={r.name}>{NAMES[r.symbol] ?? r.symbol}</span><b>{format(r.last, 'num')} <small className={direction(r.chg)}>{format(r.chg, 'chg')}</small></b><Spark data={r.spark} width={110} height={26} />
      <i title={`Between ${format(lo, 'num')} and ${format(hi, 'num')}`}><u style={{ left: `${Math.max(0, Math.min(1, at)) * 100}%` }} /></i></a>
  })}</div>
}

export function Movers({ rows, span, prices, limit = 14 }: { rows: Record<string, Row>; span: '1D' | '1W' | '1M' | 'YTD'; prices: Record<string, Price>; limit?: number }) {
  const key = ({ '1D': 'pct', '1W': 'w', '1M': 'm', YTD: 'ytd' } as const)[span]
  const coins = span === '1D' ? Object.keys(COINS).slice(0, 6).flatMap((c) => (prices[c]?.open ? [{ id: c, v: prices[c].last / prices[c].open! - 1 }] : [])) : []
  const all = [...Object.values(rows).filter((r) => r.w !== null && r.symbol !== 'CFNG' && typeof r[key] === 'number').map((r) => ({ id: r.symbol, v: r[key]! })), ...coins].sort((a, b) => b.v - a.v)
  const items = all.length > limit ? [...all.slice(0, limit / 2), ...all.slice(-limit / 2)] : all
  return items.length ? <Rank block={{ type: 'rank', title: all.length > limit ? 'Strongest and weakest' : 'Strongest to weakest', fmt: 'chgpct', link: '{id} GP', items }} run={run} /> : null
}

function Tape({ rows }: { rows: Record<string, Row> }) {
  const { prices } = useFeed()
  const items = [...Object.keys(COINS).slice(0, 8).flatMap((c) => { const p = prices[c]; return p ? [{ s: c, v: p.last, d: p.open ? p.last / p.open - 1 : null, f: 'chgpct' }] : [] }),
    ...Object.values(rows).filter((r) => r.chg !== null).slice(0, 24).map((r) => ({ s: r.symbol, v: r.last, d: r.pct ?? r.chg, f: r.pct !== null ? 'chgpct' : 'chg' }))]
  const strip = (hidden: boolean) => <div aria-hidden={hidden || undefined}>{items.map((i) => <a key={i.s} href={`#/markets/${i.s}`} tabIndex={hidden ? -1 : undefined}><b>{i.s}</b> {format(i.v, 'num')} <span className={direction(i.d)}>{format(i.d, i.f)}</span></a>)}</div>
  return <div className="tape" role="group" aria-label="Latest levels">{strip(false)}{strip(true)}</div>
}

function Card({ code, title, to, n, wide, children }: { code: string; title: string; to: string; n: number; wide?: boolean; children: ReactNode }) {
  return <section className={`card ${wide ? 'wide' : ''}`}><Strip code={code} title={title} level={2}><a data-n={n} href={`#/${to}`}>{n}) Open</a></Strip>{children}</section>
}

export function Home({ index, rows }: { index: { data?: Index; error?: string; retry: () => void }; rows: Record<string, Row> }) {
  const { prices } = useFeed()
  const [span, setSpan] = useState<'1D' | '1W' | '1M' | 'YTD'>('1M')
  const d = index.data
  return (
    <>
      <Tape rows={rows} />
      <div className="cards">
        <Card code="MKT" title="Crypto Heat Map" to="markets" n={91} wide><CoinMap height={290} /></Card>
        <Card code="RISK" title="Risk and Rates" to="markets/VIX" n={92}>{d ? <Gauges rows={rows} /> : <State error={index.error} retry={index.retry} />}</Card>
        {d && <>
          {d.pages.some((p) => p.startsWith('WMAP.')) && <Card code="WMAP" title="World Economy" to="economy" n={93} wide><EconomyMap index={d} /></Card>}
          <Card code="MOV" title="Across Markets" to="compare" n={94}><Chips all={['1D', '1W', '1M', 'YTD'] as const} value={span} set={setSpan} /><Movers rows={rows} prices={prices} span={span} /></Card>
          {d.companies.length > 1 && <Card code="EQS" title="Company Map" to="companies" n={95} wide><CompanyMap index={d} /></Card>}
          {d.pages.includes('CRV') && <Card code="CRV" title="US Yield Curve" to="economy/CRV" n={96}><Curve /></Card>}
        </>}
      </div>
    </>
  )
}
function Curve() {
  const v = useLoad('CRV', () => view('CRV'))
  const block = v.data?.blocks.find((b: Block) => b.type === 'plot')
  return block ? <Plot block={block} /> : <State error={v.error} retry={v.retry} />
}
