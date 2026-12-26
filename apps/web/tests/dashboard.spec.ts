import { expect, test } from '@playwright/test'

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => sessionStorage.setItem('source', 'simulated'))
  // Keep browser tests independent of the API process and Docker.
  await page.route('**/health', (route) =>
    route.fulfill({
      json: { status: 'ok', service: 'cloudpulse-api', version: '0.1.0' },
    }),
  )
})

test('environment and time controls change the charts, including an expanded chart', async ({
  page,
}) => {
  await page.goto('/')
  await expect(page.getByText('API connected')).toBeVisible()
  await page.getByRole('button', { name: 'Pause updates' }).click()
  for (const name of ['CPU utilization', 'Memory usage', 'Network traffic', 'API response time']) {
    const chart = page.getByRole('region', { name })
    await expect(chart.locator('.recharts-area-curve').first()).toBeVisible()
  }

  const network = page.getByRole('region', { name: 'Network traffic' })
  const series = network.locator('.recharts-area-curve')
  await expect(series).toHaveCount(2)
  const allServers = await series.first().getAttribute('d')
  await page.getByRole('button', { name: 'Environment, All environments' }).click()
  await page.getByRole('menuitem', { name: 'Staging' }).click()
  await expect(page.getByRole('button', { name: /Total servers/ })).toContainText('6')
  await expect(series.first()).not.toHaveAttribute('d', allServers!)

  await page.getByRole('button', { name: 'Time range, Last 1 hour' }).click()
  await page.getByRole('menuitem', { name: 'Last 7 days' }).click()
  await expect(network.getByText(/^[A-Z][a-z]{2} \d{1,2}$/).first()).toBeVisible()
  await network.getByRole('button', { name: 'Expand Network traffic' }).click()
  const expanded = page.getByRole('dialog', { name: 'Network traffic' })
  await expect(expanded.getByText(/Outbound · Min/)).toBeVisible()
  await expanded.getByRole('button', { name: 'Time range, Last 7 days' }).click()
  await page.getByRole('menuitem', { name: 'Last 15 minutes' }).click()
  await expanded.locator('.recharts-surface').hover()
  await expect(expanded.locator('.recharts-tooltip-wrapper')).toContainText(/Outbound.*Mbps/)
  await page.keyboard.press('Escape')
  await expect(expanded).toBeHidden()
  await expect(page.getByRole('button', { name: 'Time range, Last 15 minutes' })).toBeVisible()
})

test('pausing freezes simulated history and resuming advances it', async ({ page }) => {
  await page.clock.install()
  await page.goto('/')
  await page.getByRole('button', { name: 'Pause updates' }).click()
  const trace = page.getByRole('region', { name: 'CPU utilization' }).locator('.recharts-area-curve')
  await expect(trace).toBeVisible()
  const frozen = await trace.getAttribute('d')
  await page.clock.fastForward(60_000)
  await expect(trace).toHaveAttribute('d', frozen!)
  await page.getByRole('button', { name: 'Refresh metrics' }).click()
  await expect(trace).not.toHaveAttribute('d', frozen!)
  await page.getByRole('button', { name: 'Resume updates' }).click()
  const resumed = await trace.getAttribute('d')
  await page.clock.fastForward(60_000)
  await expect(trace).not.toHaveAttribute('d', resumed!)
})

