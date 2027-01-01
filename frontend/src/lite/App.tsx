/** The light edition: one list and one detail at a time on a phone, side by side on a tablet. */
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from 'react'
import { Spark } from '../blocks/Table'
import { day, direction, download, format, stamp } from '../format'
import type { Block, Prov, ViewData } from '../types'
import { candles, COINS, current, forget, newestFirst, RANGES, start, view, watch, within, type Company, type Index, type Range, type Row } from './data'
import { appraise, CASH, clear, load, parse, save, type Mine } from './store'

const Blocks = lazy(() => import('../blocks').then((m) => ({ default: m.Blocks }))) // the charts load with the first detail
const TABS = [['markets', 'Markets'], ['portfolio', 'Portfolio'], ['companies', 'Companies'], ['economy', 'Economy'], ['more', 'More']] as const
const PAGES: Record<string, [string, string]> = {
  CRV: ['US yield curve', 'Yields, slopes and recession signal'], MMKT: ['Money markets', 'SOFR and other overnight rates'],
  AUCT: ['Treasury auctions and debt', 'Recent results and total US debt'], COT: ['Futures positioning', 'What large traders hold'],
}
const country = (c: string) => new Intl.DisplayNames(['en'], { type: 'region' }).of(c) ?? c
const none = () => {}

function useRoute(): [string, string] {
  const hash = useSyncExternalStore((f) => { addEventListener('hashchange', f); return () => removeEventListener('hashchange', f) }, () => location.hash)
  const [, tab = '', item = ''] = hash.split('/')
  return [TABS.some(([t]) => t === tab) ? tab : 'markets', decodeURIComponent(item)]
}
const useFeed = () => useSyncExternalStore(watch, current)
const WIDE = matchMedia('(min-width: 800px)')
const useWide = () => useSyncExternalStore((f) => { WIDE.addEventListener('change', f); return () => WIDE.removeEventListener('change', f) }, () => WIDE.matches)

/** Loads something, and says plainly when it cannot. */
function useLoad<T>(key: string, job: () => Promise<T>) {
  const [s, set] = useState<{ key: string; data?: T; error?: string }>({ key })
  const [turn, retry] = useState(0)
  useEffect(() => {
    let on = true
    set({ key })
    job().then((data) => on && set({ key, data }), (e) => on && set({ key, error: e.message }))
    return () => { on = false }
  }, [key, turn]) // eslint-disable-line react-hooks/exhaustive-deps
  return { ...(s.key === key ? s : { key }), retry: () => retry(turn + 1) }
}
function State({ error, retry }: { error?: string; retry: () => void }) {
  return error ? <div className="state" role="alert"><p>{error}</p><button className="button" onClick={retry}>Try again</button></div> : <p className="state muted" role="status">Loading</p>
}

