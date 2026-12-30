import { readFile } from 'node:fs/promises'
import { expect, test, type Page } from '@playwright/test'

const button = (page: Page, name: string | RegExp) =>
  page.getByRole('button', { name, exact: typeof name === 'string' })
async function csv(page: Page) {
  const download = page.waitForEvent('download')
  await button(page, 'Export CSV').click()
  const file = await download
  const rows = (await readFile(await file.path(), 'utf8')).trim().split(/\r?\n/)
  return { name: file.suggestedFilename(), rows }
}

test('compare daily and monthly exports and audit the sample estimate', async ({ page }) => {
  test.setTimeout(90_000)
  await page.goto('/#costs')
  const main = page.getByRole('main')
  await expect(main).toContainText('$9,648.28', { timeout: 15000 })
  await expect(main).toContainText('$788.27')
  await button(page, 'View seven-day spend forecast').click()
  await expect(page.getByRole('dialog')).toContainText('$1.91')
  await page.keyboard.press('Escape')
  await button(page, 'Underused').click()
  await expect(page.getByRole('button', { name: /^Inspect / })).toHaveCount(3)
  await button(page, 'Inspect worker-stage-02').click()
  await expect(page.getByRole('dialog')).toContainText('$317.24')
  await page.keyboard.press('Escape')
  await button(page, 'Filter by Amazon EC2').click()
  await expect(page.getByRole('combobox', { name: 'Service' })).toHaveValue('Amazon EC2')
  await button(page, /^Date range,/).click()
  await button(page, 'Last 30 days').click()
  await button(page, 'Apply dates').click()
  await expect(main).toContainText('$1,178.53')
  await expect(button(page, 'View seven-day spend forecast')).toBeDisabled()
  const daily = await csv(page)
  expect(daily.name).toBe('cloudpulse-costs-example-daily-2026-04-01-2026-04-30.csv')
  expect(daily.rows).toHaveLength(31)
  expect(
    daily.rows.slice(1).reduce((sum, row) => sum + Math.round(100 * Number(row.split(',')[2])), 0),
  ).toBe(117853)
  await button(page, 'Monthly').click()
  const monthly = await csv(page)
  expect(monthly.rows).toEqual(['monthly,Amazon EC2 ($),Total costs ($)', '2026-04,1178.53,1178.53'])
})

test('import a Cost Explorer file, reject inconsistent totals, clear even when offline', async ({
  page,
}) => {
  test.setTimeout(75_000)
  await page.setViewportSize({ width: 320, height: 760 })
  await page.goto('/#costs')
  await expect(button(page, 'Import CSV')).toBeEnabled({ timeout: 15000 })
  await button(page, 'Import CSV').click()
  const picker = page.getByLabel(/Billing CSV ·/)
  async function upload(text: string) {
    await picker.setInputFiles({ name: 'bill.csv', mimeType: 'text/csv', buffer: Buffer.from(text) })
    await button(page, 'Analyze CSV').click()
  }
  const header = 'Service,Amazon S3($),Usage($),Total costs($)\n'
  await upload(header + '2026-04-01,5.20,0.40,30')
  await expect(page.getByRole('alert')).toContainText('does not match')
  await upload(header + '2026-04-01,5.20,0.40,5.60')
  await expect(page.getByText('Imported CSV')).toBeVisible()
  await expect(page.getByRole('main')).toContainText('$5.60')
  await expect(page.getByText('No utilization data')).toBeVisible()
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBe(0)
  await button(page, 'Import CSV').click()
  await upload('date,service,resource,cost_usd,cpu_pct,memory_pct\n2026-04-01,EC2,worker-1,22,10,30')
  await expect(page.getByText('Needs complete history')).toBeVisible()
  await expect(button(page, 'Inspect worker-1')).toBeVisible()
  await page.route('**/api/v1/costs/report', (route) => route.fulfill({ status: 503 }))
  await button(page, 'Clear import').click()
  await expect(page.getByRole('alert')).toContainText('unavailable')
  await expect(page.getByRole('main')).not.toContainText('worker-1')
  await expect(button(page, 'Export CSV')).toBeDisabled()
  await page.unroute('**/api/v1/costs/report')
  await button(page, 'Retry').click()
  await expect(page.getByText('Sample AWS bill')).toBeVisible()
})
