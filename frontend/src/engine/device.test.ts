import { expect, test } from 'vitest'
import { budget, concerns } from './device'

const pc = { phone: false, saveData: false }

test('asks first only when a device may struggle', () => {
  expect(concerns(pc)).toEqual([]) // Firefox and Safari tell nothing more than this
  expect(concerns({ ...pc, memoryGb: 8, storageMb: 5000 })).toEqual([])
  expect(concerns({ ...pc, memoryGb: 2 })[0]).toContain('2 GB')
  expect(concerns({ ...pc, phone: true })[0]).toContain('phone')
  expect(concerns({ ...pc, saveData: true, storageMb: 50 })).toHaveLength(2)
})

test('gives the engine less memory on a smaller device', () => {
  expect([budget({ ...pc, memoryGb: 2 }), budget({ ...pc, memoryGb: 4 }), budget({ ...pc, memoryGb: 16 }), budget(pc), budget({ ...pc, phone: true })]).toEqual([700, 1000, 1500, 1500, 700])
})