export function App() {
  const [tab, item] = useRoute()
  const wide = useWide()
  const index = useLoad<Index>('index', () => view<Index>('index'))
  const [{ mine, problem }, setMine] = useState(load)
  const [notice, setNotice] = useState(problem)
  const change = useCallback((m: Mine) => {
    try { save(m); setNotice('') } catch { setNotice('This browser did not save your change. It may be in private mode or out of space.') }
    setMine({ mine: m, problem: '' })
  }, [])
  useEffect(start, [])
  const rows = useMemo(() => Object.fromEntries((index.data?.board ?? []).flatMap((b) => b.rows as Row[]).map((r) => [r.symbol, r])), [index.data])
  const first: Record<string, string> = { markets: 'BTC', companies: index.data?.companies[0]?.symbol ?? '', economy: 'CRV' }
  const shown = item || (wide ? first[tab] ?? '' : '')
  const old = index.data ? Math.floor((Date.now() - Date.parse(index.data.generatedAt)) / 864e5) : 0
  const props = { index, rows, mine, change, shown }
  const list = tab === 'markets' ? <Markets {...props} /> : tab === 'companies' ? <Companies {...props} /> : tab === 'economy' ? <Economy {...props} /> : tab === 'portfolio' ? <Portfolio {...props} /> : <More {...props} />
  return (
    <>
      <header className="brand"><strong>APERTURE</strong><span>Light</span><Status /></header>
      {notice && <p className="notice" role="alert">{notice}</p>}
      {old > 2 && <p className="notice">Daily figures were last updated {old} days ago. Crypto prices are live.</p>}
      <main className={['portfolio', 'more'].includes(tab) ? 'one' : 'two'}>
        <section className="list" key={tab} inert={!!item && !wide} aria-label={TABS.find(([t]) => t === tab)![1]}>{list}</section>
        {shown && ['markets', 'companies', 'economy'].includes(tab) && (
          <section className={`detail ${item ? '' : 'default'}`} key={tab + shown} aria-label={shown}>
            {!wide && <a className="back" href={`#/${tab}`}>‹ {TABS.find(([t]) => t === tab)![1]}</a>}
            {tab === 'economy' ? <Page name={shown} /> : tab === 'companies' ? <CompanyPage c={index.data?.companies.find((c) => c.symbol === shown)} symbol={shown} ready={!!index.data} /> : Object.hasOwn(COINS, shown) ? <Coin coin={shown} {...props} /> : <Series row={rows[shown]} symbol={shown} {...props} />}
          </section>
        )}
      </main>
      <nav className="tabs" aria-label="Sections">{TABS.map(([t, name]) => <a key={t} href={`#/${t}`} aria-current={t === tab ? 'page' : undefined}><Icon name={t} />{name}</a>)}</nav>
    </>
  )
}

function Status() {
  const { state } = useFeed()
  const text = { loading: 'Connecting', live: 'Live', delayed: 'Connecting', paused: 'Paused', failed: 'No live prices' }[state]
  return <span className={`stream ${state === 'live' ? 'streaming' : state === 'failed' ? 'offline' : 'connecting'}`} title="Crypto prices from Coinbase"><i />{text}</span>
}
const SHAPES: Record<string, string> = {
  markets: 'M3 17l6-6 4 4 8-9', portfolio: 'M12 3a9 9 0 1 0 9 9h-9z M16 3.5A9 9 0 0 1 20.5 8H16z', companies: 'M5 21V4h9v17 M14 9h5v12 M3 21h18 M8 8h3 M8 12h3 M8 16h3',
  economy: 'M12 3a9 9 0 1 0 0 18a9 9 0 0 0 0-18z M3 12h18 M12 3c5 5 5 13 0 18 M12 3c-5 5-5 13 0 18', more: 'M5 12h.01 M12 12h.01 M19 12h.01',
}
const Icon = ({ name }: { name: string }) => <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" strokeWidth={name === 'more' ? 3.5 : 1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={SHAPES[name]} /></svg>

type Props = { index: ReturnType<typeof useLoad<Index>>; rows: Record<string, Row>; mine: Mine; change: (m: Mine) => void; shown: string }

function Item({ to, on, title, sub, spark, value, side, tone }: { to: string; on: boolean; title: string; sub: string; spark?: number[]; value?: string; side?: string; tone?: string }) {
  return (
    <a className="item" href={`#/${to}`} aria-current={on ? 'true' : undefined}>
      <span className="who"><b>{title}</b><small>{sub}</small></span>
      {spark && <Spark data={spark} width={64} height={26} />}
      {value !== undefined && <span className="what"><b>{value}</b><small className={tone}>{side}</small></span>}
    </a>
  )
}
const Group = ({ title, children }: { title: string; children: ReactNode }) => <section className="group"><h2>{title}</h2>{children}</section>
const Search = ({ value, set, label }: { value: string; set: (v: string) => void; label: string }) => <input className="search" type="search" placeholder={label} aria-label={label} value={value} onChange={(e) => set(e.target.value)} autoCapitalize="off" autoCorrect="off" spellCheck={false} />

