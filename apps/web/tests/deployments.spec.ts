import { expect, test } from '@playwright/test'

test('identify a rejected analytics filter from its actual trace on mobile', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  await page.goto('/#deployments')
  await expect(page.getByText('No releases recorded')).toBeVisible()
  const response = page.waitForResponse((r) => r.url().endsWith('/analytics?metric=invalid'))
  await page.getByRole('button', { name: 'Run trace check' }).click()
  const rejection = await response
  expect(rejection.status()).toBe(422)
  const id = await rejection.headerValue('x-trace-id')
  expect(id).toMatch(/^[0-9a-f]{32}$/)
  await expect(page.getByText(/Trace matched/)).toBeVisible()
  await expect(page.getByText(id!)).toBeVisible()
  await expect(page.getByLabel('Errors only')).toBeChecked()
  await page
    .getByRole('button', { name: /422 GET \/api\/v1\/analytics/ })
    .first()
    .click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText(id!)
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
})

test('show a verified rollback and require sign-in again after viewer logout', async ({ page }) => {
  let role: string | null = null
  let traceRequested = false
  await page.route('**/api/v1/auth/*', (route) => {
    const req = route.request()
    if (req.url().endsWith('/login')) {
      if (req.headers()['authorization'] !== 'Bearer example-viewer')
        return route.fulfill({ status: 401 })
      role = 'viewer'
    }
    if (req.url().endsWith('/logout')) role = null
    return route.fulfill({ json: { required: true, role } })
  })
  const revision = 'a'.repeat(40)
  const service = 'cloudpulse-api'
  await page.route('**/api/v1/releases', (route) =>
    route.fulfill({
      json: {
        service,
        revision,
        events: [{ service, revision, action: 'rollback', id: 1, time: '2026-04-28T18:22:00Z' }],
      },
    }),
  )
  await page.route('**/api/v1/observability/traces', (route) => {
    traceRequested = true
    return route.abort()
  })
  await page.goto('/#deployments')
  const token = page.getByLabel('Access token')
  const login = page.getByRole('button', { name: 'Sign in' })
  await token.fill('wrong')
  await login.click()
  await expect(page.getByRole('alert')).toContainText('Sign-in failed')
  await expect(token).toHaveValue('')
  await token.fill('example-viewer')
  await login.click()
  await expect(page.getByText('Rolled back')).toBeVisible()
  await expect(page.getByText(revision, { exact: true })).toBeVisible()
  expect(traceRequested).toBe(false)
  await expect(page.getByText('Run trace check')).toHaveCount(0)
  await page.getByRole('link', { name: 'Devices', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Devices', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Add device' })).toHaveCount(0)
  await page.getByRole('link', { name: 'Failure Simulator' }).click()
  await expect(page.getByText(/Viewer access/)).toBeVisible()
  await page.getByRole('button', { name: 'User menu' }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(token).toBeVisible()
})
