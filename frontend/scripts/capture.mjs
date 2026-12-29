import { chromium } from '@playwright/test'
import { mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const browser = await chromium.launch()
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 940 },
    deviceScaleFactor: 2,
    offline: true,
  })
  await page.goto(pathToFileURL(resolve('../standalone/SchemaRelay.html')).href)
  await page.locator('.generation').waitFor()
  await page.evaluate(() => document.fonts.ready)
  await mkdir('../docs/assets', { recursive: true })
  await page.screenshot({ path: '../docs/assets/trace.png', fullPage: true, animations: 'disabled' })
} finally {
  await browser.close()
}