/** Rates and indices on a scale move in points, prices in percent. */
const move = (r: Row) => (r.pct !== null ? format(r.pct, 'chgpct') : r.chg !== null ? `${format(r.chg, 'chg')} pts` : '–')

function Markets({ index, rows, mine, shown }: Props) {
  const [q, setQ] = useState('')
  const { prices, state } = useFeed()
  const hit = (...words: string[]) => words.some((w) => w.toLowerCase().includes(q.trim().toLowerCase()))
  const coin = (c: string) => { const p = prices[c], pct = p.open ? p.last / p.open - 1 : null; return <Item key={c} to={`markets/${c}`} on={shown === c} title={c} sub={COINS[c]} value={format(p.last, 'num')} side={format(pct, 'chgpct')} tone={direction(pct)} /> }
  const line = (r: Row) => <Item key={r.symbol} to={`markets/${r.symbol}`} on={shown === r.symbol} title={r.symbol} sub={r.name} spark={r.spark} value={format(r.last, 'num')} side={move(r)} tone={direction(r.chg)} />
  const coins = Object.keys(COINS).filter((c) => prices[c] && hit(c, COINS[c]))
  const starred = mine.watch.filter((s) => prices[s] || rows[s])
  const found = q.trim() ? (index.data?.companies ?? []).filter((c) => hit(c.symbol, c.name)).slice(0, 8) : []
  const groups = (index.data?.board ?? []).map((b) => ({ title: b.title!, rows: (b.rows as Row[]).filter((r) => hit(r.symbol, r.name)) })).filter((g) => g.rows.length)
  return (
    <>
      <Search value={q} set={setQ} label="Search markets and companies" />
      {!q && starred.length > 0 && <Group title="Watchlist">{starred.map((s) => (prices[s] ? coin(s) : line(rows[s])))}</Group>}
      {coins.length > 0 ? <Group title="Crypto, 24 hours">{coins.map(coin)}</Group> : !q && <p className="state muted">{state === 'failed' ? 'Coinbase cannot be reached, so there are no crypto prices. Trying again.' : 'Loading crypto prices'}</p>}
      {groups.map((g) => <Group key={g.title} title={g.title}>{g.rows.map(line)}</Group>)}
      {found.length > 0 && <Group title="Companies">{found.map((c) => <Item key={c.symbol} to={`companies/${c.symbol}`} on={false} title={c.symbol} sub={c.name} />)}</Group>}
      {q && !coins.length && !groups.length && !found.length && <p className="state muted">Nothing matches “{q}”.</p>}
      {!index.data && <State error={index.error} retry={index.retry} />}
    </>
  )
}

const Star = ({ id, mine, change }: { id: string } & Pick<Props, 'mine' | 'change'>) => {
  const on = mine.watch.includes(id)
  return <button className="star" aria-pressed={on} aria-label={on ? `Remove ${id} from the watchlist` : `Add ${id} to the watchlist`} onClick={() => change({ ...mine, watch: on ? mine.watch.filter((w) => w !== id) : [...mine.watch, id] })}>{on ? '★' : '☆'}</button>
}
function Chips<T extends string>({ all, value, set }: { all: readonly T[]; value: T; set: (v: T) => void }) {
  return <div className="chips" role="group" aria-label="Period">{all.map((r) => <button key={r} aria-pressed={r === value} onClick={() => set(r)}>{r}</button>)}</div>
}
const Draw = ({ blocks }: { blocks: Block[] }) => <Suspense fallback={<p className="state muted">Loading</p>}><div className="blocks"><Blocks blocks={blocks} live={[]} run={none} reload={none} /></div></Suspense>

