/** Categorical order checked for colour-vision separation on this surface; never reorder or cycle it. */
export const SERIES = ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263']
export const OTHER = '#7d8790'
export const UP = '#2fb36f'
export const DOWN = '#e5534b'
export const INK = '#c9d1d6'
export const MUTED = '#8b969e'
export const GRID = '#1f262c'
export const SURFACE = '#12161a'
export const color = (i: number, tone?: string) => (tone === 'up' ? UP : tone === 'down' ? DOWN : (SERIES[i] ?? OTHER))

type RGB = [number, number, number]
const mix = (a: RGB, b: RGB, t: number) => `rgb(${a.map((x, i) => Math.round(x + (b[i] - x) * t)).join(',')})`
const NEUTRAL: RGB = [38, 45, 51]
const BLUE: RGB = [42, 116, 196]
const RED: RGB = [190, 66, 58]
/** Diverging red / grey / blue, or a single-hue blue ramp. Red and blue stay apart in all common colour-vision types. */
export function heat(v: number, lo: number, hi: number, diverging: boolean): string {
  if (!diverging) return mix(NEUTRAL, BLUE, Math.max(0, Math.min(1, (v - lo) / (hi - lo || 1))))
  const mid = (lo + hi) / 2
  const t = Math.max(-1, Math.min(1, (v - mid) / ((hi - lo) / 2 || 1)))
  return mix(NEUTRAL, t < 0 ? RED : BLUE, Math.abs(t))
}