test('the demo and global search remain available when the API is down', async ({ page }) => {
  await page.route('**/health', (route) => route.fulfill({ status: 503 }))
  await page.goto('/')
  await expect(page.getByText('API offline')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Memory usage' })).toBeVisible()
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  const search = page.getByRole('searchbox', { name: 'Search CloudPulse' })
  await search.fill('INC-0000')
  await expect(page.getByText(/No results/)).toBeVisible()
  await search.fill('INC-1040')
  await expect(page.getByRole('dialog').getByRole('button', { name: /Memory pressure/ })).toBeVisible()
  await search.press('Enter')
  await expect(page.getByRole('dialog', { name: 'Memory pressure' })).toContainText('Staging')
})

test('infrastructure filters, empty results, sorting and linked incident details', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: 'Infrastructure' }).click()
  const table = page.getByRole('table', { name: 'Infrastructure status' })
  await expect(table.getByRole('rowheader')).toHaveCount(24)
  await table.getByRole('button', { name: 'Server name' }).click()
  await expect(table.getByRole('rowheader').first()).toHaveText('api-dev-01')
  await page.getByRole('combobox', { name: 'Filter by status' }).selectOption('Critical')
  await expect(table.getByRole('rowheader')).toHaveCount(1)
  await page.getByRole('searchbox', { name: 'Search servers' }).fill('worker')
  await expect(page.getByText(/No servers match/)).toBeVisible()
  await page.getByRole('button', { name: 'Clear filters' }).click()
  await expect(table.getByRole('rowheader')).toHaveCount(24)
  await table.getByRole('button', { name: 'api-prod-01' }).press('Enter')
  const server = page.getByRole('dialog', { name: 'api-prod-01' })
  await expect(server.getByText('30-day uptime')).toBeVisible()
  await server.getByRole('button', { name: 'High CPU utilization' }).click()
  const incident = page.getByRole('dialog', { name: 'High CPU utilization' })
  await expect(incident).toContainText('INC-1042')
  await expect(incident).toContainText('Investigating')
  await incident.getByRole('button', { name: 'api-prod-01' }).click()
  await expect(server).toBeVisible()
})

test('sidebar navigation shows the correct phase for each planned page', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Collapse sidebar' }).click()
  await page.getByRole('button', { name: 'Expand sidebar' }).click()
  for (const [name, phase] of Object.entries({
    'AI Assistant': 5,
    'Anomaly Detection': 4,
    'Cost Optimization': 6,
    Analytics: 6,
  })) {
    await page.getByRole('link', { name }).click()
    await expect(page.getByRole('main')).toContainText(new RegExp('Phase ' + phase, 'i'))
  }
  await page.getByRole('link', { name: 'Overview' }).click()
  await expect(page.getByRole('heading', { name: 'Recent incidents' })).toBeVisible()
})

test('preferences carry through navigation and summary cards open a filtered list', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: 'Settings' }).click()
  await page.getByRole('button', { name: 'Environment, All environments' }).click()
  await page.getByRole('menuitem', { name: 'Staging' }).click()
  await page.getByRole('button', { name: 'Pause updates' }).click()
  await page.getByRole('link', { name: 'Overview' }).click()
  await expect(page.getByRole('button', { name: 'Resume updates' })).toBeVisible()
  await page.getByRole('button', { name: /Healthy servers/ }).click()
  await expect(page.getByRole('combobox', { name: 'Filter by status' })).toHaveValue('Healthy')
  await expect(page.getByRole('rowheader')).toHaveCount(5)
  await page.goBack()
  await page.getByRole('button', { name: /Active incidents/ }).click()
  await expect(page.getByRole('button', { name: 'Filter incidents, Active' })).toBeVisible()
  await expect(page.getByRole('button', { name: /Memory pressure/ })).toBeVisible()
  await page.getByRole('link', { name: 'Settings' }).click()
  await page.getByRole('button', { name: 'Restore defaults' }).click()
  await expect(page.getByRole('button', { name: 'Environment, All environments' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Pause updates' })).toBeVisible()
})

test('mobile navigation opens the incident history without widening the page', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 })
  await page.goto('/')
  await expect(page.getByRole('table', { name: 'Infrastructure status' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
  await page.getByRole('button', { name: 'Open navigation' }).click()
  await page.getByRole('link', { name: 'Incidents' }).click()
  await page.getByRole('button', { name: /Filter incidents/ }).click()
  await page.getByRole('menuitem', { name: 'Resolved' }).click()
  await expect(page.getByRole('button', { name: /High CPU utilization/ })).toHaveCount(0)
  await page.getByRole('button', { name: /Network throughput spike/ }).click()
  await expect(page.getByRole('dialog')).toContainText('INC-1039')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
})

test('expanded chart focuses the title and closes on a single Escape', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Expand CPU utilization' }).click()
  const modal = page.getByRole('dialog', { name: 'CPU utilization' })
  await expect(modal.getByRole('heading')).toBeFocused()
  await modal.locator('.recharts-surface').hover()
  await expect(modal.locator('.recharts-tooltip-wrapper')).toContainText('CPU utilization')
  await page.keyboard.press('Escape')
  await expect(modal).toBeHidden()
})