function Coin({ coin, mine, change }: { coin: string } & Props) {
  const p = useFeed().prices[coin]
  const [range, setRange] = useState<Range>('1M')
  const c = useLoad(`${coin} ${range}`, () => candles(coin, range))
  const pct = p?.open ? p.last / p.open - 1 : null
  // A chart is rebuilt when its block changes, so the block must not change with every price.
  const blocks = useMemo<Block[]>(() => (c.data ? [{ type: 'chart', title: `${coin} in US dollars`, height: 300, intraday: RANGES[range][1] < 86400, series: [{ name: coin, kind: 'candles', data: c.data }] }] : []), [c.data]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <>
      <Head title={COINS[coin]} code={coin} star={<Star id={coin} mine={mine} change={change} />} value={p && format(p.last, 'num')} unit="USD" side={p && `${format(pct, 'chgpct')} in 24 hours`} tone={direction(pct)} />
      <Chips all={Object.keys(RANGES) as Range[]} value={range} set={setRange} />
      {c.data ? (c.data.length ? <Draw blocks={blocks} /> : <p className="state muted">Coinbase has no prices for this period.</p>) : <div className="hold"><State error={c.error} retry={c.retry} /></div>}
      {p && <Draw blocks={[{ type: 'kv', title: 'Last 24 hours', cols: 2, items: [{ k: 'High', v: p.high, fmt: 'num' }, { k: 'Low', v: p.low, fmt: 'num' }, { k: 'Open', v: p.open, fmt: 'num' }, { k: `Volume, ${coin}`, v: p.volume, fmt: 'big' }] }]} />}
      <p className="source">Coinbase Exchange, read directly by your device{p && `, ${stamp(p.at)}`}. One exchange’s own prices and volume, for personal use.</p>
      <a className="button" href="#/portfolio">Add to portfolio</a>
    </>
  )
}
function Head({ title, code, star, value, unit, side, tone }: { title: string; code: string; star?: ReactNode; value?: string; unit?: string; side?: string; tone?: string }) {
  return <div className="head"><div className="name"><h1>{title}</h1><span>{code}</span>{star}</div>{value && <p className="price"><b>{value}</b> <span>{unit}</span></p>}{side && <p className={tone}>{side}</p>}</div>
}

const SPANS = { '3M': 92, '1Y': 366, '5Y': 1900 }
function Series({ symbol, row, index, mine, change }: { symbol: string; row?: Row } & Props) {
  const v = useLoad(`GP.${symbol}`, () => view(`GP.${symbol}`))
  const [span, setSpan] = useState<keyof typeof SPANS>('1Y')
  const blocks = useMemo(() => v.data?.blocks.map((b) => (b.type === 'chart' ? within(b, SPANS[span]) : b)), [v.data, span])
  if (!row) return index.data ? <p className="state muted">{symbol} is not in the last nightly update.</p> : <State error={index.error} retry={index.retry} />
  return (
    <>
      <Head title={row.name} code={symbol} star={<Star id={symbol} mine={mine} change={change} />} value={format(row.last, 'num')} unit={row.unit} side={`${move(row)} since the reading before`} tone={direction(row.chg)} />
      <Chips all={Object.keys(SPANS) as (keyof typeof SPANS)[]} value={span} set={setSpan} />
      {blocks ? <Draw blocks={blocks} /> : <div className="hold"><State error={v.error} retry={v.retry} /></div>}
      <Draw blocks={[{ type: 'kv', title: 'Change', cols: 2, items: [{ k: 'Latest reading', v: row.date, fmt: 'date' }, { k: '1 week', v: row.w, fmt: 'chgpct' }, { k: '1 month', v: row.m, fmt: 'chgpct' }, { k: 'This year', v: row.ytd, fmt: 'chgpct' }] }]} />
      {v.data && <Notes v={v.data} />}
    </>
  )
}

