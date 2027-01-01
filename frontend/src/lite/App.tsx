/** The light edition: one list and one detail at a time on a phone, side by side on a tablet. */
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type ReactNode } from 'react'
import { Spark } from '../blocks/Table'
import { country, day, direction, download, format, stamp } from '../format'
import { directory, suggest } from './command'
import { Compare } from './Compare'
import { candles, closes, COINS, forget, newestFirst, RANGES, start, view, type Company, type Index, type Range, type Row } from './data'
import { CompanyMap, EconomyMap, Home } from './Overview'
import { Chips, Draw, LARGE, Notes, PAGES, State, Strip, useFeed, useLoad, useMedia, WIDE } from './parts'
import { Risk } from './Risk'
import { appraise, CASH, clear, load, parse, save, type Mine } from './store'
import { Study } from './Study'

const TABS = [['home', 'Today'], ['markets', 'Markets'], ['portfolio', 'Portfolio'], ['companies', 'Companies'], ['economy', 'Economy'], ['more', 'More']] as const
const HEADS: Record<string, [string, string]> = { home: ['HOME', 'Today at a Glance'], markets: ['MKT', 'Global Market Monitor'], portfolio: ['PORT', 'Portfolio'], companies: ['EQS', 'Company Screener'], economy: ['ECO', 'Economies and Rates'], compare: ['COMP', 'Compare Securities'], more: ['HELP', 'More'] }

function useRoute(): [string, string, string] {
  const hash = useSyncExternalStore((f) => { addEventListener('hashchange', f); return () => removeEventListener('hashchange', f) }, () => location.hash)
  const [, tab = '', item = '', part = ''] = hash.split('/')
  return [Object.hasOwn(HEADS, tab) ? tab : 'home', decodeURIComponent(item), part]
}
export function App() {
  const [tab, item, part] = useRoute()
  const wide = useMedia(WIDE), large = useMedia(LARGE)
  const index = useLoad<Index>('index', () => view<Index>('index'))
  const [{ mine, problem }, setMine] = useState(load)
  const [notice, setNotice] = useState(problem)
  const change = useCallback((m: Mine) => {
    try { save(m); setNotice('') } catch { setNotice('This browser did not save your change. It may be in private mode or out of space.') }
    setMine({ mine: m, problem: '' })
  }, [])
  useEffect(start, [])
  const rows = useMemo(() => Object.fromEntries((index.data?.board ?? []).flatMap((b) => b.rows as Row[]).map((r) => [r.symbol, r])), [index.data])
    const shown = item || (wide && tab === 'markets' ? 'BTC' : '')
  const old = index.data ? Math.floor((Date.now() - Date.parse(index.data.generatedAt)) / 864e5) : 0
  const props = { index, rows, mine, change, shown }
  const list = tab === 'home' ? <Home index={index} rows={rows} /> : tab === 'compare' ? <Compare rows={rows} item={item} /> : tab === 'markets' ? <Markets {...props} /> : tab === 'companies' ? <Companies {...props} /> : tab === 'economy' ? <Economy {...props} /> : tab === 'portfolio' ? <Portfolio {...props} /> : <More {...props} />
  const [code, title] = HEADS[tab]
  const section = TABS.find(([t]) => t === tab)?.[1] ?? title
  const split = ['markets', 'companies', 'economy'].includes(tab), shows = split && (shown || wide), deep = split && !!item && !wide
  return (
    <>
      <header className="chrome">
        <div className="toolbar">
          {deep ? <a className="back" href={`#/${tab}`} aria-label={`Back to ${section}`}>‹ {code}</a> : <b>APERTURE</b>}
          <span>{split && shown ? shown.replace('ECO.', '') : title}</span><span className="spacer" /><Status /><Clock />
        </div>
        <CommandLine index={index.data} rowsVisible={!deep} />
      </header>
      <main className={tab === 'markets' ? 'desk' : shows ? 'two' : 'one'}>
        <section className="list" key={tab} inert={deep} aria-label={section}>
          <Strip code={code} title={title} level={deep ? 2 : 1}>{tab === 'markets' && <a data-n="98" href="#/compare">98) Compare</a>}</Strip>
          {notice && <p className="notice" role="alert">{notice}</p>}
          {old > 2 && <p className="notice">Daily figures were last updated {old} days ago. Crypto prices are live.</p>}
          {list}
        </section>
        {shows && (
          <section className="detail" key={`detail ${tab} ${shown}`} aria-label={shown || `${section} overview`}>
            {!shown ? <><Strip code={tab === 'companies' ? 'MAP' : 'WMAP'} title={tab === 'companies' ? 'Company Map' : 'World Economic Map'} level={2} />{tab === 'companies' ? <CompanyMap index={index.data} height={520} /> : <EconomyMap index={index.data} ranked />}</> : tab === 'economy' ? <Page name={shown} /> : tab === 'companies' ? <CompanyPage c={index.data?.companies.find((c) => c.symbol === shown)} symbol={shown} part={part === 'DVD' ? 'DVD' : 'FA'} ready={!!index.data} /> : Object.hasOwn(COINS, shown) ? <Coin coin={shown} {...props} /> : <Series row={rows[shown]} symbol={shown} {...props} />}
          </section>
        )}
        {tab === 'markets' && large && <section className="extra" aria-label="US yield curve"><Page name="CRV" /></section>}
      </main>
      <nav className="sections" aria-label="Sections">{TABS.map(([t, name]) => <a key={t} href={`#/${t}`} aria-current={t === tab ? 'page' : undefined}><b>{HEADS[t][0]}</b>{name}</a>)}</nav>
    </>
  )
}

