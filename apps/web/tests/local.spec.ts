import { expect, test, type Page, type WebSocketRoute } from '@playwright/test'

function sample(cpu = 11, age = 0, anchor = Date.now()) {
  return {
    time: new Date(anchor - age).toISOString(),
    source: 'local',
    host: 'local',
    cpu,
    memory: 50,
    disk: 25,
    memory_used_bytes: 8 * 2 ** 30,
    memory_total_bytes: 16 * 2 ** 30,
    disk_used_bytes: 64 * 2 ** 30,
    disk_total_bytes: 256 * 2 ** 30,
    uptime_seconds: 90600,
    inbound: 22.5,
    outbound: 1.3,
    latency: null,
    requests: 0,
    error_rate: null,
  }
}

test.beforeEach(async ({ page }) => {
  await page.route('**/api/v1/incidents/local', (route) => route.fulfill({ status: 503 }))
})

async function mockHost(page: Page, age = 0) {
  const fixture = {
    current: sample(11, age),
    socket: undefined as WebSocketRoute | undefined,
    historyCalls: 0,
  }
  await page.route('**/health', (route) =>
    route.fulfill({ json: { status: 'ok', service: 'cloudpulse-api', version: '0.8.0' } }),
  )
  await page.route('**/api/v1/metrics?*', (route) => {
    fixture.historyCalls++
    // Keep history relative to the latest mocked sample even when page startup takes >5s.
    const anchor = Date.parse(fixture.current.time)
    return route.fulfill({
      json: {
        backend: 'sqlite',
        interval_seconds: 5,
        platform: 'macOS',
        samples: [sample(7, 10000, anchor), sample(9, 5000, anchor), fixture.current],
      },
    })
  })
  await page.route('**/api/v1/processes', (route) =>
    route.fulfill({
      json: {
        time: fixture.current.time,
        processes: [
          { pid: 36, name: 'Notes', cpu: 0.3, memory_mib: 1800 },
          { pid: 75, name: 'Safari', cpu: 134, memory_mib: 400 },
          ...Array.from({ length: 20 }, (_, i) => ({
            pid: 100 + i,
            name: 'Helper ' + i,
            cpu: null,
            memory_mib: 20,
          })),
        ],
      },
    }),
  )
  await page.routeWebSocket('**/api/v1/metrics/stream', (socket) => {
    fixture.socket = socket
    socket.send(JSON.stringify(fixture.current))
  })
  await page.goto('/')
  return fixture
}

test('local charts reflect the live feed, pause, backfill and time range', async ({ page }) => {
  const feed = await mockHost(page)
  const cpu = page.getByRole('region', { name: 'CPU utilization' })
  await expect(page.getByRole('button', { name: 'This Mac' })).toBeVisible()
  await expect(page.getByText('SQLite')).toBeVisible()
  await expect(cpu).toContainText('11.0%')
  await expect(page.getByText('Waiting for API traffic')).toBeVisible()
  const toggle = page.getByRole('button', { name: 'Pause updates' })
  await expect(toggle).toHaveText('Live')
  feed.current = sample(44)
  feed.socket!.send(JSON.stringify(feed.current))
  await expect(cpu).toContainText('44.0%')
  await toggle.click()
  feed.current = sample(53)
  await expect(cpu).toContainText('44.0%')
  await page.getByRole('button', { name: 'Resume updates' }).click()
  await expect(cpu).toContainText('53.0%')
  await page.getByRole('button', { name: 'Time range, Last 1 hour' }).click()
  const request = page.waitForRequest('**/api/v1/metrics?host=local&window=7d')
  await page.getByRole('menuitem', { name: 'Last 7 days' }).click()
  await request
  await page.getByRole('link', { name: 'Live Metrics' }).click()
  await expect(page.getByRole('region', { name: 'Disk usage' })).toContainText('25.0%')
  await expect(page.getByRole('region', { name: 'API error rate' })).toContainText(
    'Waiting for API traffic',
  )
})

test('processes are searchable, sortable and paginated snapshots', async ({ page }) => {
  await mockHost(page)
  await page.getByRole('link', { name: 'Processes' }).click()
  const first = page.getByRole('table').locator('tbody tr').first()
  await expect(first).toContainText('Safari')
  await page.getByRole('button', { name: 'Memory', exact: true }).click()
  await expect(first).toContainText('Notes')
  await page.getByRole('button', { name: 'Next page' }).click()
  await expect(page.getByText('Page 2 of 2')).toBeVisible()
  const filter = page.getByRole('searchbox', { name: 'Filter processes' })
  await filter.fill('unknown')
  await expect(page.getByText('No processes match your search.')).toBeVisible()
  await filter.fill('75')
  await page.getByRole('button', { name: 'Inspect Safari PID 75' }).click()
  const dialog = page.getByRole('dialog', { name: 'Safari' })
  await expect(dialog).toContainText('134.0%')
  await expect(dialog).toContainText('read-only')
  await page.keyboard.press('Escape')
  await page.setViewportSize({ width: 320, height: 720 })
  await expect(first).toContainText('PID 75')
  expect(await page.evaluate(() => document.body.scrollWidth)).toBeLessThanOrEqual(320)
})

test('switching sources keeps the simulated fleet independent from real measurements', async ({
  page,
}) => {
  const feed = await mockHost(page)
  await expect(page.getByText('Safari')).toBeVisible()
  await page.getByRole('button', { name: 'Data source, Local host' }).click()
  await page.getByRole('menuitem', { name: /Simulated data/ }).click()
  await expect(page.getByRole('button', { name: /Total servers/ })).toContainText('24')
  await expect(page.getByText('Safari')).toHaveCount(0)
  await expect(page.getByRole('link', { name: 'Processes' })).toHaveCount(0)
  const previous = feed.historyCalls
  await page.reload()
  await expect(page.getByRole('button', { name: 'Data source, Simulated data' })).toBeVisible()
  expect(feed.historyCalls).toBe(previous)
  await page.getByRole('button', { name: 'Data source, Simulated data' }).click()
  // The real sampler keeps running in demo mode. A slow reload can outlive a frozen reading.
  feed.current = sample(11)
  await page.getByRole('menuitem', { name: /Local host/ }).click()
  await expect(page.getByText('Safari')).toBeVisible()
  await expect(page.getByRole('button', { name: /Total servers/ })).toHaveCount(0)
})

test('stale data is labeled, an interrupted stream reopens and catches up', async ({ page }) => {
  const feed = await mockHost(page, 60000)
  await expect(page.getByRole('alert')).toContainText('Readings are stale')
  await expect(page.getByText('Safari')).toHaveCount(0)
  await expect.poll(() => !!feed.socket).toBe(true)
  feed.current = sample(61)
  await feed.socket!.close()
  await expect(page.getByRole('button', { name: 'Pause updates' })).toHaveText('Live', {
    timeout: 10000,
  })
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'CPU utilization' })).toContainText('61.0%')
  await expect(page.getByText('Safari')).toBeVisible()
})

test('unavailable history never substitutes demo readings', async ({ page }) => {
  await page.route('**/health', (route) => route.fulfill({ status: 503 }))
  await page.route('**/api/v1/metrics?*', (route) => route.fulfill({ status: 503 }))
  await page.routeWebSocket('**/api/v1/metrics/stream', (socket) => socket.close())
  await page.goto('/')
  await expect(page.getByText('Local metrics unavailable')).toBeVisible()
  await expect(page.getByRole('region', { name: 'CPU utilization' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Explore simulated data' }).click()
  await expect(page.getByRole('button', { name: /Total servers/ })).toContainText('24')
})
