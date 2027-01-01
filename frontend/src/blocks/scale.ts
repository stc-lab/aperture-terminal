export type Scale = { (v: number): number; ticks: number[] }

export function niceTicks(lo: number, hi: number, n = 5): number[] {
  if (!(hi > lo)) return [lo]
  const raw = (hi - lo) / n
  const p = 10 ** Math.floor(Math.log10(raw))
  const step = p * ([1, 2, 5, 10].find((m) => m * p >= raw) ?? 10)
  const out: number[] = []
  for (let k = Math.ceil(lo / step); k * step <= hi + step * 1e-9; k++) out.push(+(k * step).toPrecision(12))
  return out
}

export function scale(lo: number, hi: number, a: number, b: number, log = false, n = 5): Scale {
  const f = log ? Math.log10 : (x: number) => x
  const [l, h] = [f(lo), f(hi)]
  const s = ((v: number) => a + ((f(v) - l) / (h - l || 1)) * (b - a)) as Scale
  s.ticks = log ? [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000].filter((t) => t >= lo && t <= hi) : niceTicks(lo, hi, n)
  return s
}

export const tickLabel = (v: number) => {
  const a = Math.abs(v)
  if (a >= 1e9) return +(v / 1e9).toPrecision(3) + 'B'
  if (a >= 1e6) return +(v / 1e6).toPrecision(3) + 'M'
  if (a >= 1e4) return +(v / 1e3).toPrecision(4) + 'K'
  return String(+v.toPrecision(4))
}