const SECTORS = [['CRYPTO', 'Crypto'], ['CRNCY', 'Currencies'], ['CMDTY', 'Commodities'], ['INDEX', 'Shares and volatility'], ['GOVT', 'Interest rates'], ['ECON', 'US economy'], ['EQUITY', '']]
/** Shows one sector of the market monitor. Shares have their own screen. */
function jump(group: string) {
  location.hash = group ? '#/markets' : '#/companies'
  if (group) setTimeout(() => document.querySelector(`[data-group="${group}"]`)?.scrollIntoView(), 60)
}

function CommandLine({ index, rowsVisible }: { index?: Index; rowsVisible: boolean }) {
  const [text, setText] = useState('')
  const [pick, setPick] = useState(-1)
  const [open, setOpen] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const all = useMemo(() => directory(index), [index])
  const typed = /^\d{1,3}$/.test(text.trim()) ? text.trim() : ''
  // Numbers printed on the screen: first those of the title bar, then those beside the rows.
  const target = typed ? document.querySelector<HTMLElement>(`.detail [data-n="${typed}"], .list:not([inert]) [data-n="${typed}"]`) ?? (rowsVisible ? document.querySelectorAll<HTMLElement>('.list a.row')[Number(typed) - 1] : undefined) : undefined
  const found = target ? [{ text: typed, detail: target.getAttribute('aria-label') ?? target.textContent!.replace(/^\d+\) /, ''), tag: 'Number', to: '' }] : suggest(text, all)
  const go = (e = found[Math.max(pick, 0)]) => {
    if (!e) return text.trim() ? setOpen(true) : input.current!.focus()
    if (target) target.click()
    else location.hash = `#/${e.to}`
    setText(''); setPick(-1); setOpen(false)
    input.current!.blur()
  }
  return (
    <form className="cmd" onSubmit={(e) => { e.preventDefault(); go() }}>
      <input ref={input} value={text} aria-label="Command line" role="combobox" aria-expanded={open && !!text.trim()} aria-controls="matches" aria-activedescendant={pick >= 0 ? `match-${pick}` : undefined} placeholder="Enter a security or function" enterKeyHint="go" autoComplete="off" autoCapitalize="characters" autoCorrect="off" spellCheck={false}
        onChange={(e) => { setText(e.target.value); setPick(-1); setOpen(true) }} onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)}
        onKeyDown={(e) => {
          if (e.key === 'Escape') { setText(''); setPick(-1) }
          if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); setPick(Math.max(-1, Math.min(found.length - 1, pick + (e.key === 'ArrowDown' ? 1 : -1)))) }
        }} />
      <button className="go">GO</button>
      {open && text.trim() && (
        <ul className="suggest" id="matches" role="listbox">
          {found.map((e, i) => <li key={e.tag + e.text} id={`match-${i}`} role="option" aria-selected={i === Math.max(pick, 0)} onMouseDown={(ev) => { ev.preventDefault(); go(e) }}><b>{e.text}</b><span>{e.detail}</span><i>{e.tag}</i></li>)}
          {!found.length && <li role="option" aria-selected={false} className="muted">Nothing matches “{text.trim()}”.</li>}
        </ul>
      )}
    </form>
  )
}

