import assert from 'node:assert/strict'
import path from 'node:path'
import test from 'node:test'
import { resolveConfig } from 'vite'

test('开发缓存独立于默认预览缓存和生产构建，包含视觉调试注入的控件样式', async () => {
  const development = await resolveConfig({ mode: 'development' }, 'serve')
  const build = await resolveConfig({ mode: 'development' }, 'build')
  const preview = await resolveConfig({ configFile: false }, 'serve')
  assert.notEqual(development.cacheDir, preview.cacheDir)
  assert.notEqual(development.cacheDir, build.cacheDir)
  assert.ok(path.resolve(development.cacheDir).startsWith(path.resolve('node_modules') + path.sep))
  for (const component of ['radio-button', 'radio-group', 'input-number']) {
    assert.ok(
      development.optimizeDeps.include.includes(`element-plus/es/components/${component}/style/css`)
    )
  }
})

// 显式指定运行中的开发入口才执行 HTTP 验收；不登录、不读取业务数据。
test(
  '视觉调试和监控的懒加载模块及直接依赖均能返回 JavaScript',
  {
    skip: !process.env.VISION_DEV_URL,
    timeout: 60000
  },
  async () => {
    const origin = process.env.VISION_DEV_URL
    const dependencies = new Set()
    async function javascript(url) {
      const response = await fetch(url, { signal: AbortSignal.timeout(20000) })
      assert.equal(
        response.status,
        200,
        `模块不可用：${url} (${response.status} ${response.statusText})`
      )
      assert.match(
        response.headers.get('content-type') || '',
        /javascript/,
        `模块返回了非脚本内容：${url}`
      )
      return response.text()
    }
    for (const component of ['VisualDebug', 'Monitor']) {
      const source = await javascript(new URL(`/src/views/vision/views/${component}.vue`, origin))
      for (const [, dependency] of source.matchAll(/(?:from|import)\s*["']([^"']+)["']/g)) {
        if (dependency.startsWith('/')) dependencies.add(new URL(dependency, origin).href)
      }
    }
    const entries = [...dependencies]
    for (let offset = 0; offset < entries.length; offset += 6) {
      await Promise.all(entries.slice(offset, offset + 6).map(javascript))
    }
    assert.ok(
      entries.some((entry) => entry.includes('radio-button_style_css')),
      '必须覆盖此次失败的样式模块'
    )
  }
)
