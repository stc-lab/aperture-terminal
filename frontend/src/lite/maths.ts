/** Studies and risk figures worked out on the device. Every value at a point uses only that point and earlier ones. */
export type Point = [number, number] // seconds, value
type Maybe = (number | null)[]

export function sma(v: number[], n: number): Maybe {
  let sum = 0
  return v.map((x, i) => { sum += x - (i >= n ? v[i - n] : 0); return i >= n - 1 ? sum / n : null })
}
/** Average and the lines k standard deviations around it. */
export function bands(v: number[], n = 20, k = 2): { lo: Maybe; hi: Maybe } {
  const mean = sma(v, n)
  const sd = v.map((_, i) => (mean[i] === null ? null : Math.sqrt(v.slice(i - n + 1, i + 1).reduce((a, x) => a + (x - mean[i]!) ** 2, 0) / n)))
  return { lo: mean.map((m, i) => (m === null ? null : m - k * sd[i]!)), hi: mean.map((m, i) => (m === null ? null : m + k * sd[i]!)) }
}
/** Wilder's relative strength index. */
export function rsi(v: number[], n = 14): Maybe {
  let up = 0, down = 0
  return v.map((x, i) => {
    if (!i) return null
    const d = x - v[i - 1], u = Math.max(d, 0), l = Math.max(-d, 0)
    if (i <= n) { up += u / n; down += l / n } else { up = (up * (n - 1) + u) / n; down = (down * (n - 1) + l) / n }
    return i < n ? null : down === 0 ? (up === 0 ? 50 : 100) : 100 - 100 / (1 + up / down)
  })
}
export function drawdown(v: number[]): number[] { let top = -Infinity; return v.map((x) => { top = Math.max(top, x); return x / top - 1 }) }
export const returns = (v: number[]) => v.slice(1).map((x, i) => x / v[i] - 1)
const mean = (v: number[]) => v.reduce((a, b) => a + b, 0) / v.length
const spread = (v: number[]) => { const m = mean(v); return Math.sqrt(v.reduce((a, x) => a + (x - m) ** 2, 0) / (v.length - 1)) }

/** Return, yearly volatility, deepest fall, and the best and worst step of a series. Null when there is too little of it. */
export function facts(p: Point[]) {
  if (p.length < 20) return null
  const v = p.map((x) => x[1]), r = returns(v), years = (p[p.length - 1][0] - p[0][0]) / 31_557_600
  return { change: v[v.length - 1] / v[0] - 1, vol: spread(r) * Math.sqrt(r.length / years), fall: Math.min(...drawdown(v)), best: Math.max(...r), worst: Math.min(...r) }
}
/** Keeps the days that every series has. */
export function align(all: Point[][]): { t: number[]; v: number[][] } {
  const maps = all.map((p) => new Map(p.map(([t, x]) => [Math.floor(t / 86400) * 86400, x])))
  const t = [...(maps[0]?.keys() ?? [])].filter((d) => maps.every((m) => m.has(d))).sort((a, b) => a - b)
  return { t, v: maps.map((m) => t.map((d) => m.get(d)!)) }
}
/** Correlation of step returns. Null when it cannot be measured. */
export function correlation(a: number[], b: number[]): number | null {
  if (a.length < 20 || a.length !== b.length) return null
  const [x, y] = [mean(a), mean(b)], c = a.reduce((s, v, i) => s + (v - x) * (b[i] - y), 0), d = Math.sqrt(a.reduce((s, v) => s + (v - x) ** 2, 0) * b.reduce((s, v) => s + (v - y) ** 2, 0))
  return d > 0 ? c / d : null
}