function Clock() {
  const [now, set] = useState(() => new Date())
  useEffect(() => { const t = setInterval(() => set(new Date()), 1000); return () => clearInterval(t) }, [])
  return <time title="Coordinated Universal Time">{now.toISOString().slice(11, 19)}</time>
}

function Status() {
  const { state } = useFeed()
  const text = { loading: 'Connecting', live: 'Live', delayed: 'Connecting', paused: 'Paused', failed: 'No live prices' }[state]
  return <span className={`stream ${state === 'live' ? 'streaming' : state === 'failed' ? 'offline' : 'connecting'}`} title="Crypto prices from Coinbase"><i />{text}</span>
}
type Props = { index: ReturnType<typeof useLoad<Index>>; rows: Record<string, Row>; mine: Mine; change: (m: Mine) => void; shown: string }

type Line = { to: string; on: boolean; title: string; sub: string; spark?: number[]; value?: string; net?: string; side?: string; tone?: string; live?: boolean }
function Item({ to, on, title, sub, spark, value, net, side, tone, live }: Line) {
  return (
    <a className="row" href={`#/${to}`} aria-current={on ? 'true' : undefined} aria-label={[title, sub, value, side].filter(Boolean).join(' ')}>
      <span className="who"><b>{title}</b> <small>{sub}</small></span>
      {spark && <Spark data={spark} width={52} height={16} />}
      {value !== undefined && <span className="last"><span key={live ? value : ''} className={live ? 'flash' : ''}>{value}</span></span>}
      {net !== undefined && <span className={`net ${tone}`}>{net}</span>}
      {side !== undefined && <span className={`side ${tone ?? ''}`}>{side}</span>}
    </a>
  )
}
const Group = ({ title, id, heads = [], children }: { title: string; id?: string; heads?: string[]; children: ReactNode }) => <section className="group" data-group={id}><h2><span>{title}</span>{heads.map((h, i) => <i key={h} className={['last', 'net', 'side'][heads.length === 2 && i ? 2 : i]}>{h}</i>)}</h2>{children}</section>
const PRICES = ['Last', 'Net Chg', '%Chg']

/** Rates and indices on a scale move in points, prices in percent. */
const move = (r: Row) => (r.pct !== null ? format(r.pct, 'chgpct') : r.chg !== null ? format(r.chg, 'chg') : '–')

function Markets({ index, rows, mine, shown }: Props) {
  const { prices, state } = useFeed()
  const coin = (c: string) => { const p = prices[c], pct = p.open ? p.last / p.open - 1 : null; return <Item key={c} to={`markets/${c}`} on={shown === c} title={c} sub={COINS[c]} value={format(p.last, 'num')} net={p.open ? format(p.last - p.open, 'chg') : '–'} side={format(pct, 'chgpct')} tone={direction(pct)} live={state === 'live'} /> }
  const line = (r: Row) => <Item key={r.symbol} to={`markets/${r.symbol}`} on={shown === r.symbol} title={r.symbol} sub={r.name} spark={r.spark} value={format(r.last, 'num')} net={format(r.chg, 'chg')} side={move(r)} tone={direction(r.chg)} />
  const coins = Object.keys(COINS).filter((c) => prices[c])
  const starred = mine.watch.filter((s) => prices[s] || rows[s])
  return (
    <>
      <div className="keys" role="group" aria-label="Market sectors">{SECTORS.map(([key, group]) => <button key={key} onClick={() => jump(group)}>{key}</button>)}</div>
      {starred.length > 0 && <Group title="Watchlist" heads={PRICES}>{starred.map((s) => (prices[s] ? coin(s) : line(rows[s])))}</Group>}
      {coins.length > 0 ? <Group title="Crypto, 24 hours" id="Crypto" heads={PRICES}>{coins.map(coin)}</Group> : <p className="state muted">{state === 'failed' ? 'Coinbase cannot be reached, so there are no crypto prices. Trying again.' : 'Loading crypto prices'}</p>}
      {index.data?.board.map((g) => <Group key={g.title} title={g.title!} id={g.title} heads={PRICES}>{(g.rows as Row[]).map(line)}</Group>)}
      {!index.data && <State error={index.error} retry={index.retry} />}
    </>
  )
}

