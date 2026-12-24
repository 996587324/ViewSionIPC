<template>
  <div class="upload-bar">
    <template v-if="upload">
      <strong>{{ verdict }} · {{ labels[state] || '正在核对上传状态' }}</strong>
      <template v-if="state === 'waiting'">
        <ElButton
          v-if="upload.scanner === 'camera'"
          :disabled="reading"
          type="primary"
          @click="startCamera"
          >实时扫码</ElButton
        >
        <template v-if="upload.scanner !== 'gun'">
          <input
            :key="upload.id + '-photo'"
            ref="photoInput"
            hidden
            type="file"
            accept="image/*"
            capture="environment"
            @change="scanPhoto"
          />
          <input
            :key="upload.id + '-album'"
            ref="albumInput"
            hidden
            type="file"
            accept="image/*"
            @change="scanPhoto"
          />
          <ElButton type="primary" :loading="reading" @click="photoInput.click()">{{
            reading ? '识别中' : '拍照扫码'
          }}</ElButton>
          <ElButton :disabled="reading" @click="albumInput.click()">相册选码</ElButton>
        </template>
        <ElInput
          ref="input"
          v-model="barcode"
          :disabled="reading"
          maxlength="256"
          placeholder="扫描条码或输入后回车"
          @keydown.enter.prevent="submit"
        />
        <ElButton :disabled="reading || !barcode.trim()" @click="submit">提交</ElButton>
        <ElButton text :disabled="reading" @click="discard">放弃本次</ElButton>
      </template>
      <span v-else>{{ barcode }}</span>
      <ElButton v-if="state === 'queued'" type="primary" @click="emit('release')"
        >后台补传，检测下一件</ElButton
      >
      <ElButton v-if="state === 'offline'" @click="refresh()">重新查询</ElButton>
      <ElButton v-if="state === 'offline'" text @click="discard">放弃本次</ElButton>
      <span v-if="message" role="alert">{{ message }}</span>
    </template>
    <ElButton link type="primary" @click="history">上传记录</ElButton>
    <ElButton v-if="isAdmin" link type="primary" @click="settings">上传配置</ElButton>
  </div>
  <ElDialog
    v-model="camera"
    title="扫描产品条码"
    append-to-body
    width="min(92vw,500px)"
    @close="!reading && stop()"
  >
    <video ref="video" autoplay muted playsinline style="width: 100%"></video>
    <ElButton @click="switchToPhoto">改用拍照扫码</ElButton>
  </ElDialog>
  <ElDialog v-model="showRecords" title="扫码上传记录" append-to-body width="min(94vw,760px)">
    <ElButton @click="history">刷新</ElButton>
    <ElTable :data="rows" max-height="55vh">
      <ElTableColumn label="检测时间" min-width="158"
        ><template #default="{ row }">{{
          new Date(row.created).toLocaleString()
        }}</template></ElTableColumn
      >
      <ElTableColumn label="条码" prop="barcode" min-width="140" />
      <ElTableColumn label="判定" prop="verdict" width="65" />
      <ElTableColumn label="状态" min-width="140"
        ><template #default="{ row }"
          >{{ labels[row.state] }} · {{ row.attempts }} 次<br />{{ row.error }}</template
        ></ElTableColumn
      >
    </ElTable>
  </ElDialog>
  <ElDialog v-model="showSettings" title="工作台数据上传" append-to-body width="min(94vw,580px)">
    <ElForm v-if="cfg" label-position="top" class="upload-form">
      <ElFormItem label="启用扫码自动上传"
        ><ElSwitch v-model="cfg.enabled" /> OK、NG 均上传</ElFormItem
      >
      <ElFormItem label="扫码方式"
        ><ElRadioGroup v-model="cfg.scanner"
          ><ElRadio value="camera">实时扫码</ElRadio>
          <ElRadio value="photo">拍照扫码</ElRadio>
          <ElRadio value="gun">外接扫码枪（回车结束）</ElRadio></ElRadioGroup
        >
        <small v-if="cfg.scanner === 'photo'"
          >检测后点击拍照或选择相册图片。请只拍一个产品条码，识别成功后自动上传条码和检测结果，条码照片仅在本机处理。</small
        >
      </ElFormItem>
      <ElFormItem label="检测配方"
        ><ElSelect
          v-model="cfg.recipe"
          clearable
          placeholder="所有有 OK / NG 判定的配方"
          @clear="cfg.recipe = ''"
          ><ElOption
            v-for="r in recipes"
            :key="r.id"
            :label="r.name + ' / v' + r.version"
            :value="r.id" /></ElSelect
      ></ElFormItem>
      <ElFormItem label="传输协议"
        ><ElRadioGroup v-model="cfg.protocol" @change="cfg.port = null"
          ><ElRadio value="http">HTTP</ElRadio><ElRadio value="mqtt">MQTT</ElRadio></ElRadioGroup
        ></ElFormItem
      >
      <ElFormItem label="服务器地址">
        <ElInput
          v-model.trim="cfg.host"
          placeholder="输入域名、IPv4 或粘贴完整地址"
          @change="normalizeAddress"
        />
        <small v-if="cfg.protocol === 'http'"
          >粘贴完整上传地址后，自动填写 HTTPS、端口和三个平台标识。请核对下方上传地址。</small
        >
        <small v-else>例如 mqtts://iot.example.com 或 192.168.1.100，无需填写主题。</small>
      </ElFormItem>
      <ElFormItem label="端口（可选）">
        <ElInput
          v-model.trim="cfg.port"
          clearable
          inputmode="numeric"
          :placeholder="'留空使用默认端口 ' + defaultPort + '，也可填写 1–65535'"
        />
        <ElCheckbox v-model="cfg.tls">{{
          cfg.protocol === 'http' ? '使用 HTTPS（TLS）' : '使用 MQTT over TLS'
        }}</ElCheckbox>
        <small
          >平台地址没有端口时请留空。{{
            cfg.protocol === 'http' ? 'HTTPS 请勾选上方选项。' : ''
          }}</small
        >
      </ElFormItem>
      <ElFormItem v-for="(name, key) in marks" :key="key" :label="name"
        ><ElInput v-model.trim="cfg[key]" :placeholder="markHints[key]"
      /></ElFormItem>
      <template v-if="cfg.protocol === 'http'">
        <ElFormItem label="Token（可选）">
          <ElInput
            v-model.trim="cfg.token"
            :disabled="cfg.clearToken"
            type="password"
            :placeholder="
              cfg.hasToken
                ? '已设置，服务器地址不变时留空保留'
                : '无需认证时留空，不发送 Token 请求头'
            "
          />
          <ElCheckbox v-if="cfg.hasToken" v-model="cfg.clearToken" @change="cfg.token = ''">
            清除已保存的 Token，后续上传不发送
          </ElCheckbox>
        </ElFormItem>
        <ElFormItem label="成功业务码"
          ><ElInput
            v-model.trim="cfg.successCode"
            placeholder="可选，例如 200。平台返回 success=false 时均判为失败"
        /></ElFormItem>
      </template>
      <template v-else>
        <ElFormItem label="Client ID"
          ><ElInput v-model.trim="cfg.clientId" placeholder="例如 station01，留空使用设备标识"
        /></ElFormItem>
        <ElFormItem label="用户名"
          ><ElInput v-model="cfg.username" placeholder="MQTT 登录用户名，允许匿名时可留空"
        /></ElFormItem>
        <ElFormItem label="密码"
          ><ElInput
            v-model="cfg.password"
            type="password"
            :placeholder="
              cfg.hasPassword ? '已设置，地址不变时留空保留' : 'MQTT 登录密码，匿名时留空'
            "
        /></ElFormItem>
        <p>QoS 1，收到代理发布确认后完成。</p>
      </template>
      <p class="path"
        >{{ cfg.protocol === 'http' ? '上传地址' : 'MQTT 主题' }}<br />{{ preview }}</p
      >
      <ElFormItem label="字段映射（每行 原字段=平台字段）"
        ><ElInput
          v-model="mapping"
          type="textarea"
          :rows="3"
          placeholder="SN=产品条码&#10;IPM1_U1=ds201"
      /></ElFormItem>
      <p
        >可映射
        SN、InspectionId、timestamp、Station、RecipeName、RecipeVersion、ModelName、Duration、Result、Scope、TotalCount、OKCount、NGCount、NGReason、AIReview、AIReason
        和接线标签（将 - 换成 _）。</p
      >
    </ElForm>
    <template #footer
      ><ElButton @click="showSettings = false">取消</ElButton
      ><ElButton type="primary" @click="save">保存</ElButton></template
    >
  </ElDialog>
