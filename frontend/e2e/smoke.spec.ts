import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

const PAGES = [
  { path: '/', heading: 'Overview' },
  { path: '/news', heading: 'News Feed' },
  { path: '/keywords', heading: 'Keyword Monitoring' },
  { path: '/analytics', heading: 'Analytics' },
  { path: '/reports', heading: 'AI Reports' },
  { path: '/search', heading: 'AI Search' },
  { path: '/sources', heading: 'Sources' },
  { path: '/logs', heading: 'Automation Logs' },
]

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

test('AI search answers from collected articles and labels the mode', async ({ page }) => {
  await page.goto('/search')
  await page.getByLabel('Your question').fill('ეკონომიკა')
  await page.getByRole('button', { name: 'Ask' }).click()
  await expect(
    page.getByText(/Search results — no generated answer|AI-generated answer|Not enough information/),
  ).toBeVisible()
})

test('unknown routes show a not-found page', async ({ page }) => {
  await page.goto('/definitely-not-a-page')
  await expect(page.getByRole('heading', { name: 'Page not found' })).toBeVisible()
})