const Watch = ({ id, mine, change }: { id: string } & Pick<Props, 'mine' | 'change'>) => {
  const on = mine.watch.includes(id)
  return <button data-n="95" aria-pressed={on} onClick={() => change({ ...mine, watch: on ? mine.watch.filter((w) => w !== id) : [...mine.watch, id] })}>95) {on ? 'Unwatch' : 'Watch'}</button>
}
function Coin({ coin, mine, change }: { coin: string } & Props) {
  const p = useFeed().prices[coin]
  const [range, setRange] = useState<Range>('1M')
  const [bars, setBars] = useState(false)
  const c = useLoad(`${coin} ${range}`, () => candles(coin, range))
  const pct = p?.open ? p.last / p.open - 1 : null
  return (
    <>
      {p && <Ticket name={COINS[coin]} id={`${coin} USD`} last={p.last} net={p.open ? p.last - p.open : null} side={`${format(pct, 'chgpct')} in 24 hours`} facts={[['At', stamp(p.at).slice(-9)], ['Vol', format(p.volume, 'big')], ['Op', format(p.open, 'num')], ['Hi', format(p.high, 'num')], ['Lo', format(p.low, 'num')]]} />}
      <Strip code="GP" title={bars ? 'Candle Chart' : 'Line Chart'} level={2}>
        <Watch id={coin} mine={mine} change={change} />
        <button data-n="96" onClick={() => setBars(!bars)}>96) {bars ? 'Line' : 'Candles'}</button>
        <a data-n="97" href={`#/compare/${coin},${coin === 'BTC' ? 'ETH' : 'BTC'}`}>97) Compare</a>
      </Strip>
      <Chips all={Object.keys(RANGES) as Range[]} value={range} set={setRange} />
      {c.data ? (c.data.length ? <Study name={coin} title={`${coin} in US dollars`} data={c.data} candles={bars} intraday={RANGES[range][1] < 86400} /> : <p className="state muted">Coinbase has no prices for this period.</p>) : <div className="hold"><State error={c.error} retry={c.retry} /></div>}
      <p className="source">Coinbase Exchange, read directly by your device{p && `, ${stamp(p.at)}`}. One exchange’s own prices and volume, for personal use.</p>
    </>
  )
}
/** The security line: code, price, change, then the smaller facts. */
function Ticket({ id, name, last, net, side, facts }: { id: string; name: string; last: number; net: number | null; side: string; facts: [string, string][] }) {
  return (
    <div className="ticket">
      <h1>{name}</h1>
      <p><b>{id}</b> <strong className={direction(net)}>{net ? (net > 0 ? '↑' : '↓') : ''}{format(last, 'num')}</strong> <span className={direction(net)}>{format(net, 'chg')} {side}</span></p>
      <dl>{facts.filter(([, v]) => v).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
    </div>
  )
}

const SPANS = { '3M': 92, '1Y': 366, '5Y': 1900 }
function Series({ symbol, row, index, mine, change }: { symbol: string; row?: Row } & Props) {
  const v = useLoad(`GP.${symbol}`, () => view(`GP.${symbol}`))
  const [span, setSpan] = useState<keyof typeof SPANS>('1Y')
  const { data, before } = useMemo(() => {
    const all = closes(v.data?.blocks ?? []), end = all[all.length - 1]?.[0] ?? 0, cut = all.findIndex((d) => d[0] >= end - SPANS[span] * 86400)
    return { data: all.slice(Math.max(cut, 0)), before: all.slice(0, Math.max(cut, 0)) }
  }, [v.data, span])
  if (!row) return index.data ? <><Strip code="GP" title={symbol} /><p className="state muted">{symbol} is not in the last nightly update.</p></> : <State error={index.error} retry={index.retry} />
  return (
    <>
      <Ticket name={row.name} id={symbol} last={row.last} net={row.chg} side={row.pct !== null ? format(row.pct, 'chgpct') : 'points'} facts={[['On', day(row.date)], ['1W', format(row.w, 'chgpct')], ['1M', format(row.m, 'chgpct')], ['YTD', format(row.ytd, 'chgpct')], ['Unit', row.unit]]} />
      <Strip code="GP" title="Line Chart" level={2}><Watch id={symbol} mine={mine} change={change} />{row.w !== null && <a data-n="97" href={`#/compare/${symbol},BTC`}>97) Compare</a>}</Strip>
      <Chips all={Object.keys(SPANS) as (keyof typeof SPANS)[]} value={span} set={setSpan} />
      {v.data ? <Study name={symbol} title={`${row.name}, latest ${day(row.date)}`} data={data} before={before} /> : <div className="hold"><State error={v.error} retry={v.retry} /></div>}
      {v.data && <Notes v={v.data} />}
    </>
  )
}

