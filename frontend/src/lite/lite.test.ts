import { beforeEach, expect, test } from 'vitest'
import { merge, oncePerCompany, newestFirst, readStats, readTick, within, type Price, type Row } from './data'
import { directory, suggest } from './command'
import { appraise, dollars, load, parse, type Mine } from './store'

const price = (last: number, open: number | null = null): Price => ({ last, open, high: null, low: null, volume: null, at: 0 })
const row = (symbol: string, last: number) => ({ symbol, last }) as Row
const mine: Mine = { version: 1, watch: [], currency: 'USD', holdings: [] }
beforeEach(() => localStorage.clear())

test('reads Coinbase prices and leaves out what it does not trade or report', () => {
  const s = readStats({ 'BTC-USD': { stats_24hour: { last: '100', open: '', volume: 'x' } }, 'ETH-USD': { stats_24hour: {} }, 'ZZZ-USD': { stats_24hour: { last: '1' } } }, 5)
  expect(s).toEqual({ BTC: { last: 100, open: null, high: null, low: null, volume: null, at: 5 } })
  expect(readTick('{"type":"ticker","product_id":"BTC-USD","price":"101","open_24h":"100","time":"2026-01-01T00:00:00Z"}')![1]).toMatchObject({ last: 101, open: 100 })
  expect(readTick('{"type":"subscriptions"}')).toBeNull()
})

test('values holdings in the chosen currency', () => {
  const m = { ...mine, currency: 'GBP', holdings: [{ asset: 'BTC', qty: 2, cost: 80 }, { asset: 'JPY', qty: 1500, cost: null }] }
  const a = appraise(m, { BTC: price(100, 90) }, { GBPUSD: row('GBPUSD', 1.25), USDJPY: row('USDJPY', 150) })
  expect(a.total).toBeCloseTo((200 + 10) / 1.25)
  expect(a.profit).toBeCloseTo(40 / 1.25)
  expect(a.day).toBeCloseTo(20 / 1.25)
})

test('names a holding without a price and never counts it as zero', () => {
  const a = appraise({ ...mine, holdings: [{ asset: 'BTC', qty: 1, cost: null }, { asset: 'ETH', qty: 1, cost: null }] }, { BTC: price(100) }, {})
  expect([a.total, a.unpriced, a.lines[1].value]).toEqual([100, ['ETH'], null])
  expect(appraise({ ...mine, currency: 'EUR', holdings: [{ asset: 'BTC', qty: 1, cost: null }] }, { BTC: price(100) }, {}).total).toBeNull()
  expect(dollars('CHF', {})).toBeNull()
})

test('refuses a malformed backup and keeps damaged data aside', () => {
  const good = { ...mine, holdings: [{ asset: 'BTC', qty: 1, cost: null }] }
  expect(parse(JSON.stringify(good))).toEqual(good)
  for (const bad of ['{}', '[]', 'null', JSON.stringify({ ...good, holdings: [{ asset: 'BTC', qty: '1', cost: null }] }), JSON.stringify({ ...good, holdings: [{ asset: 'constructor', qty: 1, cost: null }] })]) expect(() => parse(bad)).toThrow()
  localStorage.setItem('aperture.lite', '{"broken')
  expect(load().problem).toContain('afresh')
  expect(localStorage.getItem('aperture.lite.damaged')).toBe('{"broken')
})

test('shows the newest year first and cuts a chart to its last days', () => {
  const t = { type: 'table', columns: ['line', 'c0', 'c1', 'spark'].map((key) => ({ key })), rows: [] }
  expect(newestFirst(t).columns.map((c: any) => c.key)).toEqual(['line', 'c1', 'c0', 'spark'])
  const c = within({ type: 'chart', series: [{ data: [[0, 1], [86400 * 9, 2], [86400 * 10, 3]] }, { data: [] }] }, 2)
  expect(c.series.map((s: any) => s.data.length)).toEqual([2, 0])
})

test('the command line finds securities, functions and company pages', () => {
  const all = directory({ generatedAt: '', series: [], sources: [], pages: ['CRV'], board: [{ type: 'table', title: 'Commodities', rows: [{ symbol: 'GOLD', name: 'Gold' }] }], companies: [{ symbol: 'AAPL', name: 'Apple Inc.', sector: '' }] })
  const to = (q: string) => suggest(q, all)[0]?.to
  expect([to('btc'), to(' BTC  gp '), to('apple'), to('AAPL DVD'), to('aapl fa'), to('port'), to('gold')]).toEqual(['markets/BTC', 'markets/BTC', 'companies/AAPL', 'companies/AAPL/DVD', 'companies/AAPL', 'portfolio', 'markets/GOLD'])
  expect(to('CRV')).toBe('economy/CRV') // the function comes before the coin of the same name
  expect([to(''), to('zzzz'), to('COT')]).toEqual([undefined, undefined, undefined]) // COT was not in this update
})

test('a live price without the day’s figures keeps the earlier ones', () => {
  const old = { last: 1, open: 2, high: 3, low: 1, volume: 9, at: 1 }
  expect(merge(old, { last: 5, open: null, high: 5, low: null, volume: null, at: 2 })).toEqual({ last: 5, open: 2, high: 5, low: 1, volume: 9, at: 2 })
  expect(merge(undefined, old)).toBe(old)
})
test('the command line opens a comparison', () => {
  const all = directory()
  expect(suggest('comp btc eth nonsense', all)[0]).toMatchObject({ text: 'COMP BTC ETH', to: 'compare/BTC,ETH' })
  expect(suggest('COMP', all)[0]).toMatchObject({ to: 'compare' })
})
test('two share classes of a company are drawn once', () => {
  expect(oncePerCompany([{ name: 'Alpha Inc. (Class A)' }, { name: 'Alpha Inc. (Class C)' }, { name: 'Beta' }]).map((c) => c.name)).toEqual(['Alpha Inc. (Class A)', 'Beta'])
})
