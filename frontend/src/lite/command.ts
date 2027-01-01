/** The command line of the light edition: securities, functions and row numbers, as in the full terminal. */
import { COINS, type Index, type Row } from './data'

export type Entry = { text: string; detail: string; tag: string; to: string }
export const FUNCTIONS: Entry[] = [
  ['MKT', 'Global market monitor', 'markets'], ['PORT', 'Your portfolio', 'portfolio'], ['EQS', 'Company screener', 'companies'], ['ECO', 'Economies and rates', 'economy'], ['CRV', 'US yield curve', 'economy/CRV'],
  ['MMKT', 'Money markets', 'economy/MMKT'], ['AUCT', 'Treasury auctions and debt', 'economy/AUCT'], ['COT', 'Futures positioning', 'economy/COT'], ['HELP', 'Backup, full version and sources', 'more'],
].map(([text, detail, to]) => ({ text, detail, to, tag: 'Function' }))

export function directory(index?: Index): Entry[] {
  const pages = new Set(index?.pages)
  return [
    ...FUNCTIONS.filter((f) => !f.to.startsWith('economy/') || pages.has(f.text)),
    ...Object.entries(COINS).map(([text, detail]) => ({ text, detail, tag: 'Crypto', to: `markets/${text}` })),
    ...(index?.board ?? []).flatMap((b) => (b.rows as Row[]).map((r) => ({ text: r.symbol, detail: r.name, tag: b.title!, to: `markets/${r.symbol}` }))),
    ...(index?.companies ?? []).map((c) => ({ text: c.symbol, detail: c.name, tag: 'Company', to: `companies/${c.symbol}` })),
  ]
}

/** Best matches first: the exact code, then codes and names that start with the text, then names that contain it. "AAPL DVD" opens that page of AAPL. */
export function suggest(line: string, all: Entry[], limit = 7): Entry[] {
  const q = line.trim().toUpperCase().replace(/\s+/g, ' ')
  if (!q) return []
  const [, symbol, page] = /^(\S+) (GP|DES|FA|DVD)$/.exec(q) ?? []
  if (symbol) return all.filter((e) => e.text === symbol && e.tag !== 'Function').map((e) => (page === 'DVD' && e.tag === 'Company' ? { ...e, detail: `${e.detail}: dividends`, to: `${e.to}/DVD` } : e))
  const rank = (e: Entry) => { const d = e.detail.toUpperCase(); return e.text === q ? 0 : e.text.startsWith(q) ? 1 : d.startsWith(q) ? 2 : ` ${d}`.includes(` ${q}`) ? 3 : d.includes(q) ? 4 : 9 }
  return all.map((e) => [rank(e), e] as const).filter(([r]) => r < 9).sort((a, b) => a[0] - b[0]).slice(0, limit).map(([, e]) => e)
}
