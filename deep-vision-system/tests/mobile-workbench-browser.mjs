/** 手机工作台浏览器回归：临时账号及合成检测响应，不使用现场数据或真实相机。 */
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdtemp, writeFile, readFile, open, mkdir } from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import { preview } from 'vite'

const temp = await mkdtemp(path.join(os.tmpdir(), 'vision-mobile-ui-'))
const backend = path.resolve('../deep-vision/backend')
const log = await open(path.join(temp, 'api.log'), 'w')
await mkdir('.codex-build/mobile-qa', { recursive: true })
const fixture = path.join(temp, 'fixture.py')
await writeFile(
  fixture,
  `
import sys
sys.path.insert(0, ${JSON.stringify(backend)})
from yolo_api import app
from routers import visual_debug
from core.visual_engine import encode_image
from core import store
from fastapi import Request
from pathlib import Path
import onnx
from onnx import helper, TensorProto
from PIL import Image
# Agent 设置浏览器测试只访问本进程的临时 HTTP 服务。
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class ProviderHandler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        body={'data':[{'id':'vision-model'},{'id':'text-model'}]}
        self.send_response(200);self.end_headers();self.wfile.write(json.dumps(body).encode())
    def do_POST(self):
        payload=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))))
        if self.path.endswith('/telemetry'):
            assert payload['dataList'][0]['data']['SN']=='000123'
            self.send_response(200);self.end_headers();return
        prompt=str(payload.get('messages',[]))
        content=json.dumps({'annotations':[{'class':0,'type':'rect','x':.1,'y':.2,'width':.2,'height':.3}], 'uncertain_targets':[{'x':.55,'y':.5,'width':.2,'height':.1,'reason':'线号末位不清'}], 'note':'合成候选仅用于界面测试'}) if '逐个检查' in prompt else '连接正常'
        if '独立检查同一张局部组照片' in prompt:
            content_parts=payload['messages'][-1]['content']
            review_prompt=content_parts[0]['text']
            centers=json.loads(review_prompt.split('（按编号）：',1)[1].split('。',1)[0])
            ids=sorted(range(1,len(centers)+1),key=lambda index:centers[index-1][1])
            assert len(content_parts)==5 and len(ids)==3, '应发送全览和三个细节图'
            content=json.dumps({'coverage_complete':True,'total_targets':3,'observations':[
                {'candidate_id':index,'status':'read','label':'IPM1-'+label,'text':'IPM1-'+label}
                for index,label in zip(ids,'UVW')]})
        self.send_response(200);self.end_headers();self.wfile.write(json.dumps({'choices':[{'message':{'content':content}}]}).encode())
provider_server=ThreadingHTTPServer(('127.0.0.1',0),ProviderHandler)
Path('receiver.port').write_text(str(provider_server.server_port))
threading.Thread(target=provider_server.serve_forever,daemon=True).start()
store.save_resource('vision-agents:provider','vision_agent_provider',{'enabled':True,'protocol':'openai_chat','endpoint':'http://127.0.0.1:'+str(provider_server.server_port)+'/v1','api_key':'browser-only-secret','annotation_model':'old-model','report_model':'old-model','review_model':'vision-model'})
# 测试进程中手动运行隔离队列任务，不启动生产计算进程。
@app.post('/agents/annotation/qa-run/{task_id}')
def run_annotation_fixture(task_id: str):
    from core.vision_agents import annotation_job
    task=store.get_task(task_id)
    result=annotation_job(task['config'],task_id)
    store.update_task(task_id,'completed',100,'处理完成',result)
    return result
Image.new('RGB', (1600,1200), '#dae9ee').save('phone.jpg')
Image.new('RGB', (800,600), '#dae9ee').save('phone-resized.jpg')
Image.new('RGB', (1536,2048), '#dae9ee').save('phone-portrait.jpg')
visual_debug.available_models = lambda: [{'ref':'model:fixture','name':'空调端子测试模型','format':'pt','group':'测试模型'},{'ref':'model:second','name':'端子测试模型二','format':'pt','group':'测试模型'}]
visual_debug.model_descriptor = lambda ref: {'ref':ref,'name':'空调端子测试模型','format':'pt','sha256':'fixture'}
def infer(frame, settings, descriptor):
    return {'verdict':'MODEL','detections':[{'label':'kongtiao','confidence':.92,'x':150,'y':120,'width':400,'height':220}],
            'rules':[],'labels':['kongtiao'],'image_width':frame.shape[1],'image_height':frame.shape[0],
            'duration_ms':23.5,'model':descriptor,'annotated_image':encode_image(frame, max_width=1280)}
visual_debug.infer_frame = infer
# 配方流程使用真实固定输出 ONNX，普通模型流程继续验证原有合成响应。
tensor = helper.make_tensor('data', TensorProto.FLOAT, [1,5,1], [32.,32.,24.,16.,.9])
graph = helper.make_graph([helper.make_node('Constant', [], ['output'], value=tensor)], 'fixture',
    [helper.make_tensor_value_info('images', TensorProto.FLOAT, [1,3,64,64])],
    [helper.make_tensor_value_info('output', TensorProto.FLOAT, [1,5,1])])
model = helper.make_model(graph, opset_imports=[helper.make_opsetid('',17)], ir_version=9)
helper.set_model_props(model, {'task':'detect','names':"{0: 'kongtiao'}"})
Path('exports').mkdir(exist_ok=True); onnx.save(model,'exports/recipe.onnx')
store.create_task('recipe-fixture','export',{}); store.update_task('recipe-fixture','completed')
store.save_resource('export:recipe-fixture','export',{'path':str(Path('exports/recipe.onnx').resolve())})
sys.path.insert(0, ${JSON.stringify(path.resolve('tests/fixtures'))})
from alignment_board import prepare_board_fixture
prepare_board_fixture()
import cv2
cv2.imwrite('local-group.jpg',cv2.imread('board-reference.jpg')[460:860,360:960])
from core.visual_engine import infer_frame as real_infer, model_descriptor as real_descriptor
# 真实 PT 起点仅用于列表与兼容性检查，不在浏览器测试中启动训练。
from ultralytics import YOLO
weight=Path('runs/train/parent/weights/board.pt');weight.parent.mkdir(parents=True)
m=YOLO('yolov8n.yaml');m.model.names={0:'kongtiao'};m.save(weight)
store.create_task('parent','training',{'training':{'project_name':'浏览器历史电路板V2'}});store.update_task('parent','completed')
store.save_resource('model:parent','model_version',{'model_path':str(weight.resolve()),'training_config':{'project_name':'浏览器历史电路板V2'}})
visual_debug.available_models = lambda: [{'ref':'export:recipe-fixture','name':'配方测试 ONNX','format':'onnx','group':'测试模型'},{'ref':'model:second','name':'端子测试模型二','format':'pt','group':'测试模型'}]
visual_debug.infer_frame = lambda frame,settings,descriptor,**options: real_infer(frame,settings,descriptor,**options) if descriptor['ref'].startswith('export:') else infer(frame,settings,descriptor)
visual_debug.model_descriptor = lambda ref: real_descriptor(ref) if ref.startswith('export:') else {'ref':ref,'name':'空调端子测试模型','format':'pt','sha256':'fixture'}
if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=18012, log_level='warning')
`
)
const python = spawn(path.resolve('../deep-vision/.venv/Scripts/python.exe'), [fixture], {
  cwd: temp,
  windowsHide: true,
  env: {
    ...process.env,
    DATABASE_PATH: path.join(temp, 'platform.db'),
    STORAGE_ROOT: temp,
    ADMIN_PASSWORD: 'browser-test-password-123',
    PYTHONUTF8: '1'
  },
  stdio: ['ignore', log.fd, log.fd]
})
let frontend, edge, socket
let sequence = 0
const pending = new Map()
const errors = [],
  legacyRequests = [],
  photoRequests = []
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
async function reloadPage() {
  const previousDocument = await evaluate('performance.timeOrigin')
  await command('Page.reload')
  await until(
    () => evaluate(`performance.timeOrigin !== ${previousDocument} && document.readyState !== 'loading'`),
    '新页面未加载完成'
  )
}
try {
  await until(
    async () => (await fetch('http://127.0.0.1:18012/health')).ok,
    '临时 Python 服务未启动'
  )
  frontend = await preview({
    build: { outDir: process.env.VISION_UI_BUILD_DIR || '.codex-build/mobile' },
    preview: {
      host: '127.0.0.1',
      port: 13020,
      strictPort: true,
      proxy: { '/vision-api': { target: 'http://127.0.0.1:18012' } }
    }
  })
  edge = spawn(
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    [
      '--headless=new',
      '--disable-gpu',
      '--use-fake-ui-for-media-stream',
      '--use-fake-device-for-media-stream',
      '--no-first-run',
      '--no-default-browser-check',
      '--remote-debugging-port=19300',
      '--user-data-dir=' + path.join(temp, 'edge'),
      'about:blank'
    ],
    { windowsHide: true, stdio: 'ignore' }
  )
  let target
  await until(async () => {
    target = (await (await fetch('http://127.0.0.1:19300/json/list')).json()).find(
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
    else if (
      message.method === 'Network.requestWillBeSent' &&
      new URL(message.params.request.url).pathname === '/vision-api/visual-debug/photo'
    )
      photoRequests.push(message.params.request.url)
  })
  await command('Runtime.enable')
  await command('Network.enable')
  await command('Page.enable')
  await command('Emulation.setFocusEmulationEnabled', { enabled: true })
  await command('Emulation.setDeviceMetricsOverride', {
    width: 390,
    height: 844,
    deviceScaleFactor: 1,
    mobile: true
  })
  await command('Page.navigate', { url: 'http://127.0.0.1:13020/#/auth/login' })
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
  await until(
    () => evaluate("Boolean(document.querySelector('.mobile-quick-inspection'))"),
    '手机快捷界面未加载'
  )
  await until(
    () => evaluate("!document.querySelector('.quick-dock .is-loading')"),
    '模型列表未完成加载'
  )
  assert.equal(await evaluate("Boolean(document.querySelector('.workbench-welcome'))"), false)
  assert.equal(await evaluate("document.body.innerText.includes('常用功能')"), false)
  await evaluate("document.querySelector('.current-model').click()")
  await until(
    () => evaluate("document.querySelectorAll('.model-choice').length === 2"),
    '模型选择未打开'
  )
  await evaluate("document.querySelectorAll('.model-choice')[1].click()")
  await until(
    () => evaluate("!document.querySelector('.confirm-model').disabled"),
    '模型尚未可确认'
  )
  await evaluate("document.querySelector('.confirm-model').click()")
  await until(
    () =>
      evaluate(
        "document.querySelector('.current-model-name strong').innerText === '端子测试模型二'"
      ),
    '模型选择未保存'
  )
  const preference = await evaluate(
    "Object.entries(localStorage).find(([k])=>k.startsWith('vision:quick-inspection:'))"
  )
  assert.equal(JSON.parse(preference[1]).model, 'model:second')
  async function screenshot(name) {
    const shot = await command('Page.captureScreenshot', {
      format: 'png',
      captureBeyondViewport: false
    })
    await writeFile('.codex-build/mobile-qa/' + name + '.png', Buffer.from(shot.data, 'base64'))
  }
  await screenshot('quick-idle-390')
  await until(
    () => evaluate("document.querySelector('.mobile-quick-inspection .inspection-agent-settings button')?.innerText==='Agent 模型设置'"),
    '手机工作台未选配方时未显示 Agent 模型设置'
  )
  await evaluate("document.querySelector('.mobile-quick-inspection .inspection-agent-settings button').click()")
  await until(
    () => evaluate("document.querySelector('input[aria-label=\"工作台 AI 复核模型\"]')?.getAttribute('role')==='combobox'"),
    '工作台弹窗未显示 AI 复核模型配置'
  )
  await evaluate("[...document.querySelectorAll('.el-dialog__footer button')].find(b=>b.innerText==='关闭').click()")
  await until(
    () => evaluate("![...document.querySelectorAll('.el-dialog')].some(dialog=>dialog.innerText.includes('视觉 Agent 模型服务') && dialog.getBoundingClientRect().height > 0)"),
    '工作台 Agent 设置弹窗没有关闭'
  )
  await command('DOM.enable')
  async function uploadPhoto(fileName = 'phone.jpg') {
    const root = (await command('DOM.getDocument')).root.nodeId
    const node = (
      await command('DOM.querySelector', {
        nodeId: root,
        selector: 'input[aria-label="从相册选择图片"]'
      })
    ).nodeId
    await command('DOM.setFileInputFiles', { nodeId: node, files: [path.join(temp, fileName)] })
  }
  await uploadPhoto()
  await until(
    () => evaluate("document.body.innerText.includes('检出 1 个目标')"),
    '拍照后没有自动识别'
  )
  assert.ok(await evaluate("document.body.innerText.includes('92.0%')"))
  assert.equal(await evaluate("document.body.innerText.includes('开始检测')"), false)
  for (const [width, height] of [
    [375, 667],
    [390, 844],
    [768, 1024]
  ]) {
    await command('Emulation.setDeviceMetricsOverride', {
      width,
      height,
      deviceScaleFactor: 1,
      mobile: true
    })
    await command('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 1 })
    await sleep(350)
    const size = await evaluate(
      '({body:document.body.scrollWidth,width:innerWidth,bottom:document.querySelector(".quick-dock").getBoundingClientRect().bottom})'
    )
    assert.ok(size.body <= width + 1, '快捷界面横向溢出：' + JSON.stringify(size))
    assert.ok(size.bottom <= height + 1)
    assert.ok(
      await evaluate(
        "document.querySelector('.quick-labels > div').getBoundingClientRect().bottom <= document.querySelector('.quick-dock').getBoundingClientRect().top"
      ),
      '首条检测结果被底部按钮遮挡'
    )
    await screenshot('quick-result-' + width)
  }
  await command('Emulation.setDeviceMetricsOverride', {
    width: 844,
    height: 390,
    deviceScaleFactor: 1,
    mobile: true
  })
  await sleep(350)
  assert.ok(
    await evaluate("Boolean(document.querySelector('.mobile-quick-inspection'))"),
    '手机横屏跳回桌面布局'
  )
  await command('Emulation.setDeviceMetricsOverride', {
    width: 390,
    height: 844,
    deviceScaleFactor: 1,
    mobile: true
  })
  await evaluate("document.querySelector('.quick-dock .primary-action').click()")
  await until(
    () => evaluate("Boolean(document.querySelector('.capture-stage video')?.videoWidth)"),
    '相机未开启'
  )
  await evaluate("document.querySelector('.quick-dock .primary-action').click()")
  await until(
    () =>
      evaluate(
        "Boolean(document.querySelector('.quick-result')) && !document.querySelector('.capture-stage video')"
      ),
    '拍摄后未自动识别'
  )
  await screenshot('quick-camera-result-390')
  await evaluate(
    "Array.from(document.querySelectorAll('.dock-secondary button')).find(b=>b.innerText.includes('实时识别')).click()"
  )
  await until(
    () =>
      evaluate(
        "Number(document.querySelector('.quick-status')?.innerText.match(/已处理 (\\d+)/)?.[1] || 0) >= 2"
      ),
    '连续识别没有持续处理视频帧'
  )
  assert.ok(
    await evaluate("document.querySelector('.current-model').disabled"),
    '识别期间模型未锁定'
  )
  assert.ok(
    await evaluate("Boolean(document.querySelector('.live-snapshot img'))"),
    '缺少对应的最近检测帧'
  )
  await screenshot('quick-continuous-390')
  await evaluate(
    "window.__liveTrack = document.querySelector('.capture-stage video').srcObject.getVideoTracks()[0]; document.querySelector('.quick-dock .primary-action').click()"
  )
  await sleep(150)
  const afterStop = photoRequests.length
  await sleep(1250)
  assert.equal(photoRequests.length, afterStop, '停止后仍继续发送检测帧')
  assert.equal(await evaluate('window.__liveTrack.readyState'), 'live')
  await evaluate(
    "Array.from(document.querySelectorAll('.dock-secondary button')).find(b=>b.innerText.includes('关闭取景')).click()"
  )
  assert.equal(await evaluate('window.__liveTrack.readyState'), 'ended')
  await navigate('#/vision/models', '模型中心')
  await until(
    () => evaluate("Boolean(document.querySelector('.model-hub-container'))"),
    '模型页未挂载'
  )
  await navigate('#/dashboard/console', '拍照识别')
  await until(
    () =>
      evaluate(
        "document.querySelector('.current-model-name strong')?.innerText === '端子测试模型二'"
      ),
    '重新进入未恢复该账号的模型选择'
  )
  await until(
    () => evaluate("document.querySelector('.quick-result h2')?.innerText === '检出 1 个目标'"),
    '切换路由后丢失上次检测结果'
  )
  const beforeRestore = photoRequests.length
  await reloadPage()
  await until(
    () => evaluate("document.querySelector('.result-caption')?.innerText.includes('上次检测')"),
    '刷新后未从浏览器恢复检测结果'
  )
  assert.equal(photoRequests.length, beforeRestore, '恢复缓存时重新发送了推理请求')
  await evaluate("[...document.querySelectorAll('.quick-status-row button')].find(b=>b.innerText==='推理日志').click()")
  await until(
    () => evaluate("document.querySelectorAll('.inference-log .log-heading').length >= 4"),
    '本地日志缺少拍照或连续识别结果'
  )
  await evaluate("document.querySelector('.inference-log .el-collapse-item__header').click()")
  await until(
    () => evaluate("document.querySelector('.inference-log .log-detections')?.innerText.includes('kongtiao')"),
    '日志详情未显示历史检测标签'
  )
  await evaluate("document.querySelector('.inference-log').closest('.el-dialog').querySelector('.el-dialog__headerbtn').click()")
  await evaluate("document.querySelector('.more-button').click()")
  await until(
    () => evaluate("Boolean(document.querySelector('.mobile-function-list'))"),
    '更多功能未打开'
  )
  assert.ok(
    await evaluate("document.querySelector('.mobile-function-list').innerText.includes('模型训练')")
  )
  await sleep(400)
  await screenshot('quick-more-390')
  await evaluate(
    "Array.from(document.querySelectorAll('.el-drawer__close-btn')).find(b=>b.getBoundingClientRect().height>0).click()"
  )
  await command('Emulation.setTouchEmulationEnabled', { enabled: false })
  await command('Emulation.setDeviceMetricsOverride', {
    width: 1440,
    height: 950,
    deviceScaleFactor: 1,
    mobile: false
  })
  await until(
    () => evaluate("Boolean(document.querySelector('.photo-inspection'))"),
    '桌面工作台未保留'
  )
  assert.ok(await evaluate("document.body.innerText.includes('常用功能')"))
  // 电脑端默认选图后自动检测，关闭开关后仍可手动开始。
  await until(() => evaluate("!document.querySelector('.model-field .el-select').classList.contains('is-loading')"), '桌面模型尚未加载')
  await evaluate("document.querySelector('.model-field .el-select__wrapper').click()")
  await until(() => evaluate("[...document.querySelectorAll('.el-select-dropdown__item')].some(e=>e.innerText.includes('端子测试模型二'))"), '桌面模型列表未打开')
  await evaluate("[...document.querySelectorAll('.el-select-dropdown__item')].find(e=>e.innerText.includes('端子测试模型二')).click()")
  const desktopRequests = photoRequests.length
  await uploadPhoto()
  await until(async () => photoRequests.length > desktopRequests &&
    await evaluate("Boolean(document.querySelector('.inspection-results'))"), '桌面选图未自动检测')
  assert.equal(photoRequests.length, desktopRequests + 1)
  await evaluate("document.querySelector('.inspection-controls > .el-switch').click()")
  await uploadPhoto('phone-resized.jpg')
  await until(() => evaluate("document.querySelector('.preview-toolbar')?.innerText.includes('800 × 600')"), '桌面第二张照片未准备完成')
  await sleep(300)
  assert.equal(photoRequests.length, desktopRequests + 1, '关闭自动检测仍然提交了请求')
  await evaluate("[...document.querySelectorAll('.detect-actions button')].find(b=>b.innerText.includes('开始检测')).click()")
  await until(() => evaluate("Boolean(document.querySelector('.inspection-results'))"), '桌面手动检测未完成')
  assert.equal(photoRequests.length, desktopRequests + 2)
  await screenshot('desktop-workbench-1440')
  await evaluate("document.querySelector('.inspection-controls > .el-switch').click()")
  await uploadPhoto('phone-portrait.jpg')
  await until(() => evaluate("document.querySelector('.inspection-results')?.innerText.includes('2048')"), '竖图检测未完成')
  for (const [width, height] of [[1366,900],[1920,1080],[2560,1440]]) {
    await command('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: false })
    await sleep(350)
    const layout = await evaluate(`(()=>{
      const stage=document.querySelector('.inspection-preview').getBoundingClientRect();
      const img=document.querySelector('.inspection-image img');const box=img.getBoundingClientRect();
      const results=document.querySelector('.inspection-results').getBoundingClientRect();
      const controls=document.querySelector('.inspection-controls').getBoundingClientRect();
      return {stageHeight:stage.height,stageBottom:stage.bottom,paintHeight:Math.min(box.height,box.width*img.naturalHeight/img.naturalWidth),
        resultX:results.x,resultY:results.y,stageX:stage.x,stageY:stage.y,stageRight:stage.right,controlsHeight:controls.height,
        scrollWidth:document.body.scrollWidth};})()`)
    assert.ok(layout.paintHeight > 360, '竖图预览仍过小：'+JSON.stringify(layout))
    assert.ok(layout.stageBottom <= height, '预览底部超出首屏：'+JSON.stringify(layout))
    assert.ok(layout.paintHeight / layout.stageHeight > .7, '图片没有充分利用预览高度：'+JSON.stringify(layout))
    assert.ok(layout.controlsHeight <= layout.stageHeight + 2, '左侧表单撑高工作区')
    assert.ok(layout.scrollWidth <= width+1, '桌面出现横向溢出')
    if(width>=1600) {
      assert.ok(layout.resultX >= layout.stageRight, '宽屏结果未放在图片右侧')
      assert.ok(Math.abs(layout.resultY-layout.stageY)<2, '宽屏结果未与预览对齐')
    }
    await screenshot('desktop-portrait-'+width)
  }
  await command('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 1 })
  await command('Emulation.setDeviceMetricsOverride', {
    width: 390,
    height: 844,
    deviceScaleFactor: 1,
    mobile: true
  })
  for (const [route, title] of [
    ['#/vision/models', '模型中心'],
    ['#/vision/datasets', '数据集管理'],
    ['#/vision/training', '模型训练'],
    ['#/vision/inference', '视觉调试']
  ]) {
    await navigate(route, title)
    const selectors = {
      '#/vision/models': '.model-hub-container',
      '#/vision/datasets': '.dataset-page',
      '#/vision/training': '.training-page',
      '#/vision/inference': '.debug-page'
    }
    await until(
      () => evaluate(`Boolean(document.querySelector(${JSON.stringify(selectors[route])}))`),
      '目标页面未挂载：' + route
    )
    await until(
      () =>
        evaluate(
          "Array.from(document.querySelectorAll('.el-loading-mask')).every(el => getComputedStyle(el).display === 'none' || el.getBoundingClientRect().height === 0 || getComputedStyle(el).opacity === '0')"
        ),
      '页面仍在加载：' + route
    )
    await sleep(600)
    const overflow = await evaluate('document.body.scrollWidth')
    assert.ok(overflow <= 391, '页面横向溢出：' + route + ' ' + overflow)
    await screenshot(route.split('/').pop() + '-390')
  }
  // 历史模型入口带入来源，核对真实 PT 元数据，保持只读而不启动训练。
  await navigate('#/vision/models', '模型中心')
  await until(
    () => evaluate("document.body.innerText.includes('浏览器历史电路板V2')"),
    '历史模型未显示'
  )
  await evaluate(
    "[...document.querySelectorAll('.card-footer button')].find(b=>b.innerText==='基于此模型训练').click()"
  )
  await until(
    () =>
      evaluate(
        "document.querySelector('.source-summary')?.innerText.includes('浏览器历史电路板V2')"
      ),
    '训练页没有带入历史 PT'
  )
  assert.ok(
    await evaluate(
      "document.querySelector('.source-summary').innerText.includes('父训练任务：parent')"
    )
  )
  assert.ok(
    await evaluate("document.querySelector('.source-summary').innerText.includes('SHA-256')")
  )
  await sleep(400)
  assert.ok(await evaluate('document.body.scrollWidth <= 391'), '历史模型微调界面横向溢出')
  await screenshot('training-history-390')
  // 同一个现有方案页面内编辑并发布配方，再由手机拍照入口加载。
  const recipeId = await evaluate(`(async () => {
    const canvas = document.createElement('canvas'); canvas.width=1600; canvas.height=1200;
    const blob = await new Promise(resolve => canvas.toBlob(resolve,'image/png'));
    const body = new FormData(); body.append('file',blob,'reference.png');
    const frameResponse = await fetch('/vision-api/visual-debug/frames',{method:'POST',body});
    const frame = await frameResponse.json();
    const response = await fetch('/vision-api/visual-debug/recipes',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
      name:'浏览器电路板配方',version:'1.0',reference_frame_id:frame.id,board:{code:'PCB-UI',revision:'A1',operation:'正面线路'},
      settings:{model_ref:'export:recipe-fixture',mode:'recipe',inference_mode:'crop',image_width:1600,image_height:1200,
        inspection_scene:'assembly',allowed_labels:[],other_label_policy:'ng',
        crops:[{name:'端子组',x:100,y:100,width:800,height:600}],
        regions:[{name:'标签数量',label:'kongtiao',x:0,y:0,width:1600,height:1200,expected_count:1}]}
    })});
    if (!response.ok) throw new Error(await response.text()); return (await response.json()).id;
  })()`)
  await navigate('#/vision/plans', '检测配方')
  await until(
    () =>
      evaluate("document.querySelector('.recipe-manager').innerText.includes('浏览器电路板配方')"),
    '配方列表未加载'
  )
  await evaluate(
    "[...document.querySelectorAll('.recipe-manager button')].find(b=>b.innerText==='新建配方').click()"
  )
  await until(
    () => evaluate("Boolean(document.querySelector('.scenario-fields .el-select__selected-item'))"),
    '新配方场景未显示'
  )
  assert.ok(
    await evaluate("document.querySelector('.scenario-fields').innerText.includes('正常装配检查')"),
    '新配方没有默认正常装配场景'
  )
  assert.equal(
    await evaluate(
      "document.querySelector('.scenario-fields').innerText.includes('禁止出现的缺陷类别')"
    ),
    false
  )
  await evaluate(
    "[...document.querySelectorAll('.el-dialog__headerbtn')].find(b=>b.getBoundingClientRect().width>0).click()"
  )
  await sleep(350)
  await evaluate(
    "[...document.querySelectorAll('.recipe-manager button')].find(b=>b.innerText==='编辑').click()"
  )
  await until(
    () => evaluate("Boolean(document.querySelector('.coordinate-form input'))"),
    '区域编辑器未打开'
  )
  await evaluate(`(() => {
    const input=document.querySelector('.coordinate-form .el-input-number input');
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'7.5');
    input.dispatchEvent(new Event('input',{bubbles:true})); input.dispatchEvent(new Event('change',{bubbles:true})); input.blur();
  })()`)
  await sleep(400)
  await screenshot('recipe-editor-390')
  await evaluate(
    "[...document.querySelectorAll('.el-dialog button')].find(b=>b.innerText==='保存草稿').click()"
  )
  await until(
    () =>
      evaluate(
        "!document.querySelector('.el-overlay-dialog .coordinate-form') || [...document.querySelectorAll('.el-overlay')].every(el=>getComputedStyle(el).display==='none')"
      ),
    '配方未保存'
  )
  const savedCropX = await evaluate(
    `fetch('/vision-api/visual-debug/recipes').then(r=>r.json()).then(rows=>rows.find(r=>r.id===${JSON.stringify(recipeId)}).settings.crops[0].x)`
  )
  assert.equal(savedCropX, 120, '编辑后的 ROI 没有持久化')
  const savedScene = await evaluate(
    `fetch('/vision-api/visual-debug/recipes').then(r=>r.json()).then(rows=>rows.find(r=>r.id===${JSON.stringify(recipeId)}).settings.inspection_scene)`
  )
  assert.equal(savedScene, 'assembly', '正常装配场景未持久化')
  await evaluate(
    "[...document.querySelectorAll('.recipe-manager button')].find(b=>b.innerText==='发布').click()"
  )
  await until(
    () => evaluate("Boolean(document.querySelector('.el-message-box'))"),
    '没有发布确认提示'
  )
  await evaluate("document.querySelector('.el-message-box__btns .el-button--primary').click()")
  await until(
    () => evaluate("document.querySelector('.recipe-manager').innerText.includes('已发布')"),
    '配方未发布'
  )
  await navigate('#/dashboard/console', '拍照识别')
  await until(
    () => evaluate("Boolean(document.querySelector('.recipe-options'))"),
    '手机配方入口未加载'
  )
  await evaluate(
    "document.querySelector('.recipe-options').open=true; document.querySelectorAll('.recipe-run-panel .el-select')[1].click()"
  )
  await until(
    () =>
      evaluate(
        "[...document.querySelectorAll('.el-select-dropdown__item')].some(e=>e.innerText.includes('浏览器电路板配方'))"
      ),
    '工作台缺少已发布配方'
  )
  await evaluate(
    "[...document.querySelectorAll('.el-select-dropdown__item')].find(e=>e.innerText.includes('浏览器电路板配方')).click(); document.querySelector('.recipe-options').open=false"
  )
  const recipeRequestsBefore = photoRequests.length
  await uploadPhoto()
  await until(
    () => evaluate("Boolean(document.querySelector('.recipe-result .el-tag'))"),
    '配方未完成裁剪推理'
  )
  assert.equal(await evaluate("document.querySelector('.recipe-result .el-tag').innerText"), 'OK')
  assert.equal(await evaluate("document.querySelectorAll('.roi-results article').length"), 1)
  assert.equal(photoRequests.length, recipeRequestsBefore + 1, '首次配方检测应直接发送一次请求')
  assert.equal(await evaluate("Boolean(document.querySelector('input[aria-label=实物板型编号]'))"), false, '不应弹出板型核对')
  assert.equal(await evaluate("document.querySelector('.recipe-result').innerText.includes('未人工核对或自动识别实物板型')"), true, '不得把自动执行记成人工核对')
  await screenshot('recipe-mobile-result-390')
  // 同一画面缩小一半：百分比不变，当前像素裁剪自动减半，保存配方不被修改。
  const batchRequestsBefore = photoRequests.length
  await uploadPhoto('phone-resized.jpg')
  await until(
    () => evaluate("document.querySelector('.roi-results article')?.innerText.includes('X 60')"),
    '当前图片裁剪像素未按比例减半'
  )
  assert.equal(await evaluate("document.querySelector('.recipe-result .el-tag').innerText"), 'OK')
  await screenshot('relative-roi-result-390')
  assert.equal(photoRequests.length, batchRequestsBefore + 1, '下一张应自动检测一次')
  assert.equal(await evaluate("[...document.querySelectorAll('.el-overlay-dialog')].some(e=>e.getBoundingClientRect().width>0)"), false, '同批新照片不应再弹板型或区域确认')
  assert.equal(await evaluate("document.querySelector('.recipe-board-info').innerText.includes('PCB-UI')"), true)
  // 手动调整仍随时可用，初始百分比不变；取消编辑不触发重复请求。
  await evaluate("document.querySelector('.recipe-options').open=true; [...document.querySelectorAll('.recipe-run-panel button')].find(b=>b.innerText==='检查 / 调整本次 ROI').click()")
  await until(() => evaluate("Boolean(document.querySelector('.coordinate-form .el-input-number input'))"), '手动调整区域未打开')
  assert.equal(await evaluate("Number(document.querySelector('.coordinate-form .el-input-number input').value)"), 7.5)
  await evaluate("[...document.querySelectorAll('.el-dialog button')].find(b=>b.innerText==='取消').click();document.querySelector('.recipe-options').open=false")
  await sleep(400)
  assert.equal(
    await evaluate(
      `fetch('/vision-api/visual-debug/recipes').then(r=>r.json()).then(rows=>rows.find(r=>r.id==='${recipeId}').settings.image_width)`
    ),
    1600,
    '临时换算覆盖了配方参考尺寸'
  )
  // 新配方：三个位置、整组计数、铭牌+辅助定位及真实本地 OCR。
  const referenceBase64 = (await readFile(path.join(temp, 'board-reference.jpg'))).toString(
    'base64'
  )
  const alignedRecipeId = await evaluate(`(async()=>{
    const body=new FormData();body.append('file',await (await fetch('data:image/jpeg;base64,${referenceBase64}')).blob(),'board-reference.jpg');
    const frame=await (await fetch('/vision-api/visual-debug/frames',{method:'POST',body})).json();
    const settings={model_ref:'export:group-fixture',mode:'recipe',inspection_scene:'assembly',other_label_policy:'ng',inference_mode:'crop',image_width:1280,image_height:960,
      crops:[{name:'UVW组',x:360,y:460,width:600,height:400,expected_total:3}],
      regions:['IPM1-U','IPM1-V','IPM1-W'].map((label,i)=>({name:label,label,x:360,y:480+i*120,width:600,height:100,expected_count:1,crop_name:'UVW组',expected_text:label})),
      alignment:{enabled:true,primary:{name:'铭牌',x:60,y:60,width:320,height:260},auxiliaries:[{name:'固定结构',x:840,y:80,width:320,height:280}]},
      text_verification:{enabled:true,min_confidence:.85,rotations:[0,180]}};
    const response=await fetch('/vision-api/visual-debug/recipes',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:'自动定位线号配方',version:'1.0',settings,reference_frame_id:frame.id})});
    if(!response.ok)throw new Error(await response.text());return(await response.json()).id;
  })()`)
  await navigate('#/vision/plans', '检测配方')
  await until(
    () =>
      evaluate("document.querySelector('.recipe-manager').innerText.includes('自动定位线号配方')"),
    '新配方没有显示'
  )
  await evaluate(
    "[...document.querySelectorAll('.recipe-manager .el-table__row')].find(r=>r.innerText.includes('自动定位线号配方')).querySelector('button').click()"
  )
  await until(
    () => evaluate("document.querySelector('.group-editor').innerText.includes('IPM1-W')"),
    '三个安装位未显示'
  )
  await evaluate(
    `(()=>{const input=document.querySelector('.group-editor .coordinate-form .el-input-number input');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'29.6875');input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));input.blur()})()`
  )
  await evaluate(
    "[...document.querySelectorAll('.el-dialog button')].find(b=>b.innerText==='保存草稿').click()"
  )
  await until(
    async () =>
      await evaluate(
        `fetch('/vision-api/visual-debug/recipes').then(r=>r.json()).then(rows=>rows.find(r=>r.id==='${alignedRecipeId}').settings.regions[0].x===380)`
      ),
    '移动端子组未同步安装位坐标'
  )
  await until(
    () => evaluate("!document.querySelector('.recipe-manager button.is-loading')"),
    '保存与列表刷新未完成'
  )
  await evaluate(
    "[...document.querySelectorAll('.recipe-manager .el-table__row')].find(r=>r.innerText.includes('自动定位线号配方')).querySelector('button').click()"
  )
  await until(
    () => evaluate("Boolean(document.querySelector('.group-editor .coordinate-form input'))"),
    '新配方编辑未打开'
  )
  await evaluate(
    `(()=>{const input=document.querySelector('.group-editor .coordinate-form .el-input-number input');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,'28.125');input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));input.blur()})()`
  )
  await evaluate("document.querySelector('.verification-options').scrollIntoView({block:'start'})")
  await sleep(400)
  await screenshot('alignment-config-390')
  await evaluate(
    "[...document.querySelectorAll('.el-dialog button')].find(b=>b.innerText==='保存草稿').click()"
  )
  await until(
    async () =>
      await evaluate(
        `fetch('/vision-api/visual-debug/recipes').then(r=>r.json()).then(rows=>rows.find(r=>r.id==='${alignedRecipeId}').settings.regions[0].x===360)`
      ),
    '恢复基准区域失败'
  )
  await until(
    () => evaluate("!document.querySelector('.recipe-manager button.is-loading')"),
    '恢复后的列表刷新未完成'
  )
  await evaluate(
    "[...[...document.querySelectorAll('.recipe-manager .el-table__row')].find(r=>r.innerText.includes('自动定位线号配方')).querySelectorAll('button')].find(b=>b.innerText==='发布').click()"
  )
  await until(
    () => evaluate("Boolean(document.querySelector('.el-message-box'))"),
    '新配方未出现发布确认'
  )
  await evaluate("document.querySelector('.el-message-box__btns .el-button--primary').click()")
  await until(
    async () =>
      await evaluate(
        `fetch('/vision-api/visual-debug/recipes').then(r=>r.json()).then(rows=>rows.find(r=>r.id==='${alignedRecipeId}').state==='published')`
      ),
    '新配方未发布'
  )
  await navigate('#/dashboard/console', '拍照识别')
  await until(
    () => evaluate("Boolean(document.querySelector('.recipe-options'))"),
    '配方工作台未加载'
  )
  await evaluate(
    "document.querySelector('.recipe-options').open=true;document.querySelectorAll('.recipe-run-panel .el-select')[0].click()"
  )
  await until(
    () =>
      evaluate(
        "[...document.querySelectorAll('.el-select-dropdown__item')].some(e=>e.innerText==='全部配方 / 自由模型测试')"
      ),
    '板型筛选未打开'
  )
  await evaluate(
    "[...document.querySelectorAll('.el-select-dropdown__item')].find(e=>e.innerText==='全部配方 / 自由模型测试').click()"
  )
  await evaluate("document.querySelectorAll('.recipe-run-panel .el-select')[1].click()")
  await until(
    () =>
      evaluate(
        "[...document.querySelectorAll('.el-select-dropdown__item')].some(e=>e.innerText.includes('自动定位线号配方'))"
      ),
    '新配方不能选择'
  )
  await evaluate(
    "[...document.querySelectorAll('.el-select-dropdown__item')].find(e=>e.innerText.includes('自动定位线号配方')).click();document.querySelector('.recipe-options').open=false"
  )
  await command('Page.bringToFront')
  await uploadPhoto('board-photo.jpg')
  await until(
    () => evaluate("document.querySelector('.recipe-result')?.innerText.includes('联合对齐通过')"),
    '真实图像未自动对齐',
    60
  )
  assert.equal(
    await evaluate("document.querySelector('.recipe-result .el-tag').innerText"),
    'OK',
    'OCR或安装位没有通过'
  )
  assert.ok(await evaluate("document.querySelector('.recipe-result').innerText.includes('IPM1-U')"))
  await evaluate("document.querySelector('.recipe-result').scrollIntoView({block:'start'})")
  await screenshot('aligned-ocr-result-390')
  await uploadPhoto('board-bad.jpg')
  await until(
    () => evaluate("document.querySelector('.recipe-result .el-tag')?.innerText==='NG' && document.querySelector('.inspection-label-overlay')?.innerText.includes('产品基准未定位')"),
    '缺少铭牌时应列出无法检查的标签并给 NG',
    60
  )
  await uploadPhoto('board-reference.jpg')
  await until(
    () => evaluate("document.querySelector('.recipe-result .el-tag')?.innerText==='OK'"),
    '参考图不能识别',
    60
  )
  await evaluate(
    "document.querySelector('.recipe-options').open=true;[...document.querySelectorAll('.recipe-run-panel button')].find(b=>b.innerText.includes('手动确认本次位置')).click()"
  )
  await until(
    () =>
      evaluate(
        "[...document.querySelectorAll('.el-dialog')].some(d=>d.innerText.includes('确认当前照片'))"
      ),
    '手动备用入口没有打开'
  )
  await evaluate(
    "[...document.querySelectorAll('.el-dialog button')].find(b=>b.innerText==='确认区域并检测').click()"
  )
  await until(
    () => evaluate("document.querySelector('.recipe-result')?.innerText.includes('由人工确认')"),
    '手动模式没有明确标识',
    60
  )
  assert.equal(await evaluate("document.querySelector('.recipe-result .el-tag').innerText"), 'OK')
  // 将旧固定安装位配方另存为草稿，在界面明确切换相对排序，不改写旧发布版本。
  const sequenceRecipeId=await evaluate(`(async()=>{
    const rows=await(await fetch('/vision-api/visual-debug/recipes')).json();const old=rows.find(r=>r.id==='${alignedRecipeId}');
    const response=await fetch('/vision-api/visual-debug/recipes',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:'组内相对顺序测试',version:'2.0',base_id:old.id,settings:old.settings,board:old.board})});
    if(!response.ok)throw new Error(await response.text());return(await response.json()).id;
  })()`)
  await navigate('#/vision/plans','检测配方')
  await reloadPage()
  await until(()=>evaluate("[...document.querySelectorAll('.recipe-manager .el-table__row')].some(r=>r.innerText.includes('组内相对顺序测试'))"),'相对顺序草稿未加载')
  await evaluate("[...document.querySelectorAll('.recipe-manager .el-table__row')].find(r=>r.innerText.includes('组内相对顺序测试')).querySelector('button').click()")
  await until(()=>evaluate("Boolean(document.querySelector('.group-check-mode'))"),'检查方式未加载')
  await evaluate("[...document.querySelectorAll('.group-check-mode .el-radio-button')].find(e=>e.innerText.includes('相对顺序')).click()")
  await until(()=>evaluate("Boolean(document.querySelector('.el-message-box'))"),'切换固定安装位没有提示')
  await evaluate("document.querySelector('.el-message-box__btns .el-button--primary').click()")
  await until(()=>evaluate("document.querySelectorAll('.sequence-items .el-table__body-wrapper .el-table__row').length===3"),'原安装位类别未带入相对顺序')
  async function chooseSequenceOption(index,text) {
    const control=await evaluate(`(()=>{const input=document.querySelectorAll('.sequence-options .el-select')[${index}].querySelector('input');input.click();return input.getAttribute('aria-controls')})()`)
    await until(()=>evaluate(`[...document.getElementById(${JSON.stringify(control)}).querySelectorAll('li')].some(e=>e.innerText.includes(${JSON.stringify(text)}))`),'排序选项未展开')
    await evaluate(`[...document.getElementById(${JSON.stringify(control)}).querySelectorAll('li')].find(e=>e.innerText.includes(${JSON.stringify(text)})).click()`)
  }
  await chooseSequenceOption(0,'从上到下');await chooseSequenceOption(1,'产品基准方向')
  await screenshot('relative-sequence-editor-390')
  await evaluate("[...document.querySelectorAll('.el-dialog button')].find(b=>b.innerText==='保存草稿').click()")
  await until(()=>evaluate(`fetch('/vision-api/visual-debug/recipes').then(r=>r.json()).then(rows=>{const r=rows.find(r=>r.id==='${sequenceRecipeId}');return r.settings.regions.length===0&&r.settings.crops[0].sequence?.basis==='reference'})`),'相对规则未持久化或旧固定框未清除')
  await navigate('#/dashboard/console','拍照识别');await reloadPage()
  await until(()=>evaluate("Boolean(document.querySelector('.recipe-options'))"),'排序工作台未就绪')
  await evaluate("document.querySelector('.recipe-options').open=true;document.querySelectorAll('.recipe-run-panel .el-select')[1].click()")
  await until(()=>evaluate("[...document.querySelectorAll('.el-select-dropdown__item')].some(e=>e.innerText.includes('组内相对顺序测试'))"),'工作台没有相对顺序配方')
  await evaluate("[...document.querySelectorAll('.el-select-dropdown__item')].find(e=>e.innerText.includes('组内相对顺序测试')).click();document.querySelector('.recipe-options').open=false")
  await uploadPhoto('board-photo.jpg')
  await until(()=>evaluate("document.querySelector('.recipe-result')?.innerText.includes('相对顺序：')"),'相对顺序推理没有结果',60)
  assert.equal(await evaluate("document.querySelector('.recipe-result .el-tag').innerText"),'OK')
  assert.equal(await evaluate("document.querySelector('.recipe-result').innerText.includes('IPM1-U → IPM1-V → IPM1-W')"),true)
  assert.equal(await evaluate("document.querySelector('.recipe-result').innerText.includes('产品基准方向')"),true)
  await screenshot('relative-sequence-result-390')
  const receiverPort = Number(await readFile(path.join(temp,'receiver.port'),'utf8'))
  const configureScan = (enabled,scanner) => evaluate(`fetch('/vision-api/visual-debug/iot/config',{
    method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({
      enabled:${enabled},scanner:'${scanner}',host:'127.0.0.1',port:${receiverPort},
      token:'test',tenantMark:'test',modelMark:'pcb',deviceMark:'qa'
    })}).then(r=>r.ok)`)
  assert.ok(await configureScan(true,'camera'))
  await uploadPhoto('board-photo.jpg')
  await until(()=>evaluate("Boolean([...document.querySelectorAll('.el-dialog video')].find(v=>v.videoWidth))"),'扫码摄像头未启动')
  await evaluate("document.querySelector('.el-dialog video').closest('.el-dialog').querySelector('.el-dialog__headerbtn').click()")
  await until(()=>evaluate("!document.querySelector('.el-dialog video')?.srcObject"),'扫码相机未释放')
  async function scanBarcode(){
    await evaluate("document.querySelector('.upload-bar input').focus()")
    await command('Input.insertText',{text:'000123'})
    await command('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',windowsVirtualKeyCode:13})
    await command('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13})
    await until(()=>evaluate("!document.querySelector('.quick-result') && !!document.querySelector('.quick-dock .primary-action')"),'上传成功后未清理结果')
  }
  await scanBarcode()
  assert.ok(await configureScan(true,'gun'))
  await uploadPhoto('board-photo.jpg')
  await until(()=>evaluate("document.activeElement.matches('.upload-bar input')"),'扫码枪模式未聚焦输入框')
  await scanBarcode()
  assert.ok(await configureScan(false,'camera'))
  // 局部照片直接整图推理；原配方启用的整板定位在局部模式不执行。
  const localRecipeId=await evaluate(`(async()=>{
    const rows=await(await fetch('/vision-api/visual-debug/recipes')).json();const old=rows.find(r=>r.id==='${sequenceRecipeId}');
    const settings=structuredClone(old.settings);settings.text_verification.enabled=false;
    settings.crops.push({name:'其他组',x:1100,y:400,width:100,height:100,sequence:{items:[{label:'IPM1-U'}]}});
    const response=await fetch('/vision-api/visual-debug/recipes',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:'局部组工作台测试',version:'3.0',base_id:old.id,settings,board:old.board})});
    if(!response.ok)throw new Error(await response.text());return(await response.json()).id;
  })()`)
  await reloadPage()
  await until(()=>evaluate("Boolean(document.querySelector('.recipe-options'))"),'局部工作台未挂载')
  await evaluate("document.querySelector('.recipe-options').open=true;document.querySelectorAll('.recipe-run-panel .el-select')[1].click()")
  await until(()=>evaluate("[...document.querySelectorAll('.el-select-dropdown__item')].some(e=>e.innerText.includes('局部组工作台测试'))"),'局部模板未加载')
  await evaluate("[...document.querySelectorAll('.el-select-dropdown__item')].find(e=>e.innerText.includes('局部组工作台测试')).click();document.querySelector('.recipe-options').open=false")
  await until(()=>evaluate("Boolean(document.querySelector('.inspection-scope-control'))"),'检测范围入口缺失')
  await evaluate("[...document.querySelectorAll('.inspection-scope-control .el-radio-button')].find(e=>e.innerText==='局部组检测').click()")
  await uploadPhoto('local-group.jpg')
  await until(()=>evaluate("document.querySelector('.local-group-scope')?.innerText.includes('UVW组')"),'局部组未匹配',60)
  assert.equal(await evaluate("document.querySelector('.recipe-result .el-tag').innerText"),'本组通过')
  assert.deepEqual(await evaluate("[...document.querySelectorAll('.mobile-quick-inspection .inspection-label-overlay li')].map(row=>row.innerText.trim())"),
    ['IPM1-U：OK', 'IPM1-V：OK', 'IPM1-W：OK'])
  assert.equal(await evaluate("document.querySelector('.local-group-scope').innerText.includes('未检测：其他组')"),true)
  assert.equal(await evaluate("document.querySelectorAll('.roi-results article').length"),0,'局部模式不得再次裁剪照片')
  assert.equal(await evaluate("document.querySelector('.recipe-result').innerText.includes('已按当前图片宽高百分比')"),false)
  await screenshot('local-group-result-390')
  await until(()=>evaluate("document.querySelector('.ai-review-control input[role=switch]:not([disabled])')?.getAttribute('aria-checked')==='false'"),'AI 复核入口未加载或默认被开启')
  assert.equal(await evaluate("document.querySelector('.ai-review-control').innerText.includes('vision-model · http://127.0.0.1:')"),true)
  await evaluate("document.querySelector('.ai-review-control .el-switch__core').click()")
  await uploadPhoto('local-group.jpg')
  await until(()=>evaluate("Boolean(document.querySelector('.ai-review-result'))"),'手机 AI 复核未返回',60)
  assert.equal(await evaluate("document.querySelector('.recipe-result .el-tag').innerText"),'OK')
  assert.equal(await evaluate("document.querySelectorAll('.ai-review-result li').length"),3)
  assert.equal(await evaluate("document.querySelectorAll('.mobile-quick-inspection .inspection-label-overlay .label-ok').length"),3)
  assert.equal(await evaluate("document.querySelector('.quick-status').innerText.includes('UVW组 · OK')"),true)
  await screenshot('local-group-ai-review-390')
  await reloadPage()
  await until(()=>evaluate("document.querySelector('.inspection-scope-control .is-active')?.innerText==='局部组检测'"),'局部检测方式未记住')
  // 相同类别的倒序模板也成为候选，不因顺序能通过就自动选它。
  await evaluate(`(async()=>{
    const rows=await(await fetch('/vision-api/visual-debug/recipes')).json();const row=rows.find(r=>r.id==='${localRecipeId}');const settings=structuredClone(row.settings);
    settings.crops[1].name='倒序组';settings.crops[1].sequence={...settings.crops[0].sequence,items:[...settings.crops[0].sequence.items].reverse()};
    const response=await fetch('/vision-api/visual-debug/recipes/'+row.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:row.name,version:row.version,revision:row.revision,board:row.board,settings})});if(!response.ok)throw new Error(await response.text());
  })()`)
  await reloadPage()
  await until(()=>evaluate("document.querySelector('.inspection-scope-control .is-active')?.innerText==='局部组检测'"),'局部方式没有恢复')
  await uploadPhoto('local-group.jpg')
  await until(()=>evaluate("document.querySelectorAll('.local-group-scope button').length===2"),'多候选未提示选择')
  assert.equal(await evaluate("document.querySelector('.recipe-result .el-tag').innerText"),'待复核')
  await evaluate("[...document.querySelectorAll('.local-group-scope button')].find(b=>b.innerText==='倒序组').click()")
  await until(()=>evaluate("document.querySelector('.recipe-result .el-tag')?.innerText==='本组 NG'"),'错误顺序模板不应通过')
  await uploadPhoto('local-group.jpg')
  await until(()=>evaluate("document.querySelectorAll('.local-group-scope button').length===2"),'下一张照片不应沿用人工选择的组')
  await evaluate("[...document.querySelectorAll('.local-group-scope button')].find(b=>b.innerText==='UVW组').click()")
  await until(()=>evaluate("document.querySelector('.recipe-result .el-tag')?.innerText==='本组通过'"),'候选组选择未执行')
  await screenshot('local-group-selection-390')
  const groupOptions = await evaluate(`(()=>{
    const input = document.querySelector('input[aria-label="本次检测组"]');
    input.scrollIntoView({block:'center'});
    input.click();
    return input.getAttribute('aria-controls');
  })()`)
  await until(()=>evaluate(`[...(document.getElementById(${JSON.stringify(groupOptions)})?.querySelectorAll('li') || [])].some(e=>e.innerText.trim()==='倒序组'&&e.getBoundingClientRect().height>0)`), '固定检测组选项未出现')
  await evaluate(`[...document.getElementById(${JSON.stringify(groupOptions)}).querySelectorAll('li')].find(e=>e.innerText.trim()==='倒序组').click()`)
  await evaluate("[...document.querySelectorAll('.dock-secondary button')].find(b=>b.innerText==='实时识别').click()")
  await until(()=>evaluate("Boolean(document.querySelector('.capture-stage .live-inspection-frame img')?.complete) && document.querySelector('.mobile-quick-inspection .inspection-label-overlay')?.innerText.includes('倒序组 · NG')"),'配方连续识别没有显示对应帧的逐标签结果',60)
  assert.equal(await evaluate("document.querySelectorAll('.mobile-quick-inspection .inspection-label-overlay li').length"),3)
  await screenshot('local-group-video-labels-390')
  await evaluate("document.querySelector('.quick-dock .primary-action').click()")
  await evaluate("[...document.querySelectorAll('.dock-secondary button')].find(b=>b.innerText==='关闭取景').click()")
  // 电脑端同样显示范围开关和局部结果。
  await command('Emulation.setTouchEmulationEnabled',{enabled:false})
  await command('Emulation.setDeviceMetricsOverride',{width:1920,height:1080,deviceScaleFactor:1,mobile:false})
  await until(()=>evaluate("Boolean(document.querySelector('.photo-inspection'))"),'电脑工作台未挂载')
  await evaluate("document.querySelectorAll('.recipe-run-panel .el-select')[1].click()")
  await until(()=>evaluate("[...document.querySelectorAll('.el-select-dropdown__item')].some(e=>e.innerText.includes('局部组工作台测试'))"),'电脑配方未加载')
  await evaluate("[...document.querySelectorAll('.el-select-dropdown__item')].find(e=>e.innerText.includes('局部组工作台测试')).click()")
  await until(()=>evaluate("document.querySelector('.inspection-scope-control .is-active')?.innerText==='局部组检测'"),'电脑端未恢复本账号检测方式')
  await until(()=>evaluate("document.querySelector('.ai-review-control input[role=switch]:not([disabled])')?.getAttribute('aria-checked')==='false'"),'电脑 AI 复核入口未加载')
  assert.equal(await evaluate("document.querySelector('.photo-inspection .inspection-agent-settings button')?.innerText"),'Agent 模型设置')
  await evaluate("document.querySelector('.ai-review-control .el-switch__core').click()")
  await uploadPhoto('local-group.jpg')
  await until(()=>evaluate("document.querySelectorAll('.local-group-scope button').length===2"),'电脑端局部推理未完成')
  assert.equal(await evaluate("document.querySelector('.recipe-result .el-tag').innerText"),'NG')
  assert.equal(await evaluate("document.querySelector('.ai-review-result').innerText.includes('多个组')"),true)
  await screenshot('local-group-desktop-1920')
  await command('Emulation.setTouchEmulationEnabled',{enabled:true,maxTouchPoints:1})
  await command('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true})
  // 历史截图链接失效时移除 frame 参数、保留其他参数，并允许继续导入图片。
  await navigate('#/vision/inference?frame=missing-fixture&keep=yes','视觉调试')
  await until(()=>evaluate("document.querySelector('.debug-page .el-alert--error')?.innerText.includes('调试图片已失效')"),'失效图片未显示可操作的提示')
  await until(()=>evaluate("!location.hash.includes('frame=missing-fixture')"),'失效截图链接未清理')
  assert.equal(await evaluate("location.hash.includes('keep=yes')"),true,'清理截图链接不应删除其他参数')
  assert.equal(await evaluate("[...document.querySelectorAll('.el-message')].some(e=>e.innerText.includes('调试图像不存在'))"),false,'失效图片不应弹出重复通用错误')
  // 调试页使用同一图片和模型运行原图与增强图，检查处理参数的保存入口。
  const enhancementFrameId=await evaluate(`(async()=>{
    const image=await(await fetch('/vision-api/visual-debug/recipes/${recipeId}/reference')).blob();
    const body=new FormData();body.append('file',image,'enhancement-test.png');
    const response=await fetch('/vision-api/visual-debug/frames',{method:'POST',body});
    if(!response.ok)throw new Error(await response.text());return(await response.json()).id;
  })()`)
  await navigate('#/vision/inference?frame='+enhancementFrameId,'视觉调试')
  await until(()=>evaluate("Boolean(document.querySelector('.debug-page .enhancement-fields'))"),'图像处理入口未加载')
  await until(()=>evaluate("Boolean(document.querySelector('.debug-page .source-bar .el-select input'))"),'调试模型尚未加载')
  await evaluate("document.querySelector('.debug-page aside .el-select .el-select__wrapper').click()")
  await until(()=>evaluate("[...document.querySelectorAll('.el-select-dropdown__item')].some(e=>e.innerText.includes('端子测试模型二'))"),'调试模型选项未出现')
  await evaluate("[...document.querySelectorAll('.el-select-dropdown__item')].find(e=>e.innerText.includes('端子测试模型二')).click()")
  await evaluate("document.querySelector('.debug-page .enhancement-fields .el-switch').click()")
  await until(()=>evaluate("Boolean(document.querySelector('.debug-page .enhancement-fields .fields'))"),'图像处理参数未显示')
  await until(()=>evaluate("[...document.querySelectorAll('.debug-page button')].some(b=>b.innerText==='原图与处理图对比'&&!b.disabled)"),'对比按钮不可用')
  await evaluate("[...document.querySelectorAll('.debug-page button')].find(b=>b.innerText==='原图与处理图对比').click()")
  await until(()=>evaluate("document.querySelectorAll('.enhancement-comparison article').length===3"),'图像处理对比未完成',60)
  assert.equal(await evaluate("document.querySelector('.enhancement-comparison').innerText.includes('原图推理')"),true)
  assert.equal(await evaluate("document.querySelector('.enhancement-comparison').innerText.includes('处理后推理')"),true)
  await screenshot('image-enhancement-compare-390')
  // 标注 Agent 配置：从工作区打开，获取模型并保存分别选择的模型。
  await evaluate(`(async()=>{
    const body=new FormData();body.append('file',await (await fetch('/vision-api/visual-debug/recipes/${recipeId}/reference')).blob(),'agent-reference.jpg');
    const image=await (await fetch('/vision-api/annotation/workspace/images',{method:'POST',body})).json();
    const target=await (await fetch('/vision-api/annotation/workspace/images',{method:'POST',body})).json();
    const workspace=await (await fetch('/vision-api/annotation/workspace')).json();
    const response=await fetch('/vision-api/annotation/workspace',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:workspace.revision,classes:['screw'],images:[{asset_id:image.id,name:'agent-reference.jpg',annotations:[{class:0,type:'rect',x:.1,y:.2,width:.2,height:.3}]},{asset_id:target.id,name:'agent-target.jpg',annotations:[]}],current_image_id:image.id})});
    if(!response.ok)throw new Error(await response.text());
  })()`)
  await navigate('#/vision/annotation', '数据标注')
  await until(
    () =>
      evaluate(
        "[...document.querySelectorAll('button')].some(b=>b.innerText.includes('AI辅助标注')&&!b.disabled)"
      ),
    '标注图片未加载'
  )
  await evaluate(
    "[...document.querySelectorAll('button')].find(b=>b.innerText.includes('AI辅助标注')).click()"
  )
  await until(
    () =>
      evaluate("[...document.querySelectorAll('button')].some(b=>b.innerText==='Agent 模型设置')"),
    'Agent 设置入口未出现'
  )
  await evaluate(
    "[...document.querySelectorAll('button')].find(b=>b.innerText==='Agent 模型设置').click()"
  )
  await until(
    () =>
      evaluate(
        'Boolean(document.querySelector(\'input[aria-label="Agent 服务基础地址"]\')?.value)'
      ),
    '模型服务配置未加载'
  )
  assert.equal(
    await evaluate('document.querySelector(\'input[aria-label="Agent API 密钥"]\').value'),
    '',
    '密钥不得回传到输入框'
  )
  await evaluate(
    "[...document.querySelectorAll('button')].find(b=>b.innerText==='获取模型列表').click()"
  )
  await until(
    () => evaluate("document.body.innerText.includes('已获取 2 个模型')"),
    '未获取模型列表'
  )
  async function chooseAgentModel(index, model) {
    const controls = await evaluate(`(() => {
      const input=document.querySelectorAll('.model-grid .el-select')[${index}].querySelector('input');
      input.scrollIntoView({block:'center'});input.click();return input.getAttribute('aria-controls');
    })()`)
    assert.ok(controls, '模型选择器缺少列表关联')
    await until(
      () =>
        evaluate(
          `Boolean([...document.getElementById(${JSON.stringify(controls)}).querySelectorAll('li')].find(e=>e.innerText===${JSON.stringify(model)}))`
        ),
      '模型选项未出现'
    )
    await evaluate(
      `[...document.getElementById(${JSON.stringify(controls)}).querySelectorAll('li')].find(e=>e.innerText===${JSON.stringify(model)}).click()`
    )
    await sleep(300)
  }
  await chooseAgentModel(0, 'vision-model')
  await chooseAgentModel(1, 'text-model')
  await evaluate(
    "[...document.querySelectorAll('button')].find(b=>b.innerText==='测试文本连接').click()"
  )
  await until(
    () => evaluate("document.body.innerText.includes('文本模型连接正常')"),
    '文本模型测试未通过'
  )
  await sleep(350)
  await screenshot('agent-provider-390')
  await evaluate(
    "[...document.querySelectorAll('button')].find(b=>b.innerText==='保存配置').click()"
  )
  await until(
    async () =>
      await evaluate(
        "fetch('/vision-api/agents/provider').then(r=>r.json()).then(v=>v.annotation_model==='vision-model'&&v.report_model==='text-model'&&v.has_api_key&&!('api_key' in v))"
      ),
    'Agent 模型选择未持久化'
  )
  await until(
    () =>
      evaluate(
        "![...document.querySelectorAll('.el-dialog')].some(e=>e.innerText.includes('视觉 Agent 模型服务')&&e.getBoundingClientRect().height>0&&getComputedStyle(e.closest('.el-overlay')).display!=='none')"
      ),
    '模型设置未关闭'
  )
  await evaluate(
    "[...document.querySelectorAll('button')].find(b=>b.innerText==='保存当前图片为标准样本').click()"
  )
  await until(
    () => evaluate("Boolean(document.querySelector('.standard-check'))"),
    '标准核对未显示'
  )
  await until(
    () => evaluate("document.body.innerText.includes('预计 2 次模型请求')"),
    '未显示高清用量预估'
  )
  await evaluate(
    "[...document.querySelectorAll('.el-checkbox')].find(e=>e.innerText.includes('允许将本批目标图片')).querySelector('input').click()"
  )
  await evaluate(
    "[...document.querySelectorAll('button')].find(b=>b.innerText==='生成待审核候选').click()"
  )
  await until(
    () =>
      evaluate(
        "fetch('/vision-api/agents/annotation/tasks').then(r=>r.json()).then(rows=>rows.length>0)"
      ),
    '高清标注未成功入队'
  )
  const annotationTask = await evaluate(
    "fetch('/vision-api/agents/annotation/tasks').then(r=>r.json()).then(rows=>rows[0].task_id)"
  )
  await evaluate(
    `fetch('/vision-api/agents/annotation/qa-run/${annotationTask}',{method:'POST'}).then(async r=>{if(!r.ok)throw new Error(await r.text())})`
  )
  await evaluate(
    "[...document.querySelectorAll('button')].find(b=>b.innerText==='刷新任务与候选').click()"
  )
  await until(() => evaluate("document.body.innerText.includes('共 1 框')"), '任务未显示有效框数量')
  await evaluate(
    "[...document.querySelectorAll('button')].find(b=>b.innerText==='查看生成结果').click()"
  )
  await until(
    () => evaluate("Boolean(document.querySelector('.uncertain-list'))"),
    '待确认目标未保留'
  )
  assert.equal(await evaluate("document.querySelectorAll('.uncertain-list .box-editor').length"), 1)
  assert.ok(
    await evaluate("document.querySelector('.candidate-note').innerText.includes('合成候选')")
  )
  await evaluate("document.querySelector('.uncertain-list').scrollIntoView({block:'start'})")
  await sleep(350)
  await screenshot('annotation-detail-review-390')
  // 未审核前，不写入正式工作区目标图片。
  assert.equal(
    await evaluate(
      "fetch('/vision-api/annotation/workspace').then(r=>r.json()).then(w=>w.images.find(i=>i.name==='agent-target.jpg').annotations.length)"
    ),
    0
  )
  await evaluate(
    "[...document.querySelectorAll('.el-dialog')].find(e=>e.querySelector('.el-dialog__title')?.innerText.startsWith('标注辅助 Agent')).querySelector('.el-dialog__headerbtn').click()"
  )
  await until(
    () =>
      evaluate(
        "[...document.querySelectorAll('button')].some(b=>b.innerText.includes('AI辅助标注')&&!b.disabled)"
      ),
    '关闭审核窗口后工作区未恢复'
  )
  await navigate('#/system/user', '新增用户')
  await until(
    () =>
      evaluate("Array.from(document.querySelectorAll('button')).some(b=>b.innerText==='新增用户')"),
    '用户管理未就绪'
  )
  await evaluate(
    "Array.from(document.querySelectorAll('button')).find(b=>b.innerText==='新增用户').click()"
  )
  await until(
    () => evaluate("Boolean(document.querySelector('.el-dialog input'))"),
    '手机用户弹窗未打开'
  )
  await sleep(350)
  assert.ok(
    await evaluate(
      "document.querySelector('.el-dialog').getBoundingClientRect().width <= innerWidth - 12"
    ),
    '手机弹窗超出屏幕'
  )
  await screenshot('user-dialog-390')
  await evaluate(
    "Array.from(document.querySelectorAll('.el-dialog button')).find(b=>b.innerText==='取消').click()"
  )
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
    'PASS: local whole-image inference, automatic identity matching, scoped verdict, ambiguous choice without trying orders, per-photo reset and remembered scope on desktop/mobile; board recipe photos detect without confirmation dialogs or fabricated manual verification; percent ROI authoring and automatic resolution adaptation; native-resolution annotation tiles, mapped boxes, separate uncertain targets, summary counts and unchanged workspace before review; Agent draft model discovery, protocol settings, model selection, text connection and persisted masked key; historical PT source selection and lineage; board metadata is displayed without a manual confirmation gate; mobile/desktop layouts; photo and continuous camera detection; recipe ROI edit, persistence, publication, mobile confirmation and real ONNX inference; no requests after stop; camera release; remembered model; rotation; logout.'
  )
} catch (error) {
  console.error(error)
  if (socket?.readyState === WebSocket.OPEN) {
    console.error(
      'Browser text:',
      await evaluate('document.body.innerText').catch(() => 'unavailable')
    )
    console.error('Browser errors:', JSON.stringify(errors))
    const shot = await command('Page.captureScreenshot', { format: 'png' }).catch(() => null)
    if (shot)
      await writeFile('.codex-build/mobile-qa/failure.png', Buffer.from(shot.data, 'base64'))
  }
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
