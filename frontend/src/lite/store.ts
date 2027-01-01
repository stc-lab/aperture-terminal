/** The visitor's own settings and holdings. They stay in this browser's storage. */
import { COINS, type Price, type Row } from './data'

export type Holding = { asset: string; qty: number; cost: number | null }
export type Mine = { version: 1; watch: string[]; holdings: Holding[]; currency: string }
export const CASH = ['USD', 'EUR', 'GBP', 'JPY', 'CHF', 'AUD', 'CAD', 'NZD']
const KEY = 'aperture.lite'
const EMPTY: Mine = { version: 1, watch: ['BTC', 'ETH', 'EURUSD', 'WTI', 'VIX'], holdings: [], currency: 'USD' }

/** Accepts a saved state or a backup file. Anything malformed is refused, never half-read. */
export function parse(text: string): Mine {
  const d = JSON.parse(text)
  const amount = (v: unknown) => typeof v === 'number' && Number.isFinite(v) && v >= 0
  const known = (a: unknown) => typeof a === 'string' && (Object.hasOwn(COINS, a) || CASH.includes(a))
  if (d?.version !== 1 || !Array.isArray(d.watch) || !d.watch.every((w: unknown) => typeof w === 'string') || !CASH.includes(d.currency) || !Array.isArray(d.holdings)
    || !d.holdings.every((h: any) => h && known(h.asset) && amount(h.qty) && (h.cost === null || amount(h.cost)))) throw new Error('This is not an Aperture Light backup.')
  return { version: 1, watch: d.watch, currency: d.currency, holdings: d.holdings.map((h: Holding) => ({ asset: h.asset, qty: h.qty, cost: h.cost })) }
}
export function load(): { mine: Mine; problem: string } {
  const text = localStorage.getItem(KEY)
  if (!text) return { mine: EMPTY, problem: '' }
  try { return { mine: parse(text), problem: '' } } catch {
    localStorage.setItem(KEY + '.damaged', text) // kept, so that nothing is lost by starting again
    return { mine: EMPTY, problem: 'Your saved data could not be read, so Aperture started afresh. The old data was kept aside in this browser.' }
  }
}
export const save = (m: Mine) => localStorage.setItem(KEY, JSON.stringify(m))
export const clear = () => { localStorage.removeItem(KEY); localStorage.removeItem(KEY + '.damaged') }

/** US dollars for one unit of a currency, from the daily rates. Null when the rate is missing. */
export function dollars(ccy: string, rows: Record<string, Row>): number | null {
  if (ccy === 'USD') return 1
  const direct = rows[`${ccy}USD`]?.last, inverse = rows[`USD${ccy}`]?.last
  return direct || (inverse ? 1 / inverse : null)
}

export type Line = Holding & { price: number | null; value: number | null; profit: number | null; day: number | null }
/** Values every holding in the chosen currency. A holding without a price stays without a value, and is named instead of counted. */
export function appraise(m: Mine, prices: Record<string, Price>, rows: Record<string, Row>) {
  const unit = dollars(m.currency, rows)
  const lines: Line[] = m.holdings.map((h) => {
    const p = prices[h.asset], usd = p?.last ?? (CASH.includes(h.asset) ? dollars(h.asset, rows) : null)
    if (usd == null || unit == null) return { ...h, price: null, value: null, profit: null, day: null }
    return { ...h, price: usd / unit, value: (h.qty * usd) / unit, profit: h.cost === null ? null : (h.qty * (usd - h.cost)) / unit, day: p?.open ? (h.qty * (p.last - p.open)) / unit : null }
  })
  const sum = (k: 'value' | 'profit' | 'day') => { const v = lines.map((l) => l[k]).filter((x) => x !== null); return v.length ? v.reduce((a, b) => a + b, 0) : null }
  return { lines, total: sum('value'), profit: sum('profit'), day: sum('day'), unpriced: lines.filter((l) => l.value === null).map((l) => l.asset) }
}
