import { devices, expect, test, type BrowserContext, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'

const SITE = 'http://127.0.0.1:8766'
const { defaultBrowserType: _, ...phone } = devices['iPhone 15']
test.use(phone)
let outside: string[] = [], site: string[] = [], errors: string[] = []

test.beforeEach(async ({ context }) => {
  outside = []; site = []; errors = []
  context.on('request', (r) => { if (r.url().startsWith(SITE)) site.push(r.url()) })
  context.on('weberror', (e) => errors.push(e.error().message))
  await context.route((u) => u.origin !== SITE, async (route) => {
    outside.push(new URL(route.request().url()).host)
    const r = await fetch(`${SITE}/fake?url=${encodeURIComponent(route.request().url())}`)
    await route.fulfill({ status: r.status, headers: { 'access-control-allow-origin': '*', 'content-type': r.headers.get('content-type')! }, body: Buffer.from(await r.arrayBuffer()) })
  })
  await context.routeWebSocket(/.*/, (ws) => ws.onMessage((m) => {
    if (JSON.parse(String(m)).type === 'subscribe') ws.send(JSON.stringify({ type: 'ticker', product_id: 'BTC-USD', price: '110', open_24h: '100', time: '2026-07-01T12:00:00Z' }))
  }))
})
async function open(context: BrowserContext): Promise<Page> {
  const page = await context.newPage()
  await page.goto(SITE + '/terminal/')
  await expect(page).toHaveURL(/\/terminal\/lite\/$/)
  return page
}
const tab = (page: Page, name: string) => page.getByRole('navigation', { name: 'Sections' }).getByRole('link', { name }).click()
async function command(page: Page, line: string) {
  await page.getByRole('combobox', { name: 'Command line' }).fill(line)
  await page.getByRole('button', { name: 'GO', exact: true }).click()
}
const fits = async (page: Page) => expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)

test('a phone gets the light edition, with every section and no engine', async ({ context }) => {
  const page = await open(context)
  await expect(page.locator('.toolbar')).toContainText('Live')
  // Home: every picture draws, and a tile opens its security.
  await expect(page.getByRole('img', { name: /Real GDP growth/ }).locator('path.open')).toHaveCount(3)
  for (const title of ['Risk and Rates', 'Across Markets', 'US Yield Curve']) await expect(page.getByRole('heading', { name: title })).toBeVisible()
  await fits(page)
  await page.locator('.tiles').getByRole('button', { name: /^BTC Bitcoin/ }).click()
  await expect(page.getByRole('heading', { name: 'Bitcoin' })).toBeVisible()
  await tab(page, 'Markets')
  const btc = page.locator('.list a.row').filter({ hasText: 'Bitcoin' }).first()
  await expect(btc).toContainText('110.00')
  await expect(btc).toContainText('+10.00%')
  await btc.click()
  await expect(page.getByRole('heading', { name: 'Bitcoin' })).toBeVisible()
  for (const r of ['1D', '3Y']) {
    await page.getByRole('button', { name: r, exact: true }).click()
    await expect(page.locator('.chart canvas').first()).toBeVisible()
  }
  for (const s of ['SMA 20', 'Bollinger', 'RSI', 'Drawdown']) await page.getByRole('button', { name: s, exact: true }).click()
  await expect(page.getByRole('heading', { name: 'RSI 14' })).toBeVisible()
  await command(page, '96') // a numbered action of the red bar
  await expect(page.getByRole('heading', { name: 'Candle Chart' })).toBeVisible()
  await expect(page.locator('.chart canvas').first()).toBeVisible()
  await fits(page)
  await page.getByRole('link', { name: 'Back to Markets' }).click()
  await command(page, 'volatility')
  await expect(page.getByRole('heading', { name: 'Cboe Volatility Index' })).toBeVisible()
  await expect(page.locator('.chart canvas').first()).toBeVisible()
  await page.getByText('Sources').click()
  await expect(page.locator('details')).toContainText('PDDL')

  await command(page, 'COMP BTC EURUSD')
  await expect(page.getByRole('heading', { name: 'How closely they move together' })).toBeVisible()
  await expect(page.getByRole('cell', { name: '1.00' })).toHaveCount(2)
  await fits(page)

  await tab(page, 'Companies')
  await command(page, '1') // the number printed beside the first row
  await expect(page.getByRole('cell', { name: 'Revenue', exact: true }).first()).toBeVisible()
  await expect(page.getByRole('heading', { name: /Where the money went/ })).toBeVisible()
  await command(page, 'WDGT DVD')
  await expect(page.getByRole('columnheader', { name: 'DPS' })).toBeVisible()
  await fits(page)
  await tab(page, 'Economy')
  await command(page, 'crv')
  await expect(page.getByText('Par yields', { exact: true })).toBeVisible()
  await page.goBack()
  await page.locator('.list').getByRole('link', { name: 'United Kingdom' }).click()
  await expect(page.getByRole('cell', { name: 'Real GDP growth' })).toBeVisible()

  expect([...new Set(outside)]).toEqual(['api.exchange.coinbase.com'])
  expect(site.filter((u) => u.includes('/engine/'))).toEqual([])
  expect(errors).toEqual([])
})

test('holdings survive a visit, a backup and a restore', async ({ context }) => {
  let page = await open(context)
  await tab(page, 'Portfolio')
  await page.getByLabel('Amount').fill('1,000.5')
  await page.getByLabel(/Price paid/).fill('100')
  await page.getByRole('button', { name: 'Add' }).click()
  await expect(page.locator('.total')).toContainText('110,055.00')
  await expect(page.locator('.total')).toContainText('Total P&L+10,005.00')
  await expect(page.getByRole('heading', { name: /holdings over the past year/ })).toBeVisible()
  await page.close()

  page = await open(context)
  await tab(page, 'Portfolio')
  await expect(page.locator('.total')).toContainText('110,055.00')
  await tab(page, 'More')
  const [saved] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Save a backup' }).click()])
  const backup = await readFile((await saved.path())!)
  page.on('dialog', (d) => void d.accept())
  await page.getByRole('button', { name: 'Erase my data' }).click()
  await tab(page, 'Portfolio')
  await expect(page.getByRole('button', { name: /^Remove/ })).toHaveCount(0)
  await tab(page, 'More')
  await page.getByLabel('Backup file').setInputFiles({ name: 'broken.json', mimeType: 'application/json', buffer: Buffer.from('{}') })
  await page.getByLabel('Backup file').setInputFiles({ name: 'b.json', mimeType: 'application/json', buffer: backup })
  await tab(page, 'Portfolio')
  await expect(page.locator('.total')).toContainText('110,055.00')
})

test('the full version stays available, and asks before loading', async ({ context }) => {
  const page = await open(context)
  await tab(page, 'More')
  await page.getByRole('link', { name: 'Open the full version' }).click()
  await expect(page.getByRole('button', { name: 'Start the full version anyway' })).toBeVisible()
  expect(site.filter((u) => u.includes('/engine/') && !u.endsWith('.json'))).toEqual([])
  await page.getByRole('link', { name: 'Open the light version' }).click()
  await expect(page.locator('.tiles').first()).toBeVisible()
})

test('says so when a file or a source is missing', async ({ context }) => {
  await context.route('**/data/lite/index.json', (r) => r.fulfill({ status: 404 }))
  await context.route('https://api.exchange.coinbase.com/**', (r) => r.abort())
  const page = await open(context)
  await expect(page.getByText('not in the last nightly update')).toBeVisible()
  await expect(page.getByText('Coinbase cannot be reached')).toBeVisible()
})
