import { expect, test, type Page } from '@playwright/test'
import type { LocalReport } from '../src/features/anomalies/model'

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true })
const comparison = (page: Page) => page.getByRole('table', { name: 'Detector comparison' })

async function checkWidth(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(0)
}

test('compare both detectors on the API replay and inspect missed faults', async ({ page }) => {
  await page.goto('/#anomalies')
  await expect(button(page, 'Local model')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('heading', { name: 'Disk forecast' })).toBeVisible()
  await button(page, 'Evaluation').click()
  const table = comparison(page)
  await expect(table).toBeVisible({ timeout: 15000 })
  await expect(table.getByRole('row', { name: /Isolation Forest/ })).toContainText('63.53%')
  await expect(table.getByRole('row', { name: /Default rules/ })).toContainText('78.16%')
  await expect(page.getByText(/240 test readings, including 50/)).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Disk forecast' })).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Anomaly score' })).toBeVisible()
  await checkWidth(page)

  await button(page, 'Reading guide').click()
  await expect(page.getByRole('dialog', { name: 'How to read the results' })).toContainText('Precision')
  await page.keyboard.press('Escape')
  await button(page, 'Inspect, All readings').click()
  await page.getByRole('menuitem', { name: 'Model misses' }).click()
  const slider = page.getByRole('slider', { name: 'Inspect reading' })
  await slider.press('Home')
  const first = await slider.inputValue()
  await expect(page.getByRole('heading', { name: 'Reading details' })).toBeVisible()
  await button(page, 'Next reading').click()
  await expect(slider).not.toHaveValue(first)
  await button(page, 'Previous reading').click()
  await expect(slider).toHaveValue(first)

  await page.setViewportSize({ width: 390, height: 844 })
  await expect(table.getByText('78.16%')).toBeVisible()
  await button(page, 'Inspect, Model misses').click()
  await page.getByRole('menuitem', { name: 'False alarms' }).click()
  await expect(button(page, 'Inspect, False alarms')).toBeVisible()
  await checkWidth(page)
})

test('local scores and disk forecast stay separate from synthetic readings on mobile', async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const now = Date.now()
  const ago = (seconds: number) => new Date(now - seconds * 1000).toISOString()
  const report: LocalReport = {
    status: 'ready',
    reason: '',
    minimum: 60,
    train_start: ago(305),
    train_end: ago(10),
    training_count: 60,
    features: ['cpu', 'memory', 'disk'],
    threshold: 0.6,
    last_sample: ago(0),
    points: [
      {
        time: ago(5),
        score: 0.4,
        severity: 'normal',
        readings: { cpu: 15, memory: 64, disk: 87, latency: null, error_rate: null },
        deviations: [],
      },
      {
        time: ago(0),
        score: 0.72,
        severity: 'critical',
        readings: { cpu: 99, memory: 64, disk: 87, latency: null, error_rate: null },
        deviations: [{ feature: 'cpu', value: 99, median: 15, low: 9, high: 29 }],
      },
    ],
    disk_rule_enabled: false,
    forecast: {
      status: 'forecast',
      reason: 'Disk use is rising.',
      current: 87,
      threshold: 90,
      daily_change: 1,
      estimated_at: ago(-3 * 86400),
      validated_error: 0.1,
      observed_hours: 48,
      points: 48,
    },
  }
  await page.route('**/api/v1/anomalies/local', (route) => route.fulfill({ json: report }))
  await page.goto('/#anomalies')
  await expect(page.getByText('Estimated crossing')).toBeVisible()
  await expect(page.getByText(/90% threshold.*Alert disabled/)).toBeVisible()
  await expect(page.getByText('Latest score').locator('..')).toContainText('0.720')
  await checkWidth(page)
  await button(page, 'Inspect, All readings').click()
  await expect(page.getByRole('menuitem', { name: 'Model misses' })).toHaveCount(0)
  await page.getByRole('menuitem', { name: 'Model flags' }).click()
  await expect(button(page, 'Inspect, Model flags')).toBeVisible()
  await button(page, 'Evaluation').click()
  await expect(comparison(page)).toBeVisible({ timeout: 15000 })
  await expect(page.getByText('Estimated crossing')).toHaveCount(0)
  await button(page, 'Local model').click()
  await expect(page.getByText('Estimated crossing')).toBeVisible()
  await expect(comparison(page)).toHaveCount(0)
})

test('an empty baseline recovers from an unavailable API without inventing scores', async ({ page }) => {
  let offline = true
  await page.route('**/api/v1/anomalies/local', (route) => {
    if (offline) return route.fulfill({ status: 503 })
    const report: LocalReport = {
      status: 'warming',
      reason: 'Collecting CPU, memory and disk readings.',
      minimum: 60,
      training_count: 3,
      threshold: null,
      features: [],
      train_start: null,
      train_end: null,
      last_sample: new Date().toISOString(),
      points: [],
      disk_rule_enabled: true,
      forecast: {
        status: 'insufficient',
        reason: 'Collect more readings.',
        threshold: 90,
        current: 49,
        daily_change: null,
        estimated_at: null,
        validated_error: null,
        observed_hours: 0,
        points: 1,
      },
    }
    return route.fulfill({ json: report })
  })
  await page.goto('/#anomalies')
  await expect(page.getByText(/Analysis unavailable/)).toBeVisible()
  offline = false
  await expect(page.getByText('Learning your baseline')).toBeVisible({ timeout: 12000 })
  await expect(page.getByRole('progressbar', { name: 'Baseline readings' })).toHaveAttribute(
    'value',
    '3',
  )
  await expect(page.getByRole('slider', { name: 'Inspect reading' })).toHaveCount(0)
  await button(page, 'View evaluation').click()
  await expect(comparison(page)).toBeVisible({ timeout: 15000 })
})