</template>
<script setup>
  import { computed, ref, watch, nextTick, onUnmounted, onDeactivated, onActivated } from 'vue'
  import { ElMessage, ElMessageBox } from 'element-plus'
  import api from '../utils/api'
  import { parseUploadAddress } from '../utils/uploadAddress'
  import { decodeBarcodePhoto } from '../utils/barcodePhoto.mjs'
  import { useAccess } from '../composables/useAccess'
  const props = defineProps({ upload: Object, verdict: String })
  const emit = defineEmits(['release'])
  const { isAdmin } = useAccess()
  const base = '/visual-debug/iot'
  const marks = { tenantMark: '租户标识', modelMark: '物模型标识', deviceMark: '设备标识' }
  const markHints = {
    tenantMark: '平台分配的租户标识，例如 factory01',
    modelMark: '平台中的物模型标识，例如 pcb，非 YOLO 模型名',
    deviceMark: '平台登记的设备标识，例如 station01'
  }
  const defaultPort = computed(() => {
    const { protocol, tls } = cfg.value
    if (protocol === 'mqtt') return tls ? 8883 : 1883
    return tls ? 443 : 80
  })
  const preview = computed(() => {
    const { protocol, tls, host, port, tenantMark, modelMark, deviceMark } = cfg.value
    const topic = `v2/${tenantMark || '{租户标识}'}/${modelMark || '{物模型标识}'}/${deviceMark || '{设备标识}'}/telemetry`
    if (protocol === 'mqtt') return topic
    return `${tls ? 'https' : 'http'}://${host || '{服务器地址}'}${port ? ':' + port : ''}/transport/${topic}`
  })
  const labels = {
    waiting: '等待扫码',
    ready: '等待上传',
    sending: '上传中',
    retry: '首次失败，准备重试',
    queued: '已加入重试队列',
    sent: '上传成功',
    offline: '状态待确认'
  }
  const cfg = ref(),
    recipes = ref([]),
    mapping = ref(''),
    rows = ref([]),
    showRecords = ref(false),
    showSettings = ref(false)
  async function settings() {
    const [config, list] = await Promise.all([
      api.get(base + '/config'),
      api.get('/visual-debug/recipes')
    ])
    cfg.value = config
    recipes.value = list
    mapping.value = Object.entries(config.fields)
      .map((pair) => pair.join('='))
      .join('\n')
    showSettings.value = true
  }
  function normalizeAddress() {
    try {
      Object.assign(cfg.value, parseUploadAddress(cfg.value.host, cfg.value.protocol))
      return true
    } catch (error) {
      ElMessage.warning({ message: error.message, grouping: true })
      return false
    }
  }
  async function save() {
    if (!normalizeAddress()) return
    const { host, port, enabled } = cfg.value
    if (enabled && !host) return ElMessage.warning('启用上传时请填写服务器地址')
    if (
      port != null &&
      port !== '' &&
      (!/^\d+$/.test(port) || Number(port) < 1 || Number(port) > 65535)
    )
      return ElMessage.warning('端口可留空，填写时请输入 1–65535 的整数')
    const fields = {}
    for (const line of mapping.value.split('\n')) {
      if (!line.trim()) continue
      const parts = line.split('=').map((s) => s.trim())
      if (parts.length !== 2 || !parts[0] || !parts[1] || Object.hasOwn(fields, parts[0]))
        return ElMessage.warning('请检查字段映射格式和重复项')
      fields[parts[0]] = parts[1]
    }
    await api.put(base + '/config', { ...cfg.value, port: port ? Number(port) : null, fields })
    showSettings.value = false
    ElMessage.success('配置已保存，下次检测使用新的扫码设置')
  }
  async function history() {
    rows.value = await api.get(base + '/records')
    showRecords.value = true
  }
  const state = ref(''),
    barcode = ref(''),
    message = ref(''),
    input = ref(),
    camera = ref(false),
    video = ref()
  let timer,
    controls,
    epoch = 0,
    readerVersion = 0,
    active = true
  const photoInput = ref(),
    albumInput = ref(),
    reading = ref(false)
  function switchToPhoto() {
    stop()
    photoInput.value?.click()
  }
  async function scanPhoto(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file || !active || reading.value || state.value !== 'waiting') return
    const id = props.upload?.id
    const version = ++readerVersion
    reading.value = true
    message.value = ''
    try {
      const code = await decodeBarcodePhoto(file)
      if (
        !active ||
        version !== readerVersion ||
        id !== props.upload?.id ||
        state.value !== 'waiting'
      )
        return
      barcode.value = code
      submit()
    } catch (error) {
      if (version === readerVersion)
        message.value =
          error instanceof DOMException || error instanceof TypeError
            ? '无法读取照片，请重拍或选择清晰的 JPG、PNG 图片'
            : error.message
    } finally {
      if (version === readerVersion) reading.value = false
    }
  }
  function stop() {
    readerVersion++
    reading.value = false
    controls?.stop()
    controls = null
    video.value?.srcObject?.getTracks().forEach((track) => track.stop())
    camera.value = false
  }
  async function startCamera() {
    if (camera.value || state.value !== 'waiting') return
    const current = ++readerVersion
    camera.value = true
    message.value = ''
    await nextTick()
    try {
      const { BrowserMultiFormatReader } = await import('@zxing/browser')
      if (current !== readerVersion) return
      const scanner = await new BrowserMultiFormatReader().decodeFromConstraints(
        { video: { facingMode: { ideal: 'environment' } }, audio: false },
        video.value,
        (result) => {
          if (current !== readerVersion || !result) return
          barcode.value = result.getText()
          stop()
          void submit()
        }
      )
      if (current !== readerVersion) scanner.stop()
      else controls = scanner
    } catch {
      if (current !== readerVersion) return
      stop()
      message.value = '无法开启扫码，请使用 HTTPS 并允许相机权限，或手动输入条码。'
    }
  }
  async function discard() {
    const id = props.upload.id
    await ElMessageBox.confirm('放弃本件待扫码的检测结果？', '重新检测', { type: 'warning' })
      .catch(() => false)
      .then((ok) => {
        if (ok && id === props.upload?.id && ['waiting', 'offline'].includes(state.value)) release()
      })
  }
  function pendingCode(id, value) {
    const key = 'vision:pending-barcode:' + id
    try {
      if (value === undefined) return localStorage.getItem(key)
      if (value) localStorage.setItem(key, value)
      else localStorage.removeItem(key)
    } catch {
      return null
    }
  }
  function release() {
    pendingCode(props.upload.id, '')
    emit('release')
  }
  async function refresh(bind = false, auto = false) {
    const id = props.upload?.id
    if (!id || !active) return
    const token = ++epoch
    clearTimeout(timer)
    const path = base + '/records/' + id
    try {
      const row =
        bind === true
          ? await api.post(path, { barcode: barcode.value.trim() }, { suppressErrorMessage: true })
          : await api.get(path, { suppressErrorMessage: true })
      if (token !== epoch || id !== props.upload?.id) return
      state.value = row.state
      message.value = row.error
      if (row.barcode) {
        barcode.value = row.barcode
        pendingCode(id, '')
      }
      if (row.state === 'sent') {
        ElMessage.success('条码 ' + row.barcode + ' 上传成功')
        release()
      } else if (row.state === 'waiting') {
        const saved = pendingCode(id)
        if (saved) {
          barcode.value = saved
          submit()
        } else if (auto && props.upload.scanner === 'camera') void startCamera()
        else if (props.upload.scanner === 'gun') nextTick(() => input.value?.focus())
      } else timer = setTimeout(() => refresh(), row.state === 'queued' ? 5000 : 1000)
    } catch (error) {
      if (token !== epoch) return
      if (bind && error.response?.status >= 400 && error.response.status < 500) pendingCode(id, '')
      const detail = error.response?.data?.detail
      message.value = typeof detail === 'string' ? detail : '连接异常，请重新查询'
      state.value = 'offline'
      if (!error.response) timer = setTimeout(() => refresh(), 5000)
    }
  }
  function submit() {
    if (state.value !== 'waiting' || !barcode.value.trim()) return
    pendingCode(props.upload.id, barcode.value.trim())
    state.value = 'ready'
    void refresh(true)
  }
  function pause() {
    active = false
    epoch++
    clearTimeout(timer)
    stop()
  }
  function init() {
    epoch++
    clearTimeout(timer)
    stop()
    state.value = ''
    message.value = ''
    barcode.value = ''
    void refresh(false, true)
  }
  watch(() => props.upload?.id, init, { immediate: true })
  onDeactivated(pause)
  onUnmounted(pause)
  onActivated(() => {
    if (!active) {
      active = true
      void refresh()
    }
  })
</script>
<style scoped>
  .upload-bar {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    margin-bottom: 8px;
    overflow-wrap: anywhere;
  }
  .upload-bar .el-input {
    flex: 1;
    min-width: 150px;
    max-width: 320px;
  }
  .upload-bar .el-button {
    margin-left: 0;
  }
  .upload-bar [role='alert'] {
    color: var(--el-color-danger);
  }
  .upload-form {
    max-height: 60vh;
    overflow: auto;
    padding: 0 10px;
  }
  .upload-form small {
    width: 100%;
    line-height: 1.6;
    color: var(--el-text-color-secondary);
  }
  .upload-form p {
    font-size: 13px;
    overflow-wrap: anywhere;
    margin-bottom: 12px;
  }
  .path {
    color: var(--el-color-primary);
  }
</style>
