/** Where the light edition gets its numbers: finished views made each night by the real engine, and live crypto prices from Coinbase. */
import type { Block, ViewData } from '../types'

export type Row = { symbol: string; name: string; last: number; chg: number | null; pct: number | null; w: number | null; m: number | null; ytd: number | null; spark: number[]; date: string; src: string; unit: string }
/** One entry per company: a second share class reports the same accounts. */
export const oncePerCompany = <T extends { name: string }>(all: T[]): T[] => {
  const seen = new Set<string>()
  return all.filter((c) => { const n = c.name.replace(/ \(Class \w\)$/, ''); return !seen.has(n) && !!seen.add(n) })
}
export type Company = { symbol: string; name: string; sector: string; revenue?: number | null; growth?: number | null; margin?: number | null; roic?: number | null; fscore?: number | null; fy?: string }
export type Index = { generatedAt: string; board: Block[]; series: string[]; pages: string[]; companies: Company[]; sources: { id: string; name: string; licence: string; url: string; attribution: string }[] }

const kept = new Map<string, Promise<unknown>>()
async function get<T>(url: string, init?: RequestInit): Promise<T> {
  let r: Response
  try { r = await fetch(url, { ...init, signal: AbortSignal.timeout(20_000) }) } catch { throw new Error('No answer. Check your connection, then try again.') }
  if (r.status === 404) throw new Error('This was not in the last nightly update. It may be back tomorrow.')
  if (!r.ok) throw new Error(`The source answered with an error (${r.status}). Try again in a minute.`)
  return r.json() as Promise<T>
}
/** One file of the nightly update. Kept while the page is open; a failure is not kept. */
export function view<T = ViewData>(name: string): Promise<T> {
  if (!kept.has(name)) {
    const p = get<T>(`../data/lite/${encodeURIComponent(name)}.json`)
    p.catch(() => kept.delete(name))
    kept.set(name, p)
  }
  return kept.get(name) as Promise<T>
}
export const forget = () => kept.clear()

export const COINS: Record<string, string> = {
  BTC: 'Bitcoin', ETH: 'Ethereum', SOL: 'Solana', XRP: 'XRP', BNB: 'BNB', DOGE: 'Dogecoin', ADA: 'Cardano', TRX: 'TRON', AVAX: 'Avalanche', LINK: 'Chainlink', DOT: 'Polkadot', LTC: 'Litecoin',
  BCH: 'Bitcoin Cash', XLM: 'Stellar', UNI: 'Uniswap', AAVE: 'Aave', ATOM: 'Cosmos', ETC: 'Ethereum Classic', FIL: 'Filecoin', NEAR: 'NEAR Protocol', ALGO: 'Algorand', ICP: 'Internet Computer', SUI: 'Sui',
  APT: 'Aptos', ARB: 'Arbitrum', OP: 'Optimism', INJ: 'Injective', CRV: 'Curve DAO', LDO: 'Lido DAO', GRT: 'The Graph', HBAR: 'Hedera', SHIB: 'Shiba Inu', PEPE: 'Pepe', TAO: 'Bittensor', FET: 'Artificial Superintelligence Alliance',
}

export type Price = { last: number; open: number | null; high: number | null; low: number | null; volume: number | null; at: number }
const number = (v: unknown) => { const n = typeof v === 'string' && v.trim() ? Number(v) : typeof v === 'number' ? v : NaN; return Number.isFinite(n) && n > 0 ? n : null }

/** Coinbase's all-products summary, reduced to the coins shown here. A coin it does not trade is left out. */
export function readStats(all: Record<string, { stats_24hour?: Record<string, unknown> }>, at: number): Record<string, Price> {
  const out: Record<string, Price> = {}
  for (const c of Object.keys(COINS)) {
    const s = all[`${c}-USD`]?.stats_24hour, last = number(s?.last)
    if (s && last) out[c] = { last, open: number(s.open), high: number(s.high), low: number(s.low), volume: number(s.volume), at }
  }
  return out
}
export function readTick(text: string): [string, Price] | null {
  const m = JSON.parse(text)
  const coin = String(m.product_id ?? '').replace(/-USD$/, ''), last = number(m.price)
  if (m.type !== 'ticker' || !(coin in COINS) || !last) return null
  return [coin, { last, open: number(m.open_24h), high: number(m.high_24h), low: number(m.low_24h), volume: number(m.volume_24h), at: Date.parse(m.time) || Date.now() }]
}

/** A newer price. Figures it does not carry, such as the day's volume, stay as they were. */
export const merge = (old: Price | undefined, next: Price): Price => (old ? { ...next, open: next.open ?? old.open, high: next.high ?? old.high, low: next.low ?? old.low, volume: next.volume ?? old.volume } : next)

