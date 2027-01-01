/** Categorical order checked for colour-vision separation on this surface; never reorder or cycle it. */
export const SERIES = ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263']
export const OTHER = '#7d8790'
export const UP = '#1fc659'
export const DOWN = '#ff433d'
export const INK = '#ffffff'
export const MUTED = '#a8a8a8'
export const GRID = '#3a3a3a'
export const SURFACE = '#000000'
export const color = (i: number, tone?: string) => (tone === 'up' ? UP : tone === 'down' ? DOWN : (SERIES[i] ?? OTHER))

type RGB = [number, number, number]
const mix = (a: RGB, b: RGB, t: number) => `rgb(${a.map((x, i) => Math.round(x + (b[i] - x) * t)).join(',')})`
const NEUTRAL: RGB = [38, 38, 38]
const BLUE: RGB = [42, 116, 196]
const RED: RGB = [190, 66, 58]
/** Diverging red / grey / blue, or a single-hue blue ramp. Red and blue stay apart in all common colour-vision types. */
export function heat(v: number, lo: number, hi: number, diverging: boolean): string {
  if (!diverging) return mix(NEUTRAL, BLUE, Math.max(0, Math.min(1, (v - lo) / (hi - lo || 1))))
  const mid = (lo + hi) / 2
  const t = Math.max(-1, Math.min(1, (v - mid) / ((hi - lo) / 2 || 1)))
  return mix(NEUTRAL, t < 0 ? RED : BLUE, Math.abs(t))
}

/** Red for falls and green for rises, as market screens do. The signed value is always printed with it, so colour is never the only cue. */
export function trend(v: number | null, top: number): string {
  if (v === null) return '#1a1a1a'
  const t = Math.max(-1, Math.min(1, v / (top || 1)))
  return mix([56, 56, 56], t < 0 ? [176, 24, 28] : [14, 128, 58], Math.sqrt(Math.abs(t)))
}
/** Map fill. Its middle is lighter than the land without data. */
export function shade(v: number, lo: number, hi: number, diverging: boolean): string {
  const t = Math.max(0, Math.min(1, (v - lo) / (hi - lo || 1)))
  if (!diverging) return mix([22, 48, 82], [126, 194, 255], t)
  return mix([88, 88, 88], t < 0.5 ? [214, 62, 54] : [58, 148, 244], Math.abs(t - 0.5) * 2)
}