function Page({ name }: { name: string }) {
  const v = useLoad(name, () => view(name))
  const title = name.startsWith('ECO.') ? country(name.slice(4)) : PAGES[name]?.[0] ?? name
  return <><Strip code={name.split('.')[0]} title={title} />{v.data ? <><Draw blocks={v.data.blocks} /><Notes v={v.data} /></> : <State error={v.error} retry={v.retry} />}</>
}
function Economy({ index, shown }: Props) {
  const wide = useMedia(WIDE)
  if (!index.data) return <State error={index.error} retry={index.retry} />
  const pages = index.data.pages
  return (
    <>
      {!wide && <EconomyMap index={index.data} ranked />}
      <Group title="Rates and markets">{pages.filter((p) => PAGES[p]).map((p) => <Item key={p} to={`economy/${p}`} on={shown === p} title={PAGES[p][0]} sub={PAGES[p][1]} />)}</Group>
      <Group title="Countries: growth, prices, jobs, debt and trade">{pages.filter((p) => p.startsWith('ECO.')).map((p) => <Item key={p} to={`economy/${p}`} on={shown === p} title={country(p.slice(4))} sub={p.slice(4)} />)}</Group>
    </>
  )
}

const SORTS = { name: ['Name', 'text'], revenue: ['Revenue', 'big'], growth: ['Growth', 'chgpct'], margin: ['Op margin', 'pct'], roic: ['ROIC', 'pct'], fscore: ['F-score', 'int'] } as const
function Companies({ index, shown }: Props) {
  const wide = useMedia(WIDE)
  const [sector, setSector] = useState('')
  const [sort, setSort] = useState<keyof typeof SORTS>('revenue')
  const [limit, setLimit] = useState(60)
  const all = index.data?.companies
  const found = useMemo(() => (all ?? []).filter((c) => !sector || c.sector === sector)
    .sort((a, b) => (sort === 'name' ? a.name.localeCompare(b.name) : (b[sort] ?? -Infinity) - (a[sort] ?? -Infinity) || a.name.localeCompare(b.name))), [all, sector, sort])
  if (!all) return <State error={index.error} retry={index.retry} />
  const key = sort === 'name' ? 'revenue' : sort
  return (
    <>
      <div className="filters">
        <label>Sector<select value={sector} onChange={(e) => setSector(e.target.value)}><option value="">All</option>{[...new Set(all.map((c) => c.sector))].sort().map((s) => <option key={s}>{s}</option>)}</select></label>
        <label>Sort by<select value={sort} onChange={(e) => setSort(e.target.value as typeof sort)}>{Object.entries(SORTS).map(([k, [n]]) => <option key={k} value={k}>{n}</option>)}</select></label>
      </div>
      {!wide && <CompanyMap index={index.data} sector={sector} height={300} />}
      <Group title={`${found.length} of ${all.length} companies`} heads={[SORTS[key][0], 'Year to']}>
        {found.slice(0, limit).map((c) => <Item key={c.symbol} to={`companies/${c.symbol}`} on={shown === c.symbol} title={c.symbol} sub={c.name} value={format(c[key], SORTS[key][1])} side={c.fy ? day(c.fy).slice(3) : '–'} tone="muted" />)}
      </Group>
      {found.length > limit && <button className="button" onClick={() => setLimit(limit + 100)}>Show more</button>}
      {!all.length && <p className="state muted">Company accounts were not in the last nightly update.</p>}
    </>
  )
}
function CompanyPage({ c, symbol, part, ready }: { c?: Company; symbol: string; part: 'FA' | 'DVD'; ready: boolean }) {
  const name = `${part}.${symbol}`
  const v = useLoad(name, () => view(name))
  const blocks = useMemo(() => v.data?.blocks.map(newestFirst), [v.data])
  if (!c && ready) return <><Strip code={part} title={symbol} /><p className="state muted">{symbol} is not in the last nightly update.</p></>
  return (
    <>
      <div className="ticket"><h1>{c?.name ?? symbol}</h1><p><b>{symbol} US</b> <span>{c?.sector}</span></p>
        {c && <dl>{([['Rev', c.revenue, 'big'], ['Growth', c.growth, 'chgpct'], ['Op mgn', c.margin, 'pct'], ['ROIC', c.roic, 'pct'], ['F-score', c.fscore, 'int']] as const).map(([k, x, f]) => <div key={k}><dt>{k}</dt><dd>{format(x, f)}</dd></div>)}</dl>}</div>
      <Strip code={part} title={part === 'FA' ? 'Financial Analysis' : 'Dividends'} level={2}>
        {([['FA', '91', 'Accounts'], ['DVD', '92', 'Dividends']] as const).map(([k, n, name]) => <a key={k} data-n={n} href={`#/companies/${encodeURIComponent(symbol)}/${k}`} aria-current={k === part ? 'page' : undefined}>{n}) {name}</a>)}
      </Strip>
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
  return (
    <div className="column">
      <div className="ticket total">
        <label>Values in <select value={mine.currency} onChange={(e) => change({ ...mine, currency: e.target.value })}>{CASH.map((c) => <option key={c}>{c}</option>)}</select></label>
        <p><b>Total Mkt Val</b> <strong>{lines.length ? format(total, 'num2') : '–'}</strong> </p>
        <dl><div><dt>24h P&amp;L</dt><dd className={direction(today)}>{format(today, 'chg2')}</dd></div><div><dt>Total P&amp;L</dt><dd className={direction(profit)}>{format(profit, 'chg2')}</dd></div><div><dt>Positions</dt><dd>{lines.length}</dd></div></dl>
      </div>
      {unpriced.length > 0 && <p className="notice">No price right now for {unpriced.join(', ')}, so the total leaves it out.</p>}
      <div className="scroll positions"><table>
        <thead><tr><th>Security</th><th className="num">Position</th><th className="num px">Px {mine.currency}</th><th className="num">Mkt Val</th><th className="num">P&amp;L</th><th className="num">% Wgt</th><th><span className="sr">Remove</span></th></tr></thead>
        <tbody>{lines.map((l, i) => (
          <tr key={i} title={l.cost === null ? undefined : `Bought at ${format(l.cost, 'num')} USD`}>
            <td>{l.asset}</td><td className="num">{format(l.qty, 'text')}</td><td className="num px">{format(l.price, 'num')}</td><td className="num">{l.value === null ? 'No price' : format(l.value, 'num2')}</td>
            <td className={`num ${direction(l.profit)}`}>{format(l.profit, 'chg2')}</td><td className="num">{total && l.value !== null ? format((l.value / total) * 100, 'num1') : '–'}</td>
            <td><button aria-label={`Remove ${l.asset}`} onClick={() => confirm(`Remove ${format(l.qty, 'text')} ${l.asset} from your portfolio?`) && change({ ...mine, holdings: mine.holdings.filter((_, k) => k !== i) })}>×</button></td>
          </tr>))}
          {!lines.length && <tr><td colSpan={7} className="muted">No positions yet. Add one below.</td></tr>}</tbody>
      </table></div>
      <form className="form" onSubmit={(e) => { e.preventDefault(); if (good) { change({ ...mine, holdings: [...mine.holdings, { asset, qty: n, cost: paid }] }); setQty(''); setCost('') } }}>
        <h2>Add Position</h2>
        <label>Security<select value={asset} onChange={(e) => setAsset(e.target.value)}><optgroup label="Crypto">{Object.keys(COINS).filter((c) => prices[c]).map((c) => <option key={c} value={c}>{c} {COINS[c]}</option>)}</optgroup><optgroup label="Cash">{CASH.map((c) => <option key={c}>{c}</option>)}</optgroup></select></label>
        <label>Amount<input inputMode="decimal" value={qty} onChange={(e) => setQty(e.target.value)} placeholder="0.5" /></label>
        {!CASH.includes(asset) && <label>Price paid, USD (optional)<input inputMode="decimal" value={cost} onChange={(e) => setCost(e.target.value)} /></label>}
        <button className="button main" disabled={!good}>Add</button>
      </form>
      <Risk lines={lines} rows={rows} currency={mine.currency} />
      <p className="source">Your holdings stay in this browser. Crypto is valued at Coinbase’s latest price, and currencies at the last daily rate. This is information, not financial advice.</p>
    </div>
  )
}

function More({ index, change, mine }: Props) {
  const file = useRef<HTMLInputElement>(null)
  return (
    <div className="column prose-page">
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
