/** Windows Edge 无界面联调：使用临时 Python 数据库，完全不接触现场账号和数据。 */
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdtemp, writeFile, readFile, open } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import { preview } from 'vite'

const temp = await mkdtemp(path.join(os.tmpdir(), 'vision-identity-ui-'))
const backend = path.resolve('../deep-vision/backend')
const log = await open(path.join(temp, 'api.log'), 'w')
const python = spawn(
  path.resolve('../deep-vision/.venv/Scripts/python.exe'),
  ['-m', 'uvicorn', 'yolo_api:app', '--app-dir', backend, '--host', '127.0.0.1', '--port', '18011'],
  {
    cwd: temp,
    windowsHide: true,
    env: {
      ...process.env,
      DATABASE_PATH: path.join(temp, 'platform.db'),
      ADMIN_PASSWORD: 'browser-test-password-123',
      PYTHONUTF8: '1'
    },
    stdio: ['ignore', log.fd, log.fd]
  }
)
let frontend, edge, socket
let sequence = 0
const pending = new Map()
const errors = [],
  legacyRequests = []
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
async function until(action, message, seconds = 40) {
  const deadline = Date.now() + seconds * 1000
  while (Date.now() < deadline) {
    try {
      if (await action()) return
    } catch {
      /* 等待服务或页面初始化。 */
    }
    await sleep(200)
  }
  throw new Error(message)
}
function command(method, params = {}) {
  const id = ++sequence
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => {
      pending.delete(id)
      reject(new Error('CDP timeout: ' + method))
    }, 20_000)
    pending.set(id, { resolve, reject, timeout })
    socket.send(JSON.stringify({ id, method, params }))
  })
}
async function evaluate(expression) {
  const response = await command('Runtime.evaluate', {
    expression,
    awaitPromise: true,
    returnByValue: true
  })
  if (response.exceptionDetails) throw new Error(JSON.stringify(response.exceptionDetails))
  return response.result.value
}
async function navigate(fragment, text) {
  await evaluate(`location.hash = ${JSON.stringify(fragment)}`)
  await until(
    () => evaluate(`document.body.innerText.includes(${JSON.stringify(text)})`),
    '页面未打开：' + fragment
  )
  await sleep(250)
}
try {
  await until(
    async () => (await fetch('http://127.0.0.1:18011/health')).ok,
    '临时 Python 服务未启动'
  )
  frontend = await preview({
    build: { outDir: process.env.VISION_BROWSER_BUILD_DIR || 'node_modules/.cache/vision-auth-build' },
    preview: {
      host: '127.0.0.1',
      port: 13019,
      strictPort: true,
      proxy: { '/vision-api': { target: 'http://127.0.0.1:18011' } }
    }
  })
  edge = spawn(
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    [
      '--headless=new',
      '--disable-gpu',
      '--no-first-run',
      '--no-default-browser-check',
      '--remote-debugging-port=19299',
      '--user-data-dir=' + path.join(temp, 'edge'),
      'about:blank'
    ],
    { windowsHide: true, stdio: 'ignore' }
  )
  let target
  await until(async () => {
    target = (await (await fetch('http://127.0.0.1:19299/json/list')).json()).find(
      (item) => item.type === 'page'
    )
    return target
  }, '无界面浏览器未启动')
  socket = new WebSocket(target.webSocketDebuggerUrl)
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true })
    socket.addEventListener('error', reject, { once: true })
  })
  socket.addEventListener('message', ({ data }) => {
    const message = JSON.parse(data)
    if (message.id) {
      const task = pending.get(message.id)
      if (task) {
        clearTimeout(task.timeout)
        pending.delete(message.id)
        message.error
          ? task.reject(new Error(JSON.stringify(message.error)))
          : task.resolve(message.result)
      }
    } else if (message.method === 'Runtime.exceptionThrown')
      errors.push(message.params.exceptionDetails)
    else if (
      message.method === 'Network.requestWillBeSent' &&
      new URL(message.params.request.url).pathname.startsWith('/api/')
    )
      legacyRequests.push(message.params.request.url)
  })
  await command('Runtime.enable')
  await command('Network.enable')
  await command('Page.enable')
  await command('Emulation.setDeviceMetricsOverride', {
    width: 1440,
    height: 950,
    deviceScaleFactor: 1,
    mobile: false
  })
  await command('Page.navigate', { url: 'http://127.0.0.1:13019/#/auth/login' })
  await until(
    () =>
      evaluate(
        "Boolean(document.querySelector('#app').__vue_app__?.config.globalProperties.$pinia?._s.get('userStore'))"
      ),
    '前端没有完成初始化'
  )
  assert.ok(await evaluate("document.body.innerText.includes('登录')"))
  // 通过真实 Python 登录签发 Cookie，再交给框架的现有路由和工作台。
  await evaluate(`(async () => {
    const response = await fetch('/vision-api/auth/login', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ username:'admin', password:'browser-test-password-123' }) })
    if (!response.ok) throw new Error('登录失败')
    const user = document.querySelector('#app').__vue_app__.config.globalProperties.$pinia._s.get('userStore')
    user.setToken('browser-local-marker'); user.setLoginStatus(true); location.hash = '#/dashboard/console'
  })()`)
  await until(() => evaluate("document.body.innerText.includes('常用功能')"), '登录后未进入工作台')
  await navigate('#/system/user', '新增用户')
  await evaluate(
    "Array.from(document.querySelectorAll('button')).find((button) => button.innerText === '新增用户').click()"
  )
  await until(
    () => evaluate("Boolean(document.querySelector('.el-dialog input'))"),
    '用户编辑框没有打开'
  )
  await evaluate(`(() => {
    const inputs = document.querySelectorAll('.el-dialog input')
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set
    for (const [index,value] of ['browser-user','浏览器验证用户','browser-user-password-123'].entries()) {
      setter.call(inputs[index], value); inputs[index].dispatchEvent(new Event('input', {bubbles:true}))
    }
    Array.from(document.querySelectorAll('.el-dialog button')).find((button) => button.innerText === '保存').click()
  })()`)
  await until(
    () => evaluate("document.body.innerText.includes('browser-user')"),
    '用户保存或列表刷新失败'
  )
  await navigate('#/system/role', '新增角色')
  await navigate('#/system/menu', '菜单标识')
  await navigate('#/vision/training', '早停耐心')
  assert.ok(await evaluate("document.body.innerText.includes('数据增强')"))
  await navigate('#/system/menu', '菜单标识')
  const screenshot = await command('Page.captureScreenshot', { format: 'png' })
  await writeFile(
    'node_modules/.cache/vision-auth-browser.png',
    Buffer.from(screenshot.data, 'base64')
  )
  await navigate('#/vision/inference', '视觉调试')
  await navigate('#/vision/monitor', '实时监控')
  await evaluate(
    "document.querySelector('#app').__vue_app__.config.globalProperties.$pinia._s.get('userStore').logOut()"
  )
  await until(() => evaluate("location.hash.includes('/auth/login')"), '退出后未返回登录页')
  await until(
    () => evaluate("fetch('/vision-api/auth/me').then(response => response.status === 401)"),
    '退出后服务端会话没有撤销'
  )
  assert.deepEqual(legacyRequests, [], '出现旧后台接口请求')
  assert.deepEqual(errors, [], '浏览器运行错误')
  console.log(
    'PASS: real Python cookie login, existing workbench, user creation, roles, menus, visual pages, logout; no calmadmin requests.'
  )
} catch (error) {
  console.error(error)
  console.error((await readFile(path.join(temp, 'api.log'), 'utf8')).slice(-2000))
  process.exitCode = 1
} finally {
  if (socket?.readyState === WebSocket.OPEN) {
    await command('Browser.close').catch(() => {})
    socket.close()
  }
  if (edge && edge.exitCode === null) edge.kill()
  if (python.exitCode === null) python.kill()
  if (frontend) await new Promise((resolve) => frontend.httpServer.close(resolve))
  await log.close()
}
process.exit(process.exitCode || 0)
