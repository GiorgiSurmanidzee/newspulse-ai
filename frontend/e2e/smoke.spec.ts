import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

const PAGES = [
  { path: '/', heading: 'Overview' },
  { path: '/news', heading: 'News Feed' },
  { path: '/stories', heading: 'Story Intelligence' },
  { path: '/keywords', heading: 'Keyword Monitoring' },
  { path: '/analytics', heading: 'Analytics' },
  { path: '/reports', heading: 'AI Reports' },
  { path: '/search', heading: 'AI Search' },
  { path: '/sources', heading: 'Sources' },
  { path: '/logs', heading: 'Automation Logs' },
]

// The interface defaults to Georgian; most checks run in English, one in Georgian.
test.beforeEach(async ({ page }, info) => {
  if (!info.title.includes('Georgian')) await page.addInitScript(() => localStorage.setItem('newspulse.lang.v1', 'en'))
})

function trackErrors(page: Page) {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  return errors
}

for (const { path, heading } of PAGES) {
  test(`${heading} loads real data without errors or a11y violations`, async ({ page }) => {
    const errors = trackErrors(page)
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible()
    // Wait for data: loading skeletons gone and no error block.
    await expect(page.locator('[aria-busy="true"][role="status"]')).toHaveCount(0)
    await expect(page.getByRole('alert').filter({ hasText: 'Could not load' })).toHaveCount(0)
    const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag22aa']).analyze()
    expect(results.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([])
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    expect(overflow).toBeLessThanOrEqual(0)
    expect(errors).toEqual([])
  })
}

test('news feed filters and opens an article', async ({ page }) => {
  await page.goto('/news')
  const first = page.locator('article h3 a').first()
  await expect(first).toBeVisible()
  const title = await first.textContent()
  await first.click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(title ?? '')
  await expect(page.getByRole('link', { name: /Read the full article at/ })).toHaveAttribute('target', '_blank')
})

test('story intelligence: sidebar, list and a story with timeline and comparison', async ({ page }) => {
  const errors = trackErrors(page)
  await page.goto('/news')
  if (test.info().project.name === 'mobile') await page.getByRole('button', { name: 'Toggle navigation' }).click()
  await page.getByRole('link', { name: 'Story Intelligence' }).filter({ visible: true }).first().click()
  await expect(page.getByRole('heading', { level: 1, name: 'Story Intelligence' })).toBeVisible()
  // Include single-publisher stories so the check does not depend on today's news.
  await page.getByLabel('Only stories covered by two or more publishers').click()
  const first = page.locator('article h3 a').first()
  await expect(first).toBeVisible()
  await first.click()
  await expect(page).toHaveURL(/\/stories\/\d+$/)
  await expect(page.getByRole('heading', { level: 2, name: 'Coverage timeline' })).toBeVisible()
  await expect(page.getByRole('heading', { level: 2, name: 'How publishers covered it' })).toBeVisible()
  await expect(page.getByRole('heading', { level: 2, name: 'AI analysis' })).toBeVisible()
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0)
  const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag22aa']).analyze()
  expect(results.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([])
  await page.setViewportSize({ width: 375, height: 800 })
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(0)
  expect(errors).toEqual([])
})

test('AI search answers from collected articles and labels the mode', async ({ page }) => {
  await page.goto('/search')
  await page.getByLabel('Your question').fill('ეკონომიკა')
  await page.getByRole('button', { name: 'Ask' }).click()
  await expect(
    page.getByText(/Search results, no generated answer|AI-generated answer|Not enough information/),
  ).toBeVisible()
})

test('unknown routes show a not-found page', async ({ page }) => {
  await page.goto('/definitely-not-a-page')
  await expect(page.getByRole('heading', { name: 'Page not found' })).toBeVisible()
})

test('Georgian is the default language and can be switched to English', async ({ page }) => {
  const errors = trackErrors(page)
  await page.goto('/')
  await expect(page.locator('html')).toHaveAttribute('lang', 'ka')
  await expect(page.getByRole('heading', { level: 2, name: 'ბოლო სტატიები' })).toBeVisible()
  await expect(page.locator('[aria-busy="true"][role="status"]')).toHaveCount(0)
  const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag22aa']).analyze()
  expect(results.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([])
  await page.getByRole('button', { name: 'English', exact: true }).filter({ visible: true }).first().click()
  await expect(page.getByRole('heading', { level: 2, name: 'Latest articles' })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('lang', 'en')
  expect(errors).toEqual([])
})

test('quick search opens from the top bar and with Ctrl+K', async ({ page }) => {
  const errors = trackErrors(page)
  await page.goto('/')
  await page.getByRole('button', { name: 'Open quick search' }).click()
  const input = page.getByPlaceholder('Type a page, keyword or search term…')
  await expect(input).toBeVisible()
  await input.fill('analytics')
  await page.getByRole('option', { name: 'Analytics', exact: true }).click()
  await expect(page).toHaveURL(/\/analytics$/)
  await page.keyboard.press('Control+k')
  await expect(input).toBeVisible()
  await input.fill('inflation')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/(news\?q=inflation|keywords\?k=)/)
  expect(errors).toEqual([])
})

test('automation logs sort across all runs via the API', async ({ page }) => {
  await page.goto('/logs')
  const header = page.getByRole('columnheader', { name: /Duration/ })
  await header.getByRole('button').click()
  await expect(page).toHaveURL(/sort=duration_ms/)
  await expect(header).toHaveAttribute('aria-sort', /ascending|descending/)
  await expect(page.getByRole('columnheader', { name: /Started/ })).not.toHaveAttribute('aria-sort', /.+/)
})
