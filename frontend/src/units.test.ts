import { describe, expect, it } from 'vitest'
import { niceTicks, scale } from './blocks/scale'
import { csv, fill, format, MISSING } from './format'
import { close, order, panel, PRESETS, push, resize, restore, split, swap } from './layout'
import { toLine } from './Panel'
import type { Fn } from './types'

describe('format', () => {
  it('never shows a missing value as zero', () => {
    for (const f of ['num', 'pct', 'chgpct', 'big', 'date', 'int']) expect(format(null, f)).toBe(MISSING)
    expect(format(0, 'num')).toBe('0.00')
  })
  it('formats by kind', () => {
    expect(format(0.0123, 'chgpct')).toBe('+1.23%')
    expect(format(-0.5, 'pct0')).toBe('-50%')
    expect(format(1.234e9, 'big')).toBe('1.23B')
    expect(format(4.256, 'num1')).toBe('4.3')
    expect(format(0.00001234, 'num')).toBe('0.00001234')
  })
  it('reads timestamps without a zone as UTC', () => {
    expect(format('2026-01-05T23:30:00', 'datetime')).toBe('05 Jan 26 23:30 UTC')
    expect(format('2026-01-05', 'date')).toBe('05 Jan 26')
  })
  it('writes CSV that spreadsheets cannot run', () => {
    expect(csv([{ key: 'a', label: 'A' }, { key: 'b', label: 'B' }], [{ a: '=1+1', b: -2 }, { a: 'x,"y"', b: null }])).toBe('A,B\n\'=1+1,-2\n"x,""y""",')
  })
  it('fills link templates', () => expect(fill('{symbol} GP', { symbol: 'BTC' })).toBe('BTC GP'))
})

describe('layout', () => {
  it('splits, swaps and closes without losing panels', () => {
    const w = PRESETS.Overview()
    const [a, b] = order(w.layout)
    const s = split(w, a, 'right')
    expect(order(s.layout)).toHaveLength(5)
    expect(order(swap(s, a, b).layout).sort()).toEqual(order(s.layout).sort())
    const c = close(s, s.active)
    expect(order(c.layout)).toEqual(order(w.layout))
    expect(Object.keys(c.panels)).toHaveLength(4)
  })
  it('keeps the last panel and stops at the limit', () => {
    let w = PRESETS['One panel']()
    expect(close(w, w.active)).toBe(w)
    for (let i = 0; i < 20; i++) w = split(w, w.active, 'down')
    expect(order(w.layout)).toHaveLength(8)
  })
  it('resizes without hiding a neighbour', () => {
    const r = resize([{ size: 1 }, { size: 1 }], 0, 5)
    expect(r[1].size).toBeCloseTo(0.24)
    expect(r[0].size + r[1].size).toBeCloseTo(2)
  })
  it('drops forward history when a new command runs', () => {
    let p = panel('A')
    for (const line of ['B', 'C']) p = push(p, { line, symbol: '' })
    p = push({ ...p, at: 0 }, { line: 'D', symbol: '' })
    expect(p.history.map((h) => h.line)).toEqual(['A', 'D'])
  })
  it('refuses damaged saved layouts', () => {
    for (const bad of [null, {}, { layout: [] }, { layout: [{ size: 1, rows: [{ id: 'x', size: 1 }] }], panels: {} }]) expect(restore(bad)).toBeNull()
    const ok = PRESETS.Macro()
    expect(restore(JSON.parse(JSON.stringify(ok)))).toEqual(ok)
  })
})

describe('scale', () => {
  it('picks round ticks inside the range', () => expect(niceTicks(0, 10)).toEqual([0, 2, 4, 6, 8, 10]))
  it('maps ends to ends', () => {
    const s = scale(0, 10, 100, 200)
    expect([s(0), s(10)]).toEqual([100, 200])
  })
})

it('writes form values back as a command', () => {
  const fn = { code: 'GP', params: [{ name: 'symbol', kind: 'symbol', default: '' }, { name: 'years', kind: 'float', default: 2 }, { name: 'note', kind: 'str', default: '' }] } as unknown as Fn
  expect(toLine(fn, { symbol: 'BTC', years: 2, note: "it's here" })).toBe(`GP symbol=BTC note='it'"'"'s here'`)
})
