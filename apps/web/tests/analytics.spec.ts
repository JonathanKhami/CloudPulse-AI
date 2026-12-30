import { readFile } from 'node:fs/promises'
import { expect, test } from '@playwright/test'

test('export exactly the selected service and UTC dates after exploring forecasts', async ({ page }) => {
  test.setTimeout(60_000)
  const button = (name: string | RegExp) =>
    page.getByRole('button', { name, exact: typeof name === 'string' })
  await page.goto('/#analytics')
  const table = page.getByRole('table', { name: 'Service reliability' })
  await expect(table.getByRole('rowheader')).toHaveCount(3)
  await expect(page.getByText('Backtest', { exact: true })).toBeVisible()
  await button('Performance metric, CPU usage').click()
  await page.getByRole('menuitem', { name: 'Memory usage' }).click()
  await expect(button('Performance metric, Memory usage')).toBeVisible()
  await button('Service, All services').click()
  await page.getByRole('menuitem', { name: 'worker' }).click()
  await expect(table.getByRole('rowheader')).toHaveText(['worker'])
  await button(/^Date range,/).click()
  await page.getByLabel('Start date').fill('2026-03-29')
  await page.getByLabel('End date').fill('2026-03-20')
  await expect(button('Apply dates')).toBeDisabled()
  await page.getByLabel('End date').fill('2026-03-30')
  await button('Apply dates').click()
  await expect(button('Date range, 2026-03-29 to 2026-03-30')).toBeVisible()
  await expect(page.getByText(/Need 6 consecutive/)).toBeVisible()
  const download = page.waitForEvent('download')
  await button('Download CSV').click()
  const file = await download
  expect(file.suggestedFilename()).toBe('cloudpulse-example-worker-2026-03-29-2026-03-30.csv')
  const rows = (await readFile(await file.path(), 'utf8')).trim().split(/\r?\n/)
  expect(rows).toHaveLength(3)
  expect(rows[1]).toMatch(/^example,worker,2026-03-29,/)
  expect(rows[2]).toMatch(/^example,worker,2026-03-30,/)
  await page.setViewportSize({ width: 320, height: 800 })
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBe(0)
  await page
    .getByRole('group', { name: 'Report source' })
    .getByRole('button', { name: 'Local host' })
    .click()
  await expect(table.getByRole('rowheader')).toHaveText(['local'])
  await expect(button(/^Service,/)).toHaveCount(0)
})

test('a failed analytics request offers a retry and cannot export stale data', async ({ page }) => {
  let unavailable = true
  await page.route('**/api/v1/analytics?*', (route) =>
    unavailable ? route.fulfill({ status: 503 }) : route.continue(),
  )
  await page.goto('/#analytics')
  await expect(page.getByRole('heading', { name: 'Report unavailable' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Download CSV' })).toBeDisabled()
  unavailable = false
  await page.getByRole('button', { name: 'Retry', exact: true }).click()
  await expect(page.getByRole('table', { name: 'Service reliability' })).toBeVisible()
})
