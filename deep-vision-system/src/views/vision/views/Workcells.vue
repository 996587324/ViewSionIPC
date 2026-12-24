<template>
  <div class="workcells" v-loading="loading">
    <div class="page-heading">
      <div><h1>工位联动</h1><p>发布经过验证的模型，复核现场样本，再形成可追溯的训练数据。</p></div>
      <el-button @click="refresh">刷新</el-button>
    </div>

    <el-tabs v-model="tab">
      <el-tab-pane label="工位与模型发布" name="devices">
        <section v-if="isAdmin" class="panel">
          <h2>绑定新工位</h2>
          <el-form inline @submit.prevent="createDevice">
            <el-form-item label="工位名（连接 ID）"
              ><el-input
                v-model.trim="newDevice.name"
                maxlength="100"
                placeholder="空调一线-外观检测"
            /></el-form-item>
            <el-form-item label="产品型号"
              ><el-input v-model="newDevice.product" placeholder="与上位机配方一致"
            /></el-form-item>
            <el-form-item label="配方工位编号"
              ><el-input v-model="newDevice.station" placeholder="与上位机配方一致"
            /></el-form-item>
            <el-button type="primary" native-type="submit" :loading="saving">创建工位</el-button>
          </el-form>
          <p
            >工位名唯一，上位机填写同一连接 ID
            和设备凭证。产品型号、配方工位编号用于匹配模型与视觉方案。</p
          >
        </section>

        <section class="panel">
          <h2>工位运行状态</h2>
          <el-table :data="devices" empty-text="尚未绑定工位">
            <el-table-column prop="name" label="工位名称" min-width="130" />
            <el-table-column label="连接 ID" min-width="170">
              <template #default="{ row }">{{ row.connection_id || row.id }}</template>
            </el-table-column>
            <el-table-column label="产品 / 工位" min-width="160"
              ><template #default="{ row }"
                >{{ row.product }} / {{ row.station }}</template
              ></el-table-column
            >
            <el-table-column label="平台分配" min-width="150"
              ><template #default="{ row }">{{
                releaseName(row.desired_release)
              }}</template></el-table-column
            >
            <el-table-column label="实际启用" min-width="150"
              ><template #default="{ row }">{{
                releaseName(row.active_release)
              }}</template></el-table-column
            >
            <el-table-column label="ONNX 生成与下发" min-width="200">
              <template #default="{ row }">{{ deliveryText(row) }}</template>
            </el-table-column>
            <el-table-column label="最近通信" width="170"
              ><template #default="{ row }">{{ date(row.last_seen) }}</template></el-table-column
            >
            <el-table-column label="同步报告" min-width="170"
              ><template #default="{ row }">{{ reportText(row.report) }}</template></el-table-column
            >
            <el-table-column v-if="isAdmin || canPublish" label="管理" width="450">
              <template #default="{ row }">
                <el-button
                  v-if="canPublish && canExport"
                  size="small"
                  @click="openModelSource(row)"
                >
                  指定训练模型
                </el-button>
                <el-button v-if="canPublish" size="small" @click="openAssignment(row)"
                  >分配 / 回滚</el-button
                >
                <el-button v-if="isAdmin" size="small" @click="rotate(row)">轮换凭证</el-button>
                <el-button v-if="isAdmin" size="small" @click="toggle(row)">{{
                  row.enabled ? '停用' : '启用'
                }}</el-button>
                <el-button
                  v-if="isAdmin"
                  size="small"
                  type="danger"
                  :disabled="saving"
                  @click="deleteDevice(row)"
                  >删除</el-button
                >
              </template>
            </el-table-column>
          </el-table>
        </section>

        <section v-if="canPublish" class="panel">
          <h2>从 ONNX 导出任务发布版本</h2>
          <p
            >先在模型中心完成 ONNX 导出。发布清单锁定标签、文件哈希和适用产品；同名版本不能覆盖。</p
          >
          <el-form label-position="top" @submit.prevent="publish">
            <div class="form-grid">
              <el-form-item label="已完成的 ONNX 导出"
                ><el-select v-model="publication.export_task_id" placeholder="请选择导出任务"
                  ><el-option
                    v-for="task in exports"
                    :key="task.task_id"
                    :value="task.task_id"
                    :label="`${task.task_id} · ${task.config.model_path || ''}`" /></el-select
              ></el-form-item>
              <el-form-item label="模型名称">
                <el-input v-model="publication.name" maxlength="100" />
              </el-form-item>
              <el-form-item label="版本号"
                ><el-input v-model="publication.version" maxlength="50" placeholder="例如 1.0.0"
              /></el-form-item>
              <el-form-item label="产品型号"
                ><el-input v-model="publication.product" maxlength="100"
              /></el-form-item>
              <el-form-item label="工位编号"
                ><el-input v-model="publication.station" maxlength="100"
              /></el-form-item>
              <el-form-item label="验证结论（至少 10 字）"
                ><el-input
                  v-model="publication.evaluation_note"
                  type="textarea"
                  maxlength="4000"
                  show-word-limit
                  placeholder="记录验证数据、漏检/误检和耗时；发布后还需现场试跑。"
              /></el-form-item>
            </div>
            <el-alert
              v-if="publicationError"
              :title="publicationError"
              type="error"
              :closable="false"
              show-icon
              class="mb-3"
            />
            <el-button type="primary" native-type="submit" :loading="saving"
              >发布固定版本</el-button
            >
          </el-form>
        </section>

        <section class="panel">
          <h2>已发布模型</h2>
          <p>撤回后停止新分配和下发，保留版本与现场样本的关联。</p>
          <el-table :data="releases">
            <el-table-column prop="name" label="模型" />
            <el-table-column prop="version" label="版本" width="100" />
            <el-table-column prop="product" label="产品" />
            <el-table-column prop="station" label="工位" />
            <el-table-column label="类别"
              ><template #default="{ row }">{{ row.labels.join(', ') }}</template></el-table-column
            >
            <el-table-column prop="evaluation_note" label="验证结论" min-width="220" />
            <el-table-column label="状态" width="100">
              <template #default="{ row }">
                <el-tag :type="row.withdrawn_at ? 'info' : 'success'">
                  {{ row.withdrawn_at ? '已撤回' : '已发布' }}
                </el-tag>
              </template>
            </el-table-column>
            <el-table-column v-if="canPublish" label="操作" width="145">
              <template #default="{ row }">
                <el-button
                  v-if="!row.withdrawn_at"
                  link
                  type="danger"
                  :disabled="saving"
                  @click="withdrawRelease(row)"
                  >撤回</el-button
                >
                <el-button link type="danger" :disabled="saving" @click="deleteRelease(row)">
                  删除
                </el-button>
              </template>
            </el-table-column>
          </el-table>
        </section>
      </el-tab-pane>

      <el-tab-pane label="现场样本与复核" name="samples">
        <section class="panel">
          <div class="sample-actions">
            <el-select v-model="statusFilter" style="width: 160px" @change="refresh">
              <el-option value="" label="全部状态" />
              <el-option
                v-for="(label, value) in statuses"
                :key="value"
                :value="value"
                :label="label"
              />
            </el-select>
            <el-input v-model="datasetName" placeholder="新数据集名称" style="width: 240px" />
            <el-button v-if="canReview" :loading="saving" @click="freezeDataset"
              >用所选已通过样本生成数据集</el-button
            >
          </div>
          <p
            >仅审核通过的样本进入训练。请同时选择历史有效样本和新错例；同一产品或相同图片不会跨训练/验证集。列表最多显示最近
            500 条。</p
          >
          <el-table :data="samples" @selection-change="selection = $event" row-key="id">
            <el-table-column
              type="selection"
              width="45"
              :selectable="(row) => row.status === 'approved'"
            />
            <el-table-column label="现场图片" width="120"
              ><template #default="{ row }"
                ><img
                  class="thumbnail"
                  :src="imageUrl(row)"
                  loading="lazy"
                  @click="selected = row" /></template
            ></el-table-column>
            <el-table-column label="来源" min-width="180"
              ><template #default="{ row }"
                >{{ row.metadata.product }} / {{ row.metadata.station }}<br />{{
                  row.metadata.product_code || '未录入条码'
                }}</template
              ></el-table-column
            >
            <el-table-column label="原判定" width="90"
              ><template #default="{ row }">{{ row.metadata.verdict }}</template></el-table-column
            >
            <el-table-column label="原因" width="100"
              ><template #default="{ row }">{{
                reasons[row.reason] || row.metadata.reason
              }}</template></el-table-column
            >
            <el-table-column label="复核状态" width="120"
              ><template #default="{ row }"
                >{{ statuses[row.status] }} · v{{ row.revision }}</template
              ></el-table-column
            >
            <el-table-column prop="editor" label="标注人" width="100" />
            <el-table-column prop="reviewer" label="审核人" width="100" />
            <el-table-column label="操作" width="170"
              ><template #default="{ row }"
                ><el-button size="small" @click="selected = row">查看</el-button
                ><el-button v-if="canEdit" size="small" @click="annotate(row)"
                  >标注 / 修正</el-button
                ></template
              ></el-table-column
            >
          </el-table>
        </section>
      </el-tab-pane>
    </el-tabs>

    <el-dialog
      v-model="modelSourceOpen"
      title="指定工位模型并自动生成 ONNX"
      width="min(700px, 95vw)"
    >
      <p
        >目标工位：{{ modelSourceDevice?.name }} · {{ modelSourceDevice?.product }} /
        {{ modelSourceDevice?.station }}</p
      >
      <el-form label-position="top" @submit.prevent="assignModelSource">
        <el-form-item label="训练权重">
          <el-select
            v-model="modelSource.model_path"
            filterable
            placeholder="选择已训练的 PT 模型"
            style="width: 100%"
          >
            <el-option
              v-for="model in modelSources"
              :key="model.path"
              :value="model.path"
              :label="model.display_name || model.name"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="模型名称">
          <el-input
            v-model.trim="modelSource.name"
            maxlength="100"
            placeholder="例如：空调外观检测"
          />
        </el-form-item>
        <el-alert
          title="保存后自动导出兼容上位机的 ONNX，完成后下发到此工位。上位机后台自动获取文件，现场试跑后再启用。"
          type="info"
          :closable="false"
        />
        <el-button native-type="submit" type="primary" :loading="saving" class="mt-4"
          >生成 ONNX 并下发</el-button
        >
      </el-form>
    </el-dialog>

    <el-dialog
      v-model="credentialOpen"
      title="保存工位凭证"
      width="min(700px, 95vw)"
      :close-on-click-modal="false"
    >
      <p
        >凭证仅显示本次，请填入对应上位机的“平台联动与模型同步”。关闭窗口后无法再次查看，可轮换生成新凭证。</p
      >
      <el-form label-position="top"
        ><el-form-item label="工位名（上位机连接 ID）"
          ><el-input
            :model-value="credential.connection_id || credential.id"
            readonly /></el-form-item
        ><el-form-item label="设备凭证"
          ><el-input
            :model-value="credential.token"
            readonly
            type="password"
            show-password /></el-form-item
      ></el-form>
    </el-dialog>

    <el-dialog v-model="assignmentOpen" title="分配模型 / 回滚版本" width="min(600px, 95vw)">
      <p
        >{{ assignmentDevice?.name }} · {{ assignmentDevice?.product }} /
        {{ assignmentDevice?.station }}</p
      >
      <el-select
        v-model="assignedRelease"
        clearable
        placeholder="选择匹配的已发布版本"
        style="width: 100%"
        ><el-option
          v-for="release in compatibleReleases"
          :key="release.id"
          :value="release.id"
          :label="`${release.name} / v${release.version}`"
      /></el-select>
      <p>分配后上位机后台接收；实际启用需现场验证并激活。清空分配不会停止当前本地检测。</p>
      <template #footer
        ><el-button type="primary" :loading="saving" @click="assignRelease"
          >保存分配</el-button
        ></template
      >
    </el-dialog>

    <el-dialog
      :model-value="!!selected"
      @close="selected = null"
      title="现场样本复核"
      width="min(1100px, 95vw)"
      top="4vh"
    >
      <template v-if="selected">
        <p
          >{{ selected.metadata.product }} / {{ selected.metadata.station }} · 原判定
          {{ selected.metadata.verdict }} · {{ selected.metadata.message }}</p
        >
        <el-checkbox v-model="showPredictions">叠加现场预测（橙色虚线）</el-checkbox>
        <svg
          class="review-image"
          :viewBox="`0 0 ${selected.metadata.width} ${selected.metadata.height}`"
        >
          <image
            :href="imageUrl(selected)"
            :width="selected.metadata.width"
            :height="selected.metadata.height"
          />
          <g
            v-if="showPredictions"
            fill="none"
            stroke="#f59e0b"
            :stroke-width="Math.max(2, selected.metadata.width / 500)"
            stroke-dasharray="8 5"
          >
            <rect
              v-for="(box, index) in selected.metadata.predictions"
              :key="index"
              :x="box.x"
              :y="box.y"
              :width="box.width"
              :height="box.height"
            />
          </g>
          <g
            v-for="(box, index) in selected.labels"
            :key="index"
            fill="none"
            stroke="#16a34a"
            :stroke-width="Math.max(2, selected.metadata.width / 500)"
          >
            <rect :x="box.x" :y="box.y" :width="box.width" :height="box.height" />
          </g>
        </svg>
        <p
          >绿色框为人工标签；原现场预测保存在记录中。类别：{{
            selected.classes.join(', ') || '尚未标注'
          }}；无框样本需要人工确认。</p
        >
        <p
          >模型版本：{{ releaseName(selected.metadata.release_id) }} · 原配方 v{{
            selected.metadata.recipe_version
          }}
          · {{ selected.metadata.captured_at }}</p
        >
        <p v-if="selected.metadata.plan_version">
          视觉方案 v{{ selected.metadata.plan_version }} · 下发任务
          {{ selected.metadata.plan_deployment_id }}
        </p>
        <el-table :data="selected.metadata.predictions" max-height="180"
          ><el-table-column prop="label" label="现场预测类别" /><el-table-column
            prop="confidence"
            label="置信度" /><el-table-column prop="x" label="原图 X" /><el-table-column
            prop="y"
            label="原图 Y"
        /></el-table>
        <el-input v-model="reviewNote" type="textarea" placeholder="审核意见" />
        <p v-if="selected.review_note">上次审核意见：{{ selected.review_note }}</p>
        <template v-if="canReview && selected.status === 'submitted'">
          <el-button type="success" :disabled="sameEditor" :loading="saving" @click="review(true)"
            >审核通过</el-button
          >
          <el-button type="warning" :disabled="sameEditor" :loading="saving" @click="review(false)"
            >退回修改</el-button
          >
          <span v-if="sameEditor">请由另一位审核员审核自己的标注。</span>
        </template>
        <el-button v-if="canEdit" @click="annotate(selected)">进入标注编辑器</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
  import { computed, onMounted, reactive, ref, watch } from 'vue'
  import { useRoute, useRouter } from 'vue-router'
  import { ElMessage, ElMessageBox } from 'element-plus'
  import api, { resourceUrl } from '../utils/api'
  import { useAccess } from '../composables/useAccess'
  import { useUserStore } from '@/store/modules/user'

  const router = useRouter()
  const route = useRoute()
  const userStore = useUserStore()
  const { isAdmin, canEdit, canReview, canPublish, canExport } = useAccess()
  const tab = ref(route.query.tab === 'samples' ? 'samples' : 'devices')
  const loading = ref(false),
    saving = ref(false)
  const devices = ref([]),
    releases = ref([]),
    samples = ref([]),
    exports = ref([]),
    selection = ref([])
  const statusFilter = ref(''),
    datasetName = ref('现场复核数据集')
  const statuses = {
    pending: '待复核',
    draft: '标注中',
    submitted: '待审核',
    approved: '审核通过',
    rejected: '退回修改'
  }
  const reasons = {
    correct: '识别正确',
    missed: '漏检',
    'false-positive': '误检',
    'wrong-class': '类别错误',
    'wrong-box': '框位置错误',
    'image-quality': '图像质量',
    recipe: '配方问题',
    uncertain: '无法判断'
  }
  const deviceStates = {
    downloaded: '已下载',
    validated: '本机试跑通过',
    active: '已启用',
    inactive: '未激活',
    failed: '失败'
  }
  const newDevice = reactive({ name: '', product: '', station: '' })
  const modelSourceOpen = ref(false)
  const modelSourceDevice = ref(null)
  const modelSources = ref([])
  const deliveryTasks = ref([])
  const modelSource = reactive({ model_path: '', name: '', img_size: 640 })
  const publication = reactive({
    export_task_id: '',
    name: '',
    version: '',
    product: '',
    station: '',
    evaluation_note: ''
  })
  const publicationError = ref('')
  const publicationFields = {
    export_task_id: '已完成的 ONNX 导出',
    name: '模型名称',
    version: '版本号',
    product: '产品型号',
    station: '工位编号',
    evaluation_note: '验证结论'
  }
  watch(publication, () => {
    publicationError.value = ''
  })
  const credentialOpen = ref(false),
    credential = ref({ id: '', token: '' })
  watch(credentialOpen, (open) => {
    if (!open) credential.value = { id: '', token: '' }
  })
  const assignmentOpen = ref(false),
    assignmentDevice = ref(null),
    assignedRelease = ref('')
  const selected = ref(null),
    reviewNote = ref('')
  const sameEditor = computed(
    () =>
      Boolean(selected.value?.editor) &&
      selected.value.editor.toLowerCase() === userStore.info.userName?.toLowerCase()
  )
  const showPredictions = ref(true)
  watch(selected, () => {
    reviewNote.value = ''
  })
  const compatibleReleases = computed(() =>
    releases.value.filter(
      (r) =>
        !r.withdrawn_at &&
        r.product === assignmentDevice.value?.product &&
        r.station === assignmentDevice.value?.station
    )
  )
  const imageUrl = (row) => resourceUrl(`/api/edge/samples/${encodeURIComponent(row.id)}/image`)
  const releaseName = (id) => {
    const release = releases.value.find((r) => r.id === id)
    return release ? `${release.name} / v${release.version}` : id || '未启用云端模型'
  }
  const date = (value) => (value ? new Date(value).toLocaleString() : '尚未通信')
  const reportText = (value) => {
    try {
      const report = JSON.parse(value)
      return `${deviceStates[report.state] || '等待同步'} ${report.message || ''}`
    } catch {
      return ''
    }
  }
  const deliveryText = (device) => {
    if (!device.delivery_request_id)
      return device.desired_release ? '已指定发布版本' : '尚未指定模型'
    let task = deliveryTasks.value.find((item) => item.task_id === device.delivery_request_id)
    if (!task) return '请在任务记录查看生成状态'
    if (task.kind === 'training') {
      if (task.results?.onnx_export_error) return `ONNX 入队失败：${task.results.onnx_export_error}`
      if (task.results?.onnx_export_task_id) {
        task = deliveryTasks.value.find((item) => item.task_id === task.results.onnx_export_task_id)
        if (!task) return '等待 ONNX 导出'
      } else
        return `训练${{ pending: '排队中', running: '进行中', completed: '已完成', failed: '失败', cancelled: '已取消', cancelling: '取消中' }[task.status] || task.status}`
    }
    return (
      {
        pending: 'ONNX 导出排队中',
        running: '正在生成 ONNX',
        completed: 'ONNX 已生成并处理下发',
        failed: `ONNX 失败：${task.message}`,
        cancelled: 'ONNX 导出已取消',
        cancelling: 'ONNX 导出取消中'
      }[task.status] || task.status
    )
  }
  const run = async (action) => {
    if (saving.value) return
    saving.value = true
    try {
      await action()
    } finally {
      saving.value = false
    }
  }
  const refresh = async () => {
    loading.value = true
    try {
      const result = await Promise.all([
        api.get('/edge/devices'),
        api.get('/edge/releases'),
        api.get('/edge/samples', { params: { status: statusFilter.value, limit: 500 } }),
        api.get('/tasks')
      ])
      devices.value = result[0]
      releases.value = result[1]
      samples.value = result[2]
      const tasks = Array.isArray(result[3]) ? result[3] : result[3].tasks || []
      deliveryTasks.value = tasks
      exports.value = tasks.filter(
        (t) =>
          t.kind === 'export' && t.status === 'completed' && t.config?.config?.format === 'onnx'
      )
    } finally {
      loading.value = false
    }
  }
  const createDevice = () =>
    run(async () => {
      const result = await api.post('/edge/devices', newDevice)
      credential.value = result
      credentialOpen.value = true
      await refresh()
    })
  const openModelSource = (row) =>
    run(async () => {
      const result = await api.get('/models')
      modelSources.value = (result.models || []).filter((model) =>
        ['trained', 'uploaded'].includes(model.type)
      )
      modelSourceDevice.value = row
      modelSource.model_path = ''
      modelSource.name = ''
      modelSourceOpen.value = true
    })
  const assignModelSource = () =>
    run(async () => {
      if (!modelSource.model_path || !modelSource.name) {
        ElMessage.warning('请选择训练权重并填写模型名称')
        return
      }
      const result = await api.post(
        `/edge/devices/${encodeURIComponent(modelSourceDevice.value.id)}/model-source`,
        modelSource
      )
      modelSourceOpen.value = false
      ElMessage.success(`ONNX 导出已排队，完成后自动下发。任务：${result.task_id}`)
      await refresh()
    })
  const rotate = (row) =>
    run(async () => {
      try {
        await ElMessageBox.confirm('轮换后旧凭证立即失效，请同步更新上位机。', '轮换设备凭证')
      } catch {
        return
      }
      credential.value = {
        id: row.id,
        connection_id: row.connection_id || row.id,
        ...(await api.post(`/edge/devices/${encodeURIComponent(row.id)}/credential`))
      }
      credentialOpen.value = true
    })
  const toggle = (row) =>
    run(async () => {
      await api.post(`/edge/devices/${encodeURIComponent(row.id)}/enabled`, {
        enabled: !row.enabled
      })
      await refresh()
    })
  const deleteDevice = (row) =>
    run(async () => {
      // 仅明确确认后提交请求；取消或关闭弹窗不修改工位。
      try {
        await ElMessageBox.confirm(
          `确定删除工位“${row.name}”（连接 ID：${row.connection_id || row.id}）吗？删除后设备凭证立即失效，并解除云端模型和方案分配。历史样本与下发记录保留，连接 ID 不可复用。此操作不会停止上位机本地检测。`,
          '确认删除工位',
          { type: 'warning', confirmButtonText: '删除工位', cancelButtonText: '取消' }
        )
      } catch {
        return
      }
      await api.delete(`/edge/devices/${encodeURIComponent(row.id)}`)
      if (assignmentDevice.value?.id === row.id) {
        assignmentOpen.value = false
        assignmentDevice.value = null
      }
      ElMessage.success('工位已删除，设备凭证已失效，历史记录已保留')
      await refresh()
    })
  const publish = () =>
    run(async () => {
      publicationError.value = ''
      const payload = Object.fromEntries(
        Object.entries(publication).map(([field, value]) => [field, value.trim()])
      )
      if (!payload.export_task_id) {
        publicationError.value = '请选择已完成的 ONNX 导出任务。'
        return
      }
      const emptyField = ['name', 'version', 'product', 'station'].find((field) => !payload[field])
      if (emptyField) {
        publicationError.value = `请填写${publicationFields[emptyField]}。`
        return
      }
      if ([...payload.evaluation_note].length < 10) {
        publicationError.value = '验证结论至少填写 10 个字，请记录样本、漏检或误检情况。'
        return
      }
      try {
        await api.post('/edge/releases', payload)
      } catch (error) {
        const detail = error.response?.data?.detail
        if (Array.isArray(detail)) {
          const fields = detail.map((issue) => publicationFields[issue.loc?.at(-1)]).filter(Boolean)
          publicationError.value = fields.length
            ? `请检查以下字段：${[...new Set(fields)].join('、')}。`
            : '发布参数校验失败，请检查表单。'
        } else {
          publicationError.value = typeof detail === 'string' ? detail : '发布失败，请重试。'
        }
        return
      }
      ElMessage.success('模型版本已固定发布，可分配给匹配工位')
      await refresh()
    })
  const openAssignment = (row) => {
    assignmentDevice.value = row
    assignedRelease.value = row.desired_release || ''
    assignmentOpen.value = true
  }
  const withdrawRelease = async (row) => {
    try {
      await ElMessageBox.confirm(
        `撤回「${row.name} / v${row.version}」后，将停止新分配和下发。历史版本和样本记录会保留。`,
        '确认撤回模型',
        { type: 'warning', confirmButtonText: '撤回', cancelButtonText: '取消' }
      )
    } catch {
      return
    }
    await run(async () => {
      try {
        await api.post(`/edge/releases/${encodeURIComponent(row.id)}/withdraw`)
      } catch {
        return
      }
      ElMessage.success('模型版本已撤回')
      await refresh()
    })
  }
  const deleteRelease = async (row) => {
    if (saving.value) return
    try {
      await ElMessageBox.confirm(
        `永久删除「${row.name} / v${row.version}」的发布记录和发布用 ONNX 副本？模型中心的训练权重和导出产物仍可使用。`,
        '确认删除已发布模型',
        { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
      )
    } catch {
      return
    }
    await run(async () => {
      try {
        await api.delete(`/edge/releases/${encodeURIComponent(row.id)}`)
      } catch {
        return
      }
      ElMessage.success('已发布模型已删除')
      await refresh()
    })
  }
  const assignRelease = () =>
    run(async () => {
      await api.post(`/edge/devices/${encodeURIComponent(assignmentDevice.value.id)}/assignment`, {
        release_id: assignedRelease.value || null
      })
      assignmentOpen.value = false
      await refresh()
    })
  const annotate = (row) => router.push({ path: '/vision/annotation', query: { sample: row.id } })
  const review = (approve) =>
    run(async () => {
      await api.post(`/edge/samples/${selected.value.id}/review`, {
        revision: selected.value.revision,
        approve,
        note: reviewNote.value
      })
      selected.value = null
      await refresh()
    })
  const freezeDataset = () =>
    run(async () => {
      if (selection.value.length < 2) {
        ElMessage.warning('至少选择两个已通过审核、来自独立分组的样本')
        return
      }
      const result = await api.post('/edge/datasets', {
        name: datasetName.value,
        sample_ids: selection.value.map((s) => s.id)
      })
      ElMessage.success(`数据集已生成：${result.dataset_id}，可在模型训练中选择`)
    })
  onMounted(refresh)
</script>

<style scoped>
  .workcells {
    max-width: 1500px;
    padding: 28px;
    margin: 0 auto;
    color: #1e293b;
  }
  .page-heading {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 20px;
  }
  h1 {
    margin: 0 0 8px;
    font-size: 26px;
  }
  h2 {
    margin: 0 0 16px;
    font-size: 18px;
  }
  p {
    color: #64748b;
    line-height: 1.7;
  }
  .panel {
    background: white;
    padding: 22px;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    margin-bottom: 20px;
  }
  .form-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 0 20px;
  }
  .form-grid .el-select {
    width: 100%;
  }
  .sample-actions {
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
  }
  .thumbnail {
    width: 100px;
    height: 70px;
    object-fit: contain;
    background: #f1f5f9;
    cursor: pointer;
  }
  .review-image {
    display: block;
    width: 100%;
    max-height: 38vh;
    background: #f8fafc;
  }
  @media (max-width: 900px) {
    .form-grid {
      grid-template-columns: 1fr;
    }
    .workcells {
      padding: 16px;
    }
  }
</style>