/** Warnings and sources of a finished view. */
function Notes({ v }: { v: ViewData }) {
  const sources = [...new Map(v.provenance.map((p) => [p.provider + p.dataset, p])).values()]
  return (
    <div className="notes">
      {v.warnings.length > 0 && <ul>{v.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
      <details><summary>Sources</summary>{sources.map((p: Prov) => (
        <p key={p.provider + p.dataset}><a href={p.url} target="_blank" rel="noopener noreferrer">{p.name}: {p.dataset}</a><br />{p.observed_at && `Latest reading ${day(p.observed_at)}. `}Licence: {p.licence}.{p.attribution && ` ${p.attribution}.`}{p.note && ` ${p.note}.`}</p>))}
        <p>Calculated {stamp(v.generatedAt)}.</p></details>
    </div>
  )
}
function Page({ name }: { name: string }) {
  const v = useLoad(name, () => view(name))
  const title = name.startsWith('ECO.') ? country(name.slice(4)) : PAGES[name]?.[0] ?? name
  return <><Head title={title} code={name.startsWith('ECO.') ? 'Economy' : 'United States'} />{v.data ? <><Draw blocks={v.data.blocks} /><Notes v={v.data} /></> : <State error={v.error} retry={v.retry} />}</>
}
function Economy({ index, shown }: Props) {
  if (!index.data) return <State error={index.error} retry={index.retry} />
  const pages = index.data.pages
  return (
    <>
      <Group title="Rates and markets">{pages.filter((p) => PAGES[p]).map((p) => <Item key={p} to={`economy/${p}`} on={shown === p} title={PAGES[p][0]} sub={PAGES[p][1]} />)}</Group>
      <Group title="Countries">{pages.filter((p) => p.startsWith('ECO.')).map((p) => <Item key={p} to={`economy/${p}`} on={shown === p} title={country(p.slice(4))} sub="Growth, prices, jobs, debt and trade" />)}</Group>
    </>
  )
}

const SORTS = { name: ['Name', 'text'], revenue: ['Revenue', 'big'], growth: ['Revenue growth', 'chgpct'], margin: ['Operating margin', 'pct'], roic: ['Return on capital', 'pct'], fscore: ['F-score, 0 to 9', 'int'] } as const
function Companies({ index, shown }: Props) {
  const [q, setQ] = useState('')
  const [sector, setSector] = useState('')
  const [sort, setSort] = useState<keyof typeof SORTS>('revenue')
  const [limit, setLimit] = useState(60)
  const all = index.data?.companies
  const found = useMemo(() => (all ?? []).filter((c) => (!sector || c.sector === sector) && (c.symbol + ' ' + c.name).toLowerCase().includes(q.trim().toLowerCase()))
    .sort((a, b) => (sort === 'name' ? a.name.localeCompare(b.name) : (b[sort] ?? -Infinity) - (a[sort] ?? -Infinity) || a.name.localeCompare(b.name))), [all, q, sector, sort])
  if (!all) return <State error={index.error} retry={index.retry} />
  const key = sort === 'name' ? 'revenue' : sort
  return (
    <>
      <Search value={q} set={setQ} label="Search companies" />
      <div className="filters">
        <select aria-label="Sector" value={sector} onChange={(e) => setSector(e.target.value)}><option value="">All sectors</option>{[...new Set(all.map((c) => c.sector))].sort().map((s) => <option key={s}>{s}</option>)}</select>
        <select aria-label="Sort by" value={sort} onChange={(e) => setSort(e.target.value as typeof sort)}>{Object.entries(SORTS).map(([k, [n]]) => <option key={k} value={k}>{n}</option>)}</select>
      </div>
      <Group title={`${found.length} of ${all.length}. Showing ${SORTS[key][0].toLowerCase()}`}>
        {found.slice(0, limit).map((c) => <Item key={c.symbol} to={`companies/${c.symbol}`} on={shown === c.symbol} title={c.name} sub={`${c.symbol} · ${c.sector}`} value={format(c[key], SORTS[key][1])} side={c.fy ? `year to ${day(c.fy)}` : ''} />)}
      </Group>
      {found.length > limit && <button className="button" onClick={() => setLimit(limit + 100)}>Show more</button>}
      {!all.length && <p className="state muted">Company accounts were not in the last nightly update.</p>}
    </>
  )
}
function CompanyPage({ c, symbol, ready }: { c?: Company; symbol: string; ready: boolean }) {
  const [part, setPart] = useState<'Accounts' | 'Dividends'>('Accounts')
  const name = `${part === 'Accounts' ? 'FA' : 'DVD'}.${symbol}`
  const v = useLoad(name, () => view(name))
  const blocks = useMemo(() => v.data?.blocks.map(newestFirst), [v.data])
  if (!c && ready) return <p className="state muted">{symbol} is not in the last nightly update.</p>
  return (
    <>
      <Head title={c?.name ?? symbol} code={symbol} side={c?.sector} tone="muted" />
      <Chips all={['Accounts', 'Dividends'] as const} value={part} set={setPart} />
      {blocks ? <><Draw blocks={blocks} /><Notes v={v.data!} /></> : <State error={v.error} retry={v.retry} />}
      <p className="source">From the company’s filings with the US Securities and Exchange Commission. There are no share prices here, because no free source allows them to be republished.</p>
    </>
  )
}

function Portfolio({ rows, mine, change }: Props) {
  const { prices } = useFeed()
  const [asset, setAsset] = useState('BTC')
  const [qty, setQty] = useState('')
  const [cost, setCost] = useState('')
  const { lines, total, profit, day: today, unpriced } = appraise(mine, prices, rows)
  const read = (s: string) => Number(s.trim().replace(/,(?=\d{3}(\D|$))/g, '').replace(',', '.'))
  const n = read(qty), paid = cost.trim() && !CASH.includes(asset) ? read(cost) : null
  const good = qty.trim() !== '' && Number.isFinite(n) && n > 0 && (paid === null || (Number.isFinite(paid) && paid >= 0))
  const cash = (v: number | null, f: string) => (v === null ? '–' : `${format(v, f)} ${mine.currency}`)
  return (
    <div className="column">
      <div className="head">
        <div className="name"><h1>Portfolio</h1><select aria-label="Show values in" value={mine.currency} onChange={(e) => change({ ...mine, currency: e.target.value })}>{CASH.map((c) => <option key={c}>{c}</option>)}</select></div>
        {lines.length > 0 && <><p className="price"><b>{total === null ? '–' : format(total, 'num2')}</b> <span>{mine.currency}</span></p>
          <p><span className={direction(today)}>{cash(today, 'chg2')}</span> <span className="muted">in 24 hours</span></p>{profit !== null && <p><span className={direction(profit)}>{cash(profit, 'chg2')}</span> <span className="muted">since you bought</span></p>}</>}
      </div>
      {unpriced.length > 0 && <p className="notice">No price right now for {unpriced.join(', ')}, so the total leaves it out.</p>}
      {lines.map((l, i) => (
        <div className="item" key={i}>
          <span className="who"><b>{l.asset}</b><small>{format(l.qty, 'text')}{l.cost !== null && ` at ${format(l.cost, 'num')} USD`}</small></span>
          <span className="what"><b>{l.value === null ? 'No price' : format(l.value, 'num2')}</b><small>{total && l.value !== null ? `${format(l.value / total, 'pct1')} of total` : ''} {l.profit !== null && <span className={direction(l.profit)}>{format(l.profit, 'chg2')}</span>}</small></span>
          <button className="star" aria-label={`Remove ${l.asset}`} onClick={() => confirm(`Remove ${format(l.qty, 'text')} ${l.asset} from your portfolio?`) && change({ ...mine, holdings: mine.holdings.filter((_, k) => k !== i) })}>×</button>
        </div>))}
      <form className="form" onSubmit={(e) => { e.preventDefault(); if (good) { change({ ...mine, holdings: [...mine.holdings, { asset, qty: n, cost: paid }] }); setQty(''); setCost('') } }}>
        <h2>Add a holding</h2>
        <label>What<select value={asset} onChange={(e) => setAsset(e.target.value)}><optgroup label="Crypto">{Object.keys(COINS).filter((c) => prices[c]).map((c) => <option key={c} value={c}>{c} {COINS[c]}</option>)}</optgroup><optgroup label="Cash">{CASH.map((c) => <option key={c}>{c}</option>)}</optgroup></select></label>
        <label>Amount<input inputMode="decimal" value={qty} onChange={(e) => setQty(e.target.value)} placeholder="0.5" /></label>
        {!CASH.includes(asset) && <label>Price paid for one, in USD (optional)<input inputMode="decimal" value={cost} onChange={(e) => setCost(e.target.value)} /></label>}
        <button className="button main" disabled={!good}>Add</button>
      </form>
      <p className="source">Your holdings stay in this browser. Crypto is valued at Coinbase’s latest price, and currencies at the last daily rate. This is information, not financial advice.</p>
    </div>
  )
}

function More({ index, change, mine }: Props) {
  const file = useRef<HTMLInputElement>(null)
  return (
    <div className="column prose-page">
      <h1>More</h1>
      <h2>Your data</h2>
      <p>Your watchlist and portfolio are kept only in this browser. Nobody else can see them. Keep a backup, because Safari can delete a website’s data after seven days without a visit.</p>
      <p className="buttons">
        <button className="button" onClick={() => download(`aperture-light-${new Date().toISOString().slice(0, 10)}.json`, JSON.stringify(mine), 'application/json')}>Save a backup</button>
        <button className="button" onClick={() => file.current!.click()}>Restore a backup</button>
        <button className="button" onClick={() => { if (confirm('Erase your watchlist and portfolio from this browser? This cannot be undone.')) { clear(); location.reload() } }}>Erase my data</button>
      </p>
      <input ref={file} type="file" accept=".json,application/json" hidden aria-label="Backup file" onChange={async (e) => {
        const f = e.target.files?.[0]
        e.target.value = ''
        if (!f) return
        try { const m = parse(await f.text()); if (confirm('Replace the watchlist and portfolio in this browser with this backup?')) change(m) } catch { alert('This is not an Aperture Light backup. Nothing was changed.') }
      }} />
      <h2>Put it on your Home Screen</h2>
      <p>On an iPhone or iPad, tap Share in Safari, then Add to Home Screen. On Android, open the browser menu and choose Install or Add to Home screen. It then opens like an app. The app may start with empty data, so save a backup first and restore it there.</p>
      <h2>Full version</h2>
      <p>The full terminal adds many more tools, including models, options, news, alerts and research notes. It needs about 400 MB of memory and a 70 MB download, so it suits a computer. Its data is separate from the data here.</p>
      <a className="button" href="../?full">Open the full version</a>
      <h2>About the numbers</h2>
      <p>Crypto prices come live from Coinbase to your device. Everything else is calculated once a night by the full terminal’s own engine{index.data && `, last on ${stamp(index.data.generatedAt)}`}, and each page shows the date of its latest reading. A missing value is shown as a dash and never filled in. Nothing here is financial advice.</p>
      <button className="button" onClick={() => { forget(); location.reload() }}>Check for new figures</button>
      <h2>Sources</h2>
      <ul>{index.data?.sources.map((s) => <li key={s.id}><a href={s.url} target="_blank" rel="noopener noreferrer">{s.name}</a>: {s.licence}{s.attribution && `. ${s.attribution}`}</li>)}<li><a href="https://www.coinbase.com/legal/market_data" target="_blank" rel="noopener noreferrer">Coinbase Exchange</a>: read directly by your device, for personal use</li></ul>
    </div>
  )
}
