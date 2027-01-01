import { expect, test } from 'vitest'
import { align, bands, correlation, drawdown, facts, returns, rsi, sma, type Point } from './maths'

const v = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.1, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.0, 46.03, 46.41, 46.22, 45.64]
test('averages and bands use complete windows only', () => {
  expect(sma([1, 2, 3, 4], 2)).toEqual([null, 1.5, 2.5, 3.5])
  const b = bands([2, 4, 4, 4, 5, 5, 7, 9], 8) // mean 5, standard deviation 2
  expect([b.lo[6], b.lo[7], b.hi[7]]).toEqual([null, 1, 9])
})
test('RSI matches the published example', () => {
  const r = rsi(v)
  expect(r[13]).toBeNull()
  expect(r[14]).toBeCloseTo(70.46, 1) // StockCharts worksheet, from rounded prices
  expect(r[15]).toBeCloseTo(66.25, 1)
})
test('no study looks ahead', () => {
  for (const f of [(x: number[]) => sma(x, 5), (x: number[]) => bands(x, 5).hi, (x: number[]) => rsi(x), drawdown]) expect(f(v.slice(0, 17))).toEqual(f(v).slice(0, 17))
})
test('risk figures', () => {
  expect(drawdown([10, 12, 9, 12])).toEqual([0, 0, -0.25, 0])
  expect(facts([[0, 1]])).toBeNull()
  const p = Array.from({ length: 366 }, (_, i) => [i * 86400, i % 2 ? 101 : 100] as Point), f = facts(p)!
  expect(f.change).toBeCloseTo(0.01)
  expect(f.vol).toBeCloseTo(0.01 * Math.sqrt(365.25), 2)
})
test('comparison keeps shared days and measures correlation', () => {
  const a = align([[[0, 1], [86400, 2], [172800, 3]], [[3600, 5], [172800 + 60, 7]]])
  expect(a).toEqual({ t: [0, 172800], v: [[1, 3], [5, 7]] })
  const r = returns([...v, ...v.map((x) => x * 1.1)])
  expect(correlation(r, r)).toBeCloseTo(1)
  expect(correlation(r, r.map((x) => -x))).toBeCloseTo(-1)
  expect(correlation(r.slice(0, 5), r.slice(0, 5))).toBeNull()
  expect(correlation(r, r.map(() => 0))).toBeNull()
})
