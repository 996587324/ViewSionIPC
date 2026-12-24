<template>
  <el-button v-if="isAdmin" :disabled="disabled" @click="open">Agent 模型设置</el-button>
  <el-dialog
    v-model="visible"
    title="视觉 Agent 模型服务"
    width="min(740px, 96vw)"
    append-to-body
    :close-on-click-modal="false"
  >
    <el-alert
      title="填写服务地址、协议和密钥后获取模型，再为辅助标注、训练报告和工作台 AI 复核选择模型。测试当前填写内容，无需先保存。"
      type="info"
      :closable="false"
    />
    <el-form label-position="top" class="provider-form" :disabled="Boolean(busy)">
      <el-form-item label="接口协议">
        <el-select v-model="form.protocol" aria-label="Agent 接口协议">
          <el-option label="OpenAI 兼容 · Chat Completions" value="openai_chat" />
          <el-option label="OpenAI 兼容 · Responses" value="openai_responses" />
          <el-option label="Anthropic 原生 · Messages" value="anthropic" />
          <el-option label="Ollama 原生" value="ollama" />
        </el-select>
      </el-form-item>
      <el-form-item label="服务基础地址">
        <el-input
          v-model="form.endpoint"
          placeholder="例如 https://你的服务地址/api/v1"
          aria-label="Agent 服务基础地址"
        />
        <p class="field-hint"
          >填写供应商的 API
          地址，不是聊天网页。基础地址和已有的完整接口地址均可，系统按协议补齐路径。</p
        >
      </el-form-item>
      <el-form-item label="API 密钥">
        <el-input
          v-model="key"
          type="password"
          show-password
          autocomplete="new-password"
          aria-label="Agent API 密钥"
          :placeholder="
            hasKey
              ? '已保存，留空沿用；更换地址或协议时须重新填写'
              : '填写密钥；本地免认证服务可留空'
          "
        />
      </el-form-item>
      <el-checkbox v-if="hasKey" v-model="form.clear_api_key"
        >明确清除已保存密钥（免认证服务）</el-checkbox
      >
      <div class="discover-bar">
        <el-button
          type="primary"
          :loading="busy === 'models'"
          :disabled="!form.endpoint"
          @click="fetchModels"
          >获取模型列表</el-button
        >
        <span>{{
          models.length
            ? '已获取 ' + models.length + ' 个模型'
            : '获取后可搜索并选择，也可手动输入模型 ID'
        }}</span>
      </div>
      <div class="model-grid">
        <el-form-item label="辅助标注 Agent · 视觉模型">
          <el-select
            v-model="form.annotation_model"
            filterable
            allow-create
            default-first-option
            clearable
            placeholder="选择或输入支持图片的模型"
            aria-label="辅助标注模型"
          >
            <el-option
              v-for="model in models"
              :key="model.id"
              :value="model.id"
              :label="model.name === model.id ? model.id : model.name + ' · ' + model.id"
            />
          </el-select>
          <el-button
            class="test-button"
            :loading="busy === 'annotation'"
            :disabled="!form.annotation_model"
            @click="testCurrent('annotation')"
            >测试图片输入</el-button
          >
        </el-form-item>
        <el-form-item label="训练报告 Agent · 文本模型">
          <el-select
            v-model="form.report_model"
            filterable
            allow-create
            default-first-option
            clearable
            placeholder="选择或输入报告模型"
            aria-label="训练报告模型"
          >
            <el-option
              v-for="model in models"
              :key="model.id"
              :value="model.id"
              :label="model.name === model.id ? model.id : model.name + ' · ' + model.id"
            />
          </el-select>
          <el-button
            class="test-button"
            :loading="busy === 'report'"
            :disabled="!form.report_model"
            @click="testCurrent('report')"
            >测试文本连接</el-button
          >
        </el-form-item>
        <el-form-item label="工作台 AI 复核 · 视觉模型">
          <el-select
            v-model="form.review_model"
            filterable
            allow-create
            default-first-option
            clearable
            value-on-clear=""
            placeholder="选择或输入支持图片的模型"
            aria-label="工作台 AI 复核模型"
          >
            <el-option
              v-for="model in models"
              :key="model.id"
              :value="model.id"
              :label="model.name === model.id ? model.id : model.name + ' · ' + model.id"
            />
          </el-select>
          <el-button
            class="test-button"
            :loading="busy === 'review'"
            :disabled="!form.review_model"
            @click="testCurrent('review')"
            >测试图片输入</el-button
          >
        </el-form-item>
      </div>
      <p class="field-hint">图片测试使用系统生成的数字图。业务识别精度请用实际样本验证。</p>
      <el-form-item label="启用 Agent 模型服务"><el-switch v-model="form.enabled" /></el-form-item>
    </el-form>
    <div v-if="resolved" class="resolved-addresses">
      <p>模型列表：{{ resolved.models_url }}</p
      ><p>推理接口：{{ resolved.inference_url }}</p>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <el-alert v-if="message" :title="message" type="success" :closable="false" show-icon />
    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
      <el-button type="primary" :loading="busy === 'save'" :disabled="Boolean(busy)" @click="save"
        >保存配置</el-button
      >
    </template>
  </el-dialog>
