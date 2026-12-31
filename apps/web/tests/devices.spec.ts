import { expect, test } from '@playwright/test'

// Even disposable test credentials should stay out of trace archives.
test.use({ trace: 'off' })

test('enroll a computer, display its readings and revoke its token on mobile', async ({
  page,
  request,
}) => {
  const name = 'Office Mac ' + Date.now()
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  const dialog = page.getByRole('dialog')
  const details = page.getByRole('region', { name: 'Device details' })
  await page.goto('/#devices')
  await expect(page.getByRole('heading', { name: 'Devices', exact: true })).toBeVisible()
  await button('Add device').click()
  const field = dialog.getByLabel(/Device name/)
  await field.fill('invalid/name')
  await expect(button('Create token')).toBeDisabled()
  await field.fill(name)
  await button('Create token').click()
  await expect(dialog).toContainText('scripts/device.py --url ' + new URL(page.url()).origin)
  await expect(dialog).not.toContainText('cpd_')
  await button('Show token').click()
  const token = await dialog.getByLabel('Device token').innerText()
  expect(token.startsWith('cpd_')).toBe(true)
  await button('Done').click()
  await expect(page.getByText(token)).toHaveCount(0)
  await expect(details).toContainText('Waiting for the first reading')
  const submit = () =>
    request.post('/api/v1/devices/ingest', {
      headers: { Authorization: 'Bearer ' + token },
      data: { cpu: 12.5, memory: 45, disk: 0 },
    })
  expect((await submit()).status()).toBe(200)
  await expect(details.getByText('online', { exact: true })).toBeVisible({ timeout: 15000 })
  await expect(details).toContainText('12.5%')
  await expect(details).toContainText('45%')
  await expect(details).toContainText('0%')
  const figure = details.getByRole('figure')
  await expect(figure.locator('svg.recharts-surface')).toBeVisible()
  await expect(figure).toContainText('1 point shown')
  await page.setViewportSize({ width: 375, height: 812 })
  await button('Time range, 1 hour').click()
  await page.getByRole('menuitem', { name: '7 days' }).click()
  await expect(button('Time range, 7 days')).toBeVisible()
  await expect(figure).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  await button('Revoke access').click()
  await expect(dialog).toContainText(name)
  await button('Cancel').click()
  await button('Revoke access').click()
  await dialog.getByRole('button', { name: 'Revoke access' }).click()
  await expect(details).toContainText('Access revoked')
  await expect(figure).toBeVisible()
  await expect(button('Revoke access')).toHaveCount(0)
  expect((await submit()).status()).toBe(401)
})

test('the device list recovers after an API error', async ({ page }) => {
  const url = '**/api/v1/devices'
  await page.route(url, (route) => route.fulfill({ status: 503 }))
  await page.goto('/#devices')
  await expect(page.getByRole('alert')).toContainText('Device list unavailable')
  await page.unroute(url)
  await page.getByRole('button', { name: 'Retry', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Add device' })).toBeVisible()
})
