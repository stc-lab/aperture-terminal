import { expect, test, type BrowserContext, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'

const SITE = 'http://127.0.0.1:8766'
const panel = (page: Page) => page.locator('.panel').first()
const title = (page: Page) => panel(page).locator('.titlebar h2')
let outside: string[] = []

async function go(page: Page, line: string) {
  const input = panel(page).locator('.cmd input')
  await input.fill(line)
  await input.press('Enter')
  await expect(panel(page).locator('.progress')).toHaveCount(0)
}
async function open(context: BrowserContext) {
  const page = await context.newPage()
  await page.goto(SITE + '/terminal/')
  await expect(page.locator('.panel')).toHaveCount(4, { timeout: 90_000 })
  return page
}

test.beforeEach(async ({ context }) => {
  outside = []
  // Every request that leaves the site is answered by the made-up world, and recorded.
  await context.route((u) => u.origin !== SITE, async (route) => {
    const url = route.request().url()
    outside.push(url)
    const r = await fetch(`${SITE}/fake?url=${encodeURIComponent(url)}`)
    await route.fulfill({ status: r.status, headers: { 'access-control-allow-origin': '*', 'content-type': r.headers.get('content-type')! }, body: Buffer.from(await r.arrayBuffer()) })
  })
  await context.routeWebSocket(/.*/, () => {})
})

test('runs without a server and keeps settings, keys and data in the browser', async ({ context }) => {
  let page = await open(context)
  await go(page, 'PORT KEPT add BTC 2 10')
  await expect(panel(page).locator('.body')).toContainText('BTC')
  await go(page, 'SET')
  await expect(panel(page).locator('.body')).toContainText("in this browser's data")
  const key = await page.evaluate(() => new Promise<string[]>((ok) => { indexedDB.databases().then((d) => ok(d.map((x) => x.name!))) }))
  expect(key).toContain('/home/aperture')

  // Close the tab at once: a change is saved before its result is shown.
  await page.close()
  page = await open(context)
  await go(page, 'PORT KEPT')
  await expect(panel(page).locator('.body')).toContainText('BTC')

  // Nothing is sent anywhere but to the listed data sources.
  expect(outside.length).toBeGreaterThan(0)
  expect(outside.filter((u) => !u.startsWith('https://'))).toEqual([])

  // Backup, erase, restore.
  const menu = page.getByLabel('Browser data')
  const [file] = await Promise.all([page.waitForEvent('download'), menu.selectOption('backup')])
  const backup = await readFile(await file.path())
  expect(backup.includes('credentials')).toBe(false)
  page.on('dialog', (d) => void d.accept())
  await Promise.all([page.waitForEvent('load'), menu.selectOption('erase')])
  await expect(page.locator('.panel')).toHaveCount(4, { timeout: 90_000 })
  await go(page, 'PORT KEPT')
  await expect(panel(page).locator('.body')).toContainText('Empty')
  await Promise.all([page.waitForEvent('load'), page.getByLabel('Backup file').setInputFiles({ name: 'b.zip', mimeType: 'application/zip', buffer: backup })])
  await expect(page.locator('.panel')).toHaveCount(4, { timeout: 90_000 })
  await go(page, 'PORT KEPT')
  await expect(panel(page).locator('.body')).toContainText('BTC')
})

test('explains sources that refuse web pages, refuses bad backups, and runs in one tab at a time', async ({ context }) => {
  const page = await open(context)
  await go(page, 'WDGT INS')
  await expect(panel(page).getByRole('alert')).toContainText('does not let web pages read')
  expect(outside.filter((u) => u.includes('www.sec.gov'))).toEqual([])
  await go(page, 'BTC STAT') // needs a package that loads after the first screen
  await expect(title(page)).toContainText('Statistical Profile')
  await expect(panel(page).locator('.error')).toHaveCount(0)

  const said: string[] = []
  page.on('dialog', (d) => { said.push(d.message()); void d.accept() })
  await page.getByLabel('Backup file').setInputFiles({ name: 'x.zip', mimeType: 'application/zip', buffer: Buffer.from('not a zip') })
  await expect.poll(() => said.at(-1)).toContain('damaged')
  await go(page, 'HELP')
  await expect(panel(page).locator('.error')).toHaveCount(0)

  const second = await context.newPage()
  await second.goto(SITE + '/terminal/')
  await expect(second.getByRole('status')).toContainText('already open in another tab')
  await page.close()
  await expect(second.locator('.panel')).toHaveCount(4, { timeout: 90_000 })
})

test('asks before loading on a small device, and starts when told to', async ({ browser }) => {
  const context = await browser.newContext({ userAgent: 'Mozilla/5.0 (Linux; Android 14) Mobile', viewport: { width: 400, height: 800 } })
  const asked: string[] = []
  context.on('request', (r) => asked.push(r.url()))
  const page = await context.newPage()
  await page.goto(SITE + '/terminal/?full')
  await expect(page.getByRole('alert')).toContainText('phone or tablet')
  expect(asked.filter((u) => u.includes('/engine/'))).toEqual([]) // nothing large is fetched before the answer
  await page.getByRole('button', { name: 'Start the full version anyway' }).click()
  await expect(page.getByRole('status')).toContainText(/Loading|Starting/)
  await expect.poll(() => asked.filter((u) => u.includes('/engine/')).length).toBeGreaterThan(0)
  await context.close()
})