</template>

<script setup>
  import { reactive, ref, watch } from 'vue'
  import { ElMessage } from 'element-plus'
  import api from '../utils/api'
  import { useAccess } from '../composables/useAccess'
  defineProps({ disabled: Boolean })
  const emit = defineEmits(['saved'])
  const { isAdmin } = useAccess()
  const visible = ref(false),
    busy = ref(''),
    key = ref(''),
    hasKey = ref(false)
  const models = ref([]),
    error = ref(''),
    message = ref(''),
    resolved = ref(null)
  const form = reactive({
    enabled: false,
    protocol: 'openai_chat',
    endpoint: '',
    annotation_model: '',
    report_model: '',
    review_model: '',
    clear_api_key: false
  })
  let revision = 0,
    hydrating = false,
    request
  function invalidate() {
    revision++
    request?.abort()
    request = null
    busy.value = ''
    error.value = ''
    message.value = ''
  }
  watch(
    () => [form.endpoint, form.protocol, key.value, form.clear_api_key],
    () => {
      if (hydrating) return
      invalidate()
      models.value = []
      resolved.value = null
    },
    { flush: 'sync' }
  )
  watch(
    () => [form.annotation_model, form.report_model, form.review_model],
    () => {
      message.value = ''
    }
  )
  watch(visible, (value) => {
    if (!value) invalidate()
  })
  function payload() {
    return { ...form, api_key: key.value || null }
  }
  async function action(kind, work) {
    if (busy.value) return
    const token = ++revision
    request = new AbortController()
    busy.value = kind
    error.value = ''
    message.value = ''
    try {
      const result = await work(request.signal)
      if (token === revision) return result
    } catch (cause) {
      if (token === revision && cause.code !== 'ERR_CANCELED')
        error.value =
          typeof cause.response?.data?.detail === 'string'
            ? cause.response.data.detail
            : '操作失败，请检查地址、协议、密钥和模型权限'
    } finally {
      if (token === revision) {
        busy.value = ''
        request = null
      }
    }
  }
  async function open() {
    invalidate()
    visible.value = true
    models.value = []
    resolved.value = null
    const value = await action('load', (signal) => api.get('/agents/provider', { signal }))
    if (!value) return
    hydrating = true
    for (const name of [
      'enabled',
      'protocol',
      'endpoint',
      'annotation_model',
      'report_model',
      'review_model'
    ])
      form[name] =
        value[name] ?? (name === 'enabled' ? false : name === 'protocol' ? 'openai_chat' : '')
    form.clear_api_key = false
    hasKey.value = value.has_api_key
    key.value = ''
    hydrating = false
  }
  async function fetchModels() {
    const result = await action('models', (signal) =>
      api.post('/agents/provider/models', payload(), { signal, timeout: 180000 })
    )
    if (!result) return
    models.value = result.models
    resolved.value = result
    message.value = result.models.length
      ? '已获取 ' +
        result.models.length +
        ' 个模型' +
        (result.truncated ? '（列表已截断，可手动输入其他模型 ID）' : '') +
        '，请分别选择 Agent 使用的模型'
      : '服务返回空模型列表，可向管理员确认权限或手动输入模型 ID'
  }
  async function testCurrent(agent) {
    const result = await action(agent, (signal) =>
      api.post('/agents/provider/test', { provider: payload(), agent }, { signal, timeout: 120000 })
    )
    if (result) {
      message.value = result.message
      resolved.value = result
    }
  }
  async function save() {
    const result = await action('save', (signal) =>
      api.put('/agents/provider', payload(), { signal })
    )
    if (!result) return
    key.value = ''
    visible.value = false
    ElMessage.success('Agent 模型服务配置已保存')
    emit('saved')
  }
</script>

<style scoped>
  .provider-form {
    margin-top: 20px;
  }
  .provider-form .el-select {
    width: 100%;
  }
  .field-hint {
    margin: 8px 0;
    color: var(--el-text-color-secondary);
    font-size: 13px;
    line-height: 1.6;
  }
  .discover-bar {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
    margin: 18px 0;
  }
  .discover-bar span {
    color: var(--el-text-color-secondary);
    font-size: 13px;
  }
  .model-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px;
  }
  .test-button {
    margin-top: 10px;
  }
  .resolved-addresses {
    background: var(--el-fill-color-light);
    padding: 12px;
    border-radius: 8px;
    font-size: 12px;
    overflow-wrap: anywhere;
    line-height: 1.6;
    margin-bottom: 12px;
  }
  @media (max-width: 600px) {
    .model-grid {
      grid-template-columns: 1fr;
      gap: 0;
    }
  }
</style>
