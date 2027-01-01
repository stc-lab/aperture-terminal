import { describe, expect, test } from 'vitest'
import { shade, trend } from './palette'
import { squarify } from './Treemap'

describe('treemap', () => {
  const sizes = [50, 20, 10, 8, 6, 3, 2, 1], box = { x: 5, y: 7, w: 300, h: 170 }, out = squarify(sizes, box)
  test('every area is in proportion and inside the box', () => {
    out.forEach((r, i) => {
      expect(r.w * r.h).toBeCloseTo((sizes[i] / 100) * 300 * 170, 4)
      expect(r.x).toBeGreaterThanOrEqual(5 - 1e-9); expect(r.y).toBeGreaterThanOrEqual(7 - 1e-9)
      expect(r.x + r.w).toBeLessThanOrEqual(305 + 1e-6); expect(r.y + r.h).toBeLessThanOrEqual(177 + 1e-6)
    })
  })
  test('tiles never overlap', () => {
    out.forEach((a, i) => out.slice(i + 1).forEach((b) => expect(Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x) < 1e-6 || Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y) < 1e-6).toBe(true)))
  })
  test('nothing to draw is not an error', () => { expect(squarify([], box)).toEqual([]); expect(squarify([1], { ...box, w: 0 })).toHaveLength(1) })
})
test('a missing value has its own colour, never the colour of zero', () => {
  expect(trend(null, 1)).not.toBe(trend(0, 1))
  expect(trend(5, 1)).toBe(trend(1, 1))
  expect(shade(-99, -8, 8, true)).toBe(shade(-8, -8, 8, true))
})