/** Live prices for every coin. It stops while the page is hidden, to save battery and data. */
export type Feed = { prices: Record<string, Price>; state: 'loading' | 'live' | 'delayed' | 'paused' | 'failed' }
let feed: Feed = { prices: {}, state: 'loading' }
const listeners = new Set<() => void>()
const set = (f: Partial<Feed>) => { feed = { ...feed, ...f }; listeners.forEach((l) => l()) }
export const watch = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l) } }
export const current = () => feed

const REST = 'https://api.exchange.coinbase.com'
let socket: WebSocket | null = null, timer = 0, wait = 2000
async function refresh() {
  try { set({ prices: { ...feed.prices, ...readStats(await get(`${REST}/products/stats`), Date.now()) } }) } catch { /* the stream may still work */ }
}
async function connect() {
  clearTimeout(timer)
  await refresh()
  if (document.hidden || socket) return
  const coins = Object.keys(feed.prices)
  const again = () => { timer = window.setTimeout(() => void connect(), wait); wait = Math.min(wait * 2, 60_000) }
  if (!coins.length) { set({ state: 'failed' }); return again() }
  set({ state: 'delayed' })
  const s = socket = new WebSocket('wss://ws-feed.exchange.coinbase.com')
  let waiting: Record<string, Price> = {}, flush = 0
  s.onopen = () => s.send(JSON.stringify({ type: 'subscribe', product_ids: coins.map((c) => `${c}-USD`), channels: ['ticker_batch'] })) // at most one price per coin every five seconds
  s.onmessage = (e) => {
    const t = readTick(e.data)
    if (!t) return
    wait = 2000
    waiting[t[0]] = merge(waiting[t[0]] ?? feed.prices[t[0]], t[1])
    flush ||= window.setTimeout(() => { flush = 0; set({ prices: { ...feed.prices, ...waiting }, state: 'live' }); waiting = {} }, 400)
  }
  s.onclose = () => { if (socket !== s) return; socket = null; if (!document.hidden) { set({ state: 'delayed' }); again() } }
}
export function start() {
  void connect()
  document.addEventListener('visibilitychange', () => {
    clearTimeout(timer)
    if (document.hidden) { const s = socket; socket = null; s?.close(); set({ state: 'paused' }) } else void connect()
  })
}

export const RANGES = { '1D': [1, 300], '1W': [7, 3600], '1M': [30, 21600], '6M': [182, 86400], '1Y': [365, 86400], '3Y': [1096, 86400] } as const // days, seconds per candle
export type Range = keyof typeof RANGES
/** Candles oldest first, as the chart wants them. Coinbase returns at most 300 a request. */
export async function candles(coin: string, range: Range, now = Date.now()): Promise<number[][]> {
  const [days, step] = RANGES[range], end = Math.floor(now / 1000), begin = end - days * 86400, jobs: Promise<number[][]>[] = []
  for (let to = end; to > begin; to -= step * 295) {
    const from = Math.max(begin, to - step * 295)
    jobs.push(get(`${REST}/products/${coin}-USD/candles?granularity=${step}&start=${new Date(from * 1000).toISOString()}&end=${new Date(to * 1000).toISOString()}`))
  }
  const rows = new Map((await Promise.all(jobs)).flat().map(([t, low, high, open, close]) => [t, [t, open, high, low, close]]))
  return [...rows.values()].sort((a, b) => a[0] - b[0])
}

const history = new Map<string, { at: number; data: Promise<[number, number][]> }>()
/** A year or more of daily closes: Coinbase for coins, the nightly file for the rest. Coin history is asked again after ten minutes. */
export function daily(symbol: string): Promise<[number, number][]> {
  if (!Object.hasOwn(COINS, symbol)) return view(`GP.${symbol}`).then((v) => closes(v.blocks))
  const old = history.get(symbol)
  if (old && Date.now() - old.at < 600_000) return old.data
  const data = candles(symbol, '1Y').then((c) => c.map((d) => [d[0], d[4]] as [number, number]))
  data.catch(() => history.delete(symbol))
  history.set(symbol, { at: Date.now(), data })
  return data
}
/** The price line of a finished chart view, without its studies. */
export function closes(blocks: Block[]): [number, number][] {
  const s = blocks.find((b) => b.type === 'chart')?.series[0]
  return (s?.data ?? []).map((d: number[]) => [d[0], d[d.length - 1]])
}

/** Shows only the last days of a time chart. */
export function within(b: Block, days: number): Block {
  const end = Math.max(...b.series.flatMap((s: any) => s.data.length ? [s.data[s.data.length - 1][0]] : []))
  return { ...b, series: b.series.map((s: any) => ({ ...s, data: s.data.filter((d: number[]) => d[0] >= end - days * 86400) })) }
}
/** Statement tables run oldest to newest. On a narrow screen the newest year must come first. */
export function newestFirst(b: Block): Block {
  const year = (c: { key: string }) => /^c\d+$/.test(c.key)
  if (b.type !== 'table' || !b.columns.some(year)) return b
  const [first, ...rest] = b.columns
  return { ...b, columns: [first, ...rest.filter(year).reverse(), ...rest.filter((c: any) => !year(c))] }
}
