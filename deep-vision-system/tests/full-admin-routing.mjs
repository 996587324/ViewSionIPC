import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import path from 'node:path'
import { createServer } from 'vite'

const server = await createServer({
  mode: 'development',
  cacheDir: path.resolve('node_modules/.vite-tests/independent-routing'),
  server: { middlewareMode: true }
})
try {
  const platform = await server.ssrLoadModule('/src/utils/vision-platform.ts')
  assert.equal(platform.applicationStorageKey('user'), 'vision-platform:v1:user')
  const storage = await server.ssrLoadModule('/src/utils/storage/storage-config.ts')
  assert.equal(storage.StorageConfig.THEME_KEY, 'vision-platform:v1:theme')
  const signal = platform.getApplicationRequestSignal()
  platform.cancelApplicationRequests()
  assert.ok(signal.aborted)
  assert.ok(!platform.getApplicationRequestSignal().aborted)
  const { RouteTransformer } = await server.ssrLoadModule('/src/router/core/RouteTransformer.ts')
  const requested = []
  const layout = () => Promise.resolve({})
  const transformer = new RouteTransformer({
    loadLayout: () => layout,
    loadIframe: () => layout,
    load: (component) => {
      requested.push(component)
      return layout
    }
  })
  const { dashboardRoutes } = await server.ssrLoadModule('/src/router/modules/dashboard.ts')
  const workbench = transformer.transform(dashboardRoutes)
  assert.equal(workbench.children[0].name, 'Console')
  assert.ok(requested.includes('/dashboard/console'))
  const login = await readFile('src/views/auth/login/index.vue', 'utf8')
  assert.ok(!login.includes('enterDefaultApplication'))
  assert.ok(!login.includes('fetchOAuth2Status'))
  const startup = await readFile('src/main.ts', 'utf8')
  assert.ok(!startup.includes('loadApplicationEntryInformation'))
  const html = await server.transformIndexHtml('/', await readFile('index.html', 'utf8'))
  assert.ok(html.includes('/src/main.ts'))
  assert.ok(html.includes('vision-platform:v1:theme'))
  console.log(
    'PASS: independent storage, logout cancellation, existing dashboard layout and standalone login bootstrap.'
  )
} finally {
  await server.close()
}
process.exit(0)
