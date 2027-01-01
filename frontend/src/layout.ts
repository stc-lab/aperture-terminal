/** Panel tiling: columns of rows, each with a relative size. Pure functions, so they are easy to test. */
export type Cell = { id: string; size: number }
export type Column = { size: number; rows: Cell[] }
export type Layout = Column[]
/** `done` marks a line that has already run, so revisiting it cannot repeat a change. */
export type Entry = { line: string; symbol: string; done?: boolean }
export type PanelState = { history: Entry[]; at: number; linked: boolean }
export type Workspace = { layout: Layout; panels: Record<string, PanelState>; active: string }

export const panel = (line = '', symbol = '', linked = false): PanelState => ({ history: [{ line, symbol }], at: 0, linked })
export const order = (l: Layout) => l.flatMap((c) => c.rows.map((r) => r.id))
export const MAX_PANELS = 8

let seq = 0
export const newId = () => `p${Date.now().toString(36)}${seq++}`

function build(columns: string[][], sizes?: number[], linked = false): Workspace {
  const panels: Record<string, PanelState> = {}
  const layout = columns.map((rows, i) => ({
    size: sizes?.[i] ?? 1,
    rows: rows.map((line) => {
      const id = newId()
      panels[id] = panel(line, '', linked)
      return { id, size: 1 }
    }),
  }))
  return { layout, panels, active: layout[0].rows[0].id }
}

export const PRESETS: Record<string, () => Workspace> = {
  Overview: () => build([['HOME', 'WL'], ['OVER', 'BTC GP']], [0.85, 1.15]),
  Crypto: () => build([['CSCR', 'BTC FUND'], ['BTC GP', 'FNG CRYPTO']], undefined, false),
  Macro: () => build([['CRV', 'FXC'], ['ECO US', 'ENRG']]),
  Equity: () => build([['AAPL DES', 'AAPL FA'], ['AAPL EARN', 'AAPL CN']], undefined, true),
  'Quant lab': () => build([['BTC ML', 'CORR'], ['BTC RISK', 'BTC DIAG']]),
  'One panel': () => build([['HOME']]),
}

export function split(w: Workspace, id: string, way: 'right' | 'down', line = 'HOME', symbol = ''): Workspace {
  if (order(w.layout).length >= MAX_PANELS) return w
  const added = newId()
  const layout = w.layout.flatMap((c) => {
    const i = c.rows.findIndex((r) => r.id === id)
    if (i < 0) return [c]
    if (way === 'right') return [{ ...c, size: c.size / 2 }, { size: c.size / 2, rows: [{ id: added, size: 1 }] }]
    const half = c.rows[i].size / 2
    return [{ ...c, rows: c.rows.toSpliced(i, 1, { id, size: half }, { id: added, size: half }) }]
  })
  return { layout, panels: { ...w.panels, [added]: panel(line, symbol) }, active: added }
}

export function close(w: Workspace, id: string): Workspace {
  if (order(w.layout).length === 1) return w
  const layout = w.layout.map((c) => ({ ...c, rows: c.rows.filter((r) => r.id !== id) })).filter((c) => c.rows.length)
  const { [id]: _, ...panels } = w.panels
  return { layout, panels, active: w.active === id ? order(layout)[0] : w.active }
}

export function swap(w: Workspace, a: string, b: string): Workspace {
  const flip = (id: string) => (id === a ? b : id === b ? a : id)
  return { ...w, layout: w.layout.map((c) => ({ ...c, rows: c.rows.map((r) => ({ ...r, id: flip(r.id) })) })) }
}

/** Moves the border after item `i` by a fraction of the whole, keeping both neighbours usable. */
export function resize<T extends { size: number }>(items: T[], i: number, delta: number): T[] {
  const total = items.reduce((s, x) => s + x.size, 0)
  const min = total * 0.12
  const pair = items[i].size + items[i + 1].size
  if (pair < 2 * min) return items
  const first = Math.min(pair - min, Math.max(min, items[i].size + delta * total))
  return items.map((x, k) => (k === i ? { ...x, size: first } : k === i + 1 ? { ...x, size: pair - first } : x))
}

export function push(p: PanelState, e: Entry): PanelState {
  const last = p.history[p.at]
  if (last.line === e.line && last.symbol === e.symbol) return p
  const history = [...p.history.slice(0, p.at + 1), e].slice(-50)
  return { ...p, history, at: history.length - 1 }
}

/** Accepts only well-formed saved data, because it may come from an older version. */
export function restore(raw: unknown): Workspace | null {
  const w = raw as Workspace
  try {
    const ids = order(w.layout)
    if (!ids.length || ids.length > MAX_PANELS || new Set(ids).size !== ids.length) return null
    if (!w.layout.every((c) => c.size > 0 && c.rows.length && c.rows.every((r) => r.size > 0))) return null
    if (!ids.every((id) => { const p = w.panels[id]; return p.history.length && typeof p.history[p.at].line === 'string' })) return null
    return { layout: w.layout, panels: Object.fromEntries(ids.map((id) => [id, w.panels[id]])), active: ids.includes(w.active) ? w.active : ids[0] }
  } catch {
    return null
  }
}
