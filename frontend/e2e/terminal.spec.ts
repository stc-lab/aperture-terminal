import { expect, test, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'

const panel = (page: Page, n = 1) => page.locator('.panel').nth(n - 1)
async function go(page: Page, line: string, n = 1) {
  const input = panel(page, n).locator('.cmd input')
  await input.fill(line)
  await input.press('Enter')
}
const title = (page: Page, n = 1) => panel(page, n).locator('.titlebar h2')
const problems: string[] = []

test.beforeEach(async ({ page }) => {
  problems.length = 0
  page.on('pageerror', (e) => problems.push(e.message))
  page.on('console', (m) => m.type() === 'error' && !m.text().includes('Failed to load resource') && problems.push(m.text()))
  await page.goto('/')
  await expect(page.locator('.panel')).toHaveCount(4)
})
test.afterEach(() => expect(problems).toEqual([]))

test('runs commands from the keyboard and moves through history', async ({ page }) => {
  await page.keyboard.press('Alt+1')
  await page.keyboard.press('Control+k')
  await page.keyboard.type('BTC GP')
  await page.keyboard.press('Enter')
  await expect(title(page)).toContainText('BTC')
  await expect(panel(page).locator('canvas').first()).toBeVisible()
  await expect(panel(page).locator('footer')).toContainText('Source:')
  await go(page, 'RISK')
  await expect(title(page)).toContainText(/BTC.*Risk/i)
  await page.keyboard.press('Alt+ArrowLeft')
  await expect(panel(page).locator('.titlebar .code')).toHaveText('GP')
})

test('every kind of view draws', async ({ page }) => {
  for (const [line, selector] of [['BTC OMON', 'table'], ['BTC VOLS', 'canvas, svg'], ['CORR', 'canvas, svg, table'], ['CRV', 'svg'], ['WDGT FA', 'table'], ['GRAPH WDGT', 'svg'], ['N', '.headline'], ['FNG US', 'svg']] as const) {
    await go(page, line)
    await expect(panel(page).locator('.progress')).toHaveCount(0, { timeout: 30_000 })
    await expect(panel(page).locator('.error'), line).toHaveCount(0)
    await expect(panel(page).locator('.body').locator(selector).first(), line).toBeVisible()
  }
})

test('explains errors and keeps other panels working', async ({ page }) => {
  await go(page, 'NOTREAL GP')
  await expect(panel(page).getByRole('alert')).toBeVisible()
  await go(page, 'HELP', 2)
  await expect(panel(page, 2).locator('.error')).toHaveCount(0)
})

test('splits, maximises and closes panels, and remembers the layout', async ({ page }) => {
  await panel(page).getByRole('button', { name: 'New panel to the right' }).click()
  await expect(page.locator('.panel')).toHaveCount(5)
  await panel(page).getByRole('button', { name: 'Close panel' }).click()
  await expect(page.locator('.panel')).toHaveCount(4)
  await go(page, 'WDGT DES')
  await expect(title(page)).toContainText(/Widgets|WDGT/)
  await page.reload()
  await expect(title(page)).toContainText(/Widgets|WDGT/)
  await panel(page).getByRole('button', { name: 'Maximise panel' }).click()
  await expect(page.locator('.panel:visible')).toHaveCount(1)
})

test('going back to a change does not repeat it', async ({ page }) => {
  await go(page, 'PORT E2E add BTC 1 10')
  await expect(panel(page).locator('.body')).toContainText('BTC')
  await go(page, 'HELP')
  await page.keyboard.press('Alt+ArrowLeft')
  await expect(title(page)).toContainText('E2E')
  const res = await page.request.post('/api/run/PORT', { data: { params: { name: 'E2E' } } })
  const rows = (await res.json()).blocks.find((b: any) => b.type === 'table').rows
  expect(rows[0].quantity).toBe(1)
})

test('exports a report with sources', async ({ page }) => {
  await go(page, 'CRV')
  await expect(panel(page).locator('footer')).toContainText('Treasury')
  const [file] = await Promise.all([page.waitForEvent('download'), panel(page).getByRole('button', { name: 'Report' }).click()])
  const html = await readFile(await file.path(), 'utf8')
  expect(html).toContain('US Treasury')
  expect(html).toContain('Reproduce')
})

test('stores a document from the browser and finds it', async ({ page }) => {
  await go(page, 'SRCH')
  await panel(page).locator('input[type=file]').setInputFiles({ name: 'memo.txt', mimeType: 'text/plain', buffer: Buffer.from('Zirconium demand may recover next spring. '.repeat(5)) })
  await panel(page).getByRole('button', { name: 'Upload' }).click()
  await expect(panel(page).getByRole('status')).toContainText('Stored')
  await go(page, 'SRCH zirconium')
  await expect(panel(page).locator('table')).toContainText('memo.txt')
})

test('controls have names and small screens have no sideways scroll', async ({ page }) => {
  const unnamed = await page.evaluate(() => [...document.querySelectorAll('button, select, input')].filter((e) => !(e.textContent?.trim() || e.getAttribute('aria-label') || e.getAttribute('title') || (e as HTMLInputElement).labels?.length)).map((e) => e.outerHTML))
  expect(unnamed).toEqual([])
  await page.setViewportSize({ width: 390, height: 800 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
})
