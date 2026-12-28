import { readFile } from 'node:fs/promises'
import { expect, test, type Page } from '@playwright/test'

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true })
const heading = (page: Page, name: string) => page.getByRole('heading', { name, exact: true })

async function ask(page: Page, question: string) {
  await page.getByLabel('Ask about this incident').fill(question)
  await button(page, 'Ask').click()
}

async function checkWidth(page: Page) {
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth))
    .toBeLessThanOrEqual(0)
}

test('inspect a verified opening log and download the cited duration report', async ({ page }) => {
  test.setTimeout(60_000)
  await page.goto('/#assistant')
  await expect(button(page, 'Example')).toHaveAttribute('aria-pressed', 'true')
  for (const title of ['Service outage', 'Timeline', 'Possible causes', 'Next checks', 'Sources']) {
    await expect(heading(page, title)).toBeVisible()
  }
  await button(page, 'View source 2').first().click()
  const dialog = page.getByRole('dialog', { name: 'SIM-0001 · Opened' })
  await expect(dialog).toContainText('09:00:02 UTC')
  await expect(dialog).toContainText('incident opened at 0% after 2 consecutive readings')
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await ask(page, 'How long did it last?')
  const answer = 'The incident closed 15 seconds after the first breach.'
  await expect(page.getByRole('main')).toContainText(answer)
  const download = page.waitForEvent('download')
  await button(page, 'Download report').click()
  const file = await download
  expect(file.suggestedFilename()).toBe('cloudpulse-example-SIM-0001.md')
  const text = await readFile(await file.path(), 'utf8')
  expect(text).toContain(answer + ' [1]')
  expect(text).toContain('[2] SIM-0001 · Opened')
  expect(text).toContain('## Sources')
})

test('reject a command and switch away from the example on a narrow phone', async ({ page }) => {
  test.setTimeout(60_000)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/#assistant')
  await expect(heading(page, 'Timeline')).toBeVisible()
  await checkWidth(page)
  await page.setViewportSize({ width: 320, height: 760 })
  await checkWidth(page)
  await ask(page, 'Restart the worker')
  await expect(page.getByRole('main')).toContainText('It cannot run commands')
  await checkWidth(page)

  // The operations tests can add sandbox records in another Playwright worker.
  const catalog = page.waitForResponse('**/api/v1/assistant/sandbox/incidents')
  await button(page, 'Sandbox').click()
  const data = await (await catalog).json()
  expect(data.source).toBe('sandbox')
  await expect(button(page, 'Sandbox')).toHaveAttribute('aria-pressed', 'true')
  if (data.incidents.length === 0) {
    await expect(heading(page, 'No sandbox incidents yet')).toBeVisible()
    await expect(page.getByRole('link', { name: 'Open Failure Simulator' })).toHaveAttribute(
      'href',
      '#simulator',
    )
    await expect(heading(page, 'Timeline')).toHaveCount(0)
  } else {
    await expect(page.getByRole('combobox', { name: /Incident/ })).toHaveValue(data.incidents[0].id)
  }
  await expect(page.getByRole('main')).not.toContainText('It cannot run commands')
  await checkWidth(page)
  await button(page, 'Example').click()
  await expect(heading(page, 'Timeline')).toBeVisible()
})

test('local drafting is opt-in and a fallback is visibly labeled', async ({ page }) => {
  let modelCalls = 0
  await page.route('**/api/v1/assistant/example/report', async (route) => {
    const body = route.request().postDataJSON()
    if (!body.use_model) return route.continue()
    modelCalls++
    // Exercise the UI without contacting any model installed on this machine.
    const response = await route.fetch({ postData: { ...body, use_model: false } })
    const data = await response.json()
    await route.fulfill({
      json: {
        ...data,
        mode: 'fallback',
        notices: ['Local AI was unavailable. Showing the evidence report instead.'],
      },
    })
  })
  await page.goto('/#assistant')
  await expect(heading(page, 'Timeline')).toBeVisible()
  expect(modelCalls).toBe(0)
  await button(page, 'Draft with local AI').click()
  await expect(page.getByRole('main')).toContainText('Evidence fallback')
  await expect(page.getByRole('main')).toContainText('Local AI was unavailable.')
  expect(modelCalls).toBe(1)
  await expect(button(page, 'View source 2').first()).toBeVisible()
})
