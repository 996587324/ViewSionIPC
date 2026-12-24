// Optional browser smoke test. Set PLAYWRIGHT_PACKAGE_PATH and WORKCELL_PREVIEW_URL.
const { chromium } = require(process.env.PLAYWRIGHT_PACKAGE_PATH || 'playwright')
const fs = require('node:fs/promises')
const path = require('node:path')
const assert = require('node:assert/strict')

async function main() {
  const browser = await chromium.launch({ headless: true, channel: 'chromium', executablePath: process.env.PLAYWRIGHT_EXECUTABLE })
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } })
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  const sample = {
    id: 'a'.repeat(32), record_id: 'b'.repeat(32), revision: 1, status: 'submitted', editor: 'operator', reviewer: null,
    classes: ['screw'], reason: 'missed', labels: [{ class_id: 0, x: 160, y: 120, width: 128, height: 72 }],
    metadata: {
      product: 'AC-A', station: 'S01', product_code: 'AC-0001', verdict: 'NG', message: '安装位数量异常', reason: 'abnormal',
      width: 640, height: 480, captured_at: '2026-11-06T08:00:00Z', recipe_version: 1, model_labels: ['screw'],
      predictions: [{ class_id: 0, label: 'screw', confidence: .85, x: 160, y: 120, width: 128, height: 72 }]
    }
  }
  let saved
  const image = await fs.readFile(process.env.WORKCELL_TEST_IMAGE)
  await page.route('**/api/**', async route => {
    const request = route.request(), url = new URL(request.url()), resource = url.pathname.replace(/^\/api/, '')
    let value = {}
    if (resource === '/auth/me') value = { username: 'admin', role: 'admin' }
    else if (resource === '/health') value = { status: 'healthy' }
    else if (resource === '/edge/devices') value = [{ id: 'c'.repeat(32), name: '空调螺丝检测工位', product: 'AC-A', station: 'S01', enabled: 1, report: '{}' }]
    else if (resource === '/edge/releases') value = []
    else if (resource === '/tasks') value = { tasks: [] }
    else if (resource === '/models') value = { models: [] }
    else if (resource === '/edge/samples') value = [sample]
    else if (resource.endsWith('/image')) return route.fulfill({ status: 200, contentType: 'image/png', body: image })
    else if (resource.endsWith('/annotation')) { saved = request.postDataJSON(); value = { revision: 2, status: 'draft' } }
    else if (resource.startsWith('/edge/samples/')) value = sample
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(value) })
  })
  const output = process.env.WORKCELL_SCREENSHOTS
  await fs.mkdir(output, { recursive: true })
  try {
    await page.goto(`${process.env.WORKCELL_PREVIEW_URL || 'http://127.0.0.1:4174'}/workcells`)
    await page.getByRole('heading', { name: '工位联动', exact: true }).waitFor()
    await page.waitForTimeout(350)
    await page.screenshot({ path: path.join(output, 'workcells.png'), fullPage: true })
    await page.getByRole('tab', { name: '现场样本与复核' }).click()
    await page.getByRole('button', { name: '查看', exact: true }).click()
    await page.getByRole('dialog').waitFor()
    await page.waitForTimeout(350)
    await page.screenshot({ path: path.join(output, 'review.png'), fullPage: true })
    await page.getByRole('button', { name: '进入标注编辑器' }).click()
    await page.getByText('现场样本 ·', { exact: false }).waitFor()
    await page.locator('canvas').waitFor()
    await page.waitForFunction(() => document.querySelector('canvas')?.width === 640)
    await page.getByRole('button', { name: '保存到平台', exact: true }).click()
    await page.waitForFunction(() => document.body.innerText.includes('标注已保存到平台'))
    assert.deepEqual(saved.boxes, sample.labels)
    assert.deepEqual(saved.classes, ['screw'])
    assert.equal(saved.revision, 1)
    await page.screenshot({ path: path.join(output, 'annotation.png'), fullPage: true })
    assert.deepEqual(errors, [])
    console.log('PASS browser workcell navigation, sample review, editor load, original-pixel save and page errors')
  } finally { await browser.close() }
}
main().catch(error => { console.error(error); process.exitCode = 1 })
