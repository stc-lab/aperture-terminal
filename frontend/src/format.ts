export const MISSING = '–'

const regions = new Intl.DisplayNames(['en'], { type: 'region' })
/** A country's name from its two-letter code; anything else is returned as it is. */
export const country = (c: string) => { try { return regions.of(c) ?? c } catch { return c } }

const cache = new Map<string, Intl.NumberFormat>()
export function fixed(x: number, d: number, sign = false): string {
  const key = `${d}${sign}`
  let f = cache.get(key)
  if (!f) cache.set(key, (f = new Intl.NumberFormat('en-US', { minimumFractionDigits: d, maximumFractionDigits: d, signDisplay: sign ? 'exceptZero' : 'negative' })))
  return f.format(x)
}

/** Decimals that suit a price: cents for ordinary values, more for small ones. */
export function autoDigits(x: number): number {
  const a = Math.abs(x)
  return a === 0 || a >= 10 ? 2 : a >= 0.1 ? 4 : a >= 0.001 ? 6 : 8
}

export function big(x: number): string {
  const a = Math.abs(x)
  for (const [n, s] of [[1e12, 'T'], [1e9, 'B'], [1e6, 'M'], [1e3, 'K']] as const) if (a >= n) return fixed(x / n, 2) + s
  return fixed(x, a < 10 ? 2 : 0)
}

const two = (n: number) => String(n).padStart(2, '0')
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
/** Dates are shown in UTC, exactly as the source reported them. */
export function day(v: unknown): string {
  const d = toDate(v)
  return d ? `${two(d.getUTCDate())} ${MONTHS[d.getUTCMonth()]} ${two(d.getUTCFullYear() % 100)}` : MISSING
}
export function stamp(v: unknown): string {
  const d = toDate(v)
  return d ? `${day(v)} ${two(d.getUTCHours())}:${two(d.getUTCMinutes())} UTC` : MISSING
}
export function toDate(v: unknown): Date | null {
  if (v === null || v === undefined || v === '') return null
  // A timestamp without a zone is UTC in this terminal; browsers would otherwise read it as local time.
  const s = typeof v === 'string' && v.includes('T') && !/(Z|[+-]\d\d:?\d\d)$/.test(v) ? v + 'Z' : (v as string | number)
  const d = new Date(s)
  return Number.isNaN(d.getTime()) ? null : d
}

/** Formats a value by its declared kind. Missing values never become zero. */
export function format(v: unknown, fmt = 'text'): string {
  if (v === null || v === undefined || v === '') return MISSING
  if (fmt === 'date') return day(v)
  if (fmt === 'datetime') return stamp(v)
  if (fmt === 'year') return String(v).slice(0, 4)
  if (fmt === 'country') return country(String(v))
  if (typeof v !== 'number') return String(v)
  switch (fmt) {
    case 'text': return String(v)
    case 'num': return fixed(v, autoDigits(v))
    case 'sig': return Math.abs(v) >= 100 ? fixed(v, 2) : v.toPrecision(5)
    case 'big': return big(v)
    case 'int': return fixed(v, 0)
    case 'int0': return String(Math.round(v))
    case 'pct': return fixed(v * 100, 2) + '%'
    case 'chg': return fixed(v, Math.abs(v) >= 1000 ? 0 : Math.abs(v) < 0.1 && v !== 0 ? 4 : 2, true)
    case 'chgpct': return fixed(v * 100, 2, true) + '%'
    case 'bp': return fixed(v, 1) + ' bp'
  }
  const m = /^(num|pct|chgpct|chg)(\d)$/.exec(fmt)
  if (m) {
    const [, kind, d] = m
    if (kind === 'num') return fixed(v, +d)
    if (kind === 'chg') return fixed(v, +d, true)
    return fixed(v * 100, +d, kind === 'chgpct') + '%'
  }
  return String(v)
}

export const isNumeric = (fmt = 'text') => /^(num|pct|chg|big|int|bp|sig)/.test(fmt)
export const isChange = (fmt = 'text') => fmt.startsWith('chg')
export const direction = (v: unknown) => (typeof v !== 'number' || v === 0 ? '' : v > 0 ? 'up' : 'down')

/** Fills "{symbol} GP" from a row. */
export const fill = (template: string, row: Record<string, unknown>) => template.replace(/\{(\w+)\}/g, (_, k) => String(row[k] ?? ''))

export function csv(columns: { key: string; label: string }[], rows: Record<string, unknown>[]): string {
  const cell = (v: unknown) => {
    let s = v === null || v === undefined ? '' : String(v)
    if (typeof v === 'string' && /^[=+\-@\t\r]/.test(s)) s = "'" + s // stops spreadsheets running text as a formula
    return /[",\n\r]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s
  }
  return [columns.map((c) => cell(c.label)).join(','), ...rows.map((r) => columns.map((c) => cell(r[c.key])).join(','))].join('\n')
}

export function download(name: string, body: string | Blob, type = 'text/csv') {
  const url = URL.createObjectURL(body instanceof Blob ? body : new Blob([body], { type }))
  const a = Object.assign(document.createElement('a'), { href: url, download: name })
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
