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
            <el-form-item label="设备名称"><el-input v-model="newDevice.name" placeholder="一号线检测电脑" /></el-form-item>
            <el-form-item label="产品型号"><el-input v-model="newDevice.product" placeholder="与上位机配方一致" /></el-form-item>
            <el-form-item label="工位编号"><el-input v-model="newDevice.station" placeholder="与上位机配方一致" /></el-form-item>
            <el-button type="primary" native-type="submit" :loading="saving">创建工位</el-button>
          </el-form>
        </section>

        <section class="panel">
          <h2>工位运行状态</h2>
          <el-table :data="devices" empty-text="尚未绑定工位">
            <el-table-column prop="name" label="设备" min-width="130" />
            <el-table-column label="产品 / 工位" min-width="160"><template #default="{ row }">{{ row.product }} / {{ row.station }}</template></el-table-column>
            <el-table-column label="平台分配" min-width="150"><template #default="{ row }">{{ releaseName(row.desired_release) }}</template></el-table-column>
            <el-table-column label="实际启用" min-width="150"><template #default="{ row }">{{ releaseName(row.active_release) }}</template></el-table-column>
            <el-table-column label="最近通信" width="170"><template #default="{ row }">{{ date(row.last_seen) }}</template></el-table-column>
            <el-table-column label="同步报告" min-width="170"><template #default="{ row }">{{ reportText(row.report) }}</template></el-table-column>
            <el-table-column v-if="isAdmin" label="管理" width="290">
              <template #default="{ row }">
                <el-button size="small" @click="openAssignment(row)">分配 / 回滚</el-button>
                <el-button size="small" @click="rotate(row)">轮换凭证</el-button>
                <el-button size="small" @click="toggle(row)">{{ row.enabled ? '停用' : '启用' }}</el-button>
              </template>
            </el-table-column>
          </el-table>
        </section>

        <section v-if="isAdmin" class="panel">
          <h2>从 ONNX 导出任务发布版本</h2>
          <p>先在模型中心完成 ONNX 导出。发布清单锁定标签、文件哈希和适用产品；同名版本不能覆盖。</p>
          <el-form label-position="top" @submit.prevent="publish">
            <div class="form-grid">
              <el-form-item label="已完成的 ONNX 导出"><el-select v-model="publication.export_task_id" placeholder="请选择导出任务"><el-option v-for="task in exports" :key="task.task_id" :value="task.task_id" :label="`${task.task_id} · ${task.config.model_path || ''}`" /></el-select></el-form-item>
              <el-form-item label="模型名称"><el-input v-model="publication.name" /></el-form-item>
              <el-form-item label="版本号"><el-input v-model="publication.version" placeholder="例如 1.0.0" /></el-form-item>
              <el-form-item label="产品型号"><el-input v-model="publication.product" /></el-form-item>
              <el-form-item label="工位编号"><el-input v-model="publication.station" /></el-form-item>
              <el-form-item label="验证结论（至少 10 字）"><el-input v-model="publication.evaluation_note" type="textarea" placeholder="记录验证数据、漏检/误检和耗时；发布后还需现场试跑。" /></el-form-item>
            </div>
            <el-button type="primary" native-type="submit" :loading="saving">发布固定版本</el-button>
          </el-form>
        </section>

        <section class="panel">
          <h2>已发布模型</h2>
          <el-table :data="releases">
            <el-table-column prop="name" label="模型" />
            <el-table-column prop="version" label="版本" width="100" />
            <el-table-column prop="product" label="产品" />
            <el-table-column prop="station" label="工位" />
            <el-table-column label="类别"><template #default="{ row }">{{ row.labels.join(', ') }}</template></el-table-column>
            <el-table-column prop="evaluation_note" label="验证结论" min-width="220" />
          </el-table>
        </section>
      </el-tab-pane>

      <el-tab-pane label="现场样本与复核" name="samples">
        <section class="panel">
          <div class="sample-actions">
            <el-select v-model="statusFilter" style="width: 160px" @change="refresh">
              <el-option value="" label="全部状态" />
              <el-option v-for="(label, value) in statuses" :key="value" :value="value" :label="label" />
            </el-select>
            <el-input v-model="datasetName" placeholder="新数据集名称" style="width: 240px" />
            <el-button v-if="isAdmin" :loading="saving" @click="freezeDataset">用所选已通过样本生成数据集</el-button>
          </div>
          <p>仅审核通过的样本进入训练。请同时选择历史有效样本和新错例；同一产品或相同图片不会跨训练/验证集。列表最多显示最近 500 条。</p>
          <el-table :data="samples" @selection-change="selection = $event" row-key="id">
            <el-table-column type="selection" width="45" :selectable="row => row.status === 'approved'" />
            <el-table-column label="现场图片" width="120"><template #default="{ row }"><img class="thumbnail" :src="imageUrl(row)" loading="lazy" @click="selected = row" /></template></el-table-column>
            <el-table-column label="来源" min-width="180"><template #default="{ row }">{{ row.metadata.product }} / {{ row.metadata.station }}<br />{{ row.metadata.product_code || '未录入条码' }}</template></el-table-column>
            <el-table-column label="原判定" width="90"><template #default="{ row }">{{ row.metadata.verdict }}</template></el-table-column>
            <el-table-column label="原因" width="100"><template #default="{ row }">{{ reasons[row.reason] || row.metadata.reason }}</template></el-table-column>
            <el-table-column label="复核状态" width="120"><template #default="{ row }">{{ statuses[row.status] }} · v{{ row.revision }}</template></el-table-column>
            <el-table-column prop="editor" label="标注人" width="100" />
            <el-table-column prop="reviewer" label="审核人" width="100" />
            <el-table-column label="操作" width="170"><template #default="{ row }"><el-button size="small" @click="selected = row">查看</el-button><el-button v-if="canEdit" size="small" @click="annotate(row)">标注 / 修正</el-button></template></el-table-column>
          </el-table>
        </section>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="credentialOpen" title="保存工位凭证" width="min(700px, 95vw)" :close-on-click-modal="false">
      <p>凭证仅显示本次，请填入对应上位机的“平台联动与模型同步”。关闭窗口后无法再次查看，可轮换生成新凭证。</p>
      <el-form label-position="top"><el-form-item label="工位编号"><el-input :model-value="credential.id" readonly /></el-form-item><el-form-item label="设备凭证"><el-input :model-value="credential.token" readonly type="password" show-password /></el-form-item></el-form>
    </el-dialog>

    <el-dialog v-model="assignmentOpen" title="分配模型 / 回滚版本" width="min(600px, 95vw)">
      <p>{{ assignmentDevice?.name }} · {{ assignmentDevice?.product }} / {{ assignmentDevice?.station }}</p>
      <el-select v-model="assignedRelease" clearable placeholder="选择匹配的已发布版本" style="width: 100%"><el-option v-for="release in compatibleReleases" :key="release.id" :value="release.id" :label="`${release.name} / v${release.version}`" /></el-select>
      <p>分配后上位机后台接收；实际启用需现场验证并激活。清空分配不会停止当前本地检测。</p>
      <template #footer><el-button type="primary" :loading="saving" @click="assignRelease">保存分配</el-button></template>
    </el-dialog>

    <el-dialog :model-value="!!selected" @close="selected = null" title="现场样本复核" width="min(1100px, 95vw)" top="4vh">
      <template v-if="selected">
        <p>{{ selected.metadata.product }} / {{ selected.metadata.station }} · 原判定 {{ selected.metadata.verdict }} · {{ selected.metadata.message }}</p>
        <el-checkbox v-model="showPredictions">叠加现场预测（橙色虚线）</el-checkbox>
        <svg class="review-image" :viewBox="`0 0 ${selected.metadata.width} ${selected.metadata.height}`">
          <image :href="imageUrl(selected)" :width="selected.metadata.width" :height="selected.metadata.height" />
          <g v-if="showPredictions" fill="none" stroke="#f59e0b" :stroke-width="Math.max(2, selected.metadata.width / 500)" stroke-dasharray="8 5">
            <rect v-for="(box, index) in selected.metadata.predictions" :key="index" :x="box.x" :y="box.y" :width="box.width" :height="box.height" />
          </g>
          <g v-for="(box, index) in selected.labels" :key="index" fill="none" stroke="#16a34a" :stroke-width="Math.max(2, selected.metadata.width / 500)"><rect :x="box.x" :y="box.y" :width="box.width" :height="box.height" /></g>
        </svg>
        <p>绿色框为人工标签；原现场预测保存在记录中。类别：{{ selected.classes.join(', ') || '尚未标注' }}；无框样本需要人工确认。</p>
        <p>模型版本：{{ releaseName(selected.metadata.release_id) }} · 原配方 v{{ selected.metadata.recipe_version }} · {{ selected.metadata.captured_at }}</p>
        <el-table :data="selected.metadata.predictions" max-height="180"><el-table-column prop="label" label="现场预测类别" /><el-table-column prop="confidence" label="置信度" /><el-table-column prop="x" label="原图 X" /><el-table-column prop="y" label="原图 Y" /></el-table>
        <el-input v-model="reviewNote" type="textarea" placeholder="审核意见" />
        <p v-if="selected.review_note">上次审核意见：{{ selected.review_note }}</p>
        <template v-if="isAdmin && selected.status === 'submitted'">
          <el-button type="success" :disabled="selected.editor === user?.username" :loading="saving" @click="review(true)">审核通过</el-button>
          <el-button type="warning" :disabled="selected.editor === user?.username" :loading="saving" @click="review(false)">退回修改</el-button>
          <span v-if="selected.editor === user?.username">请由另一位管理员审核自己的标注。</span>
        </template>
        <el-button v-if="canEdit" @click="annotate(selected)">进入标注编辑器</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, inject, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../utils/api'

const router = useRouter(), route = useRoute(), user = inject('currentUser')
const isAdmin = computed(() => user?.value?.role === 'admin')
const canEdit = computed(() => ['admin', 'operator'].includes(user?.value?.role))
const tab = ref(route.query.tab === 'samples' ? 'samples' : 'devices')
const loading = ref(false), saving = ref(false)
const devices = ref([]), releases = ref([]), samples = ref([]), exports = ref([]), selection = ref([])
const statusFilter = ref(''), datasetName = ref('现场复核数据集')
const statuses = { pending: '待复核', draft: '标注中', submitted: '待审核', approved: '审核通过', rejected: '退回修改' }
const reasons = { correct: '识别正确', missed: '漏检', 'false-positive': '误检', 'wrong-class': '类别错误', 'wrong-box': '框位置错误', 'image-quality': '图像质量', recipe: '配方问题', uncertain: '无法判断' }
const deviceStates = { downloaded: '已下载', validated: '本机试跑通过', active: '已启用', inactive: '未激活', failed: '失败' }
const newDevice = reactive({ name: '', product: '', station: '' })
const publication = reactive({ export_task_id: '', name: '', version: '', product: '', station: '', evaluation_note: '' })
const credentialOpen = ref(false), credential = ref({ id: '', token: '' })
watch(credentialOpen, open => { if (!open) credential.value = { id: '', token: '' } })
const assignmentOpen = ref(false), assignmentDevice = ref(null), assignedRelease = ref('')
const selected = ref(null), reviewNote = ref('')
const showPredictions = ref(true)
watch(selected, () => { reviewNote.value = '' })
const compatibleReleases = computed(() => releases.value.filter(r => r.product === assignmentDevice.value?.product && r.station === assignmentDevice.value?.station))
const imageUrl = row => `/api/edge/samples/${row.id}/image`
const releaseName = id => { const release = releases.value.find(r => r.id === id); return release ? `${release.name} / v${release.version}` : id || '未启用云端模型' }
const date = value => value ? new Date(value).toLocaleString() : '尚未通信'
const reportText = value => { try { const report = JSON.parse(value); return `${deviceStates[report.state] || '等待同步'} ${report.message || ''}` } catch { return '' } }
const run = async action => { if (saving.value) return; saving.value = true; try { await action() } finally { saving.value = false } }
const refresh = async () => {
  loading.value = true
  try {
    const result = await Promise.all([api.get('/edge/devices'), api.get('/edge/releases'), api.get('/edge/samples', { params: { status: statusFilter.value, limit: 500 } }), api.get('/tasks')])
    devices.value = result[0]; releases.value = result[1]; samples.value = result[2]
    const tasks = Array.isArray(result[3]) ? result[3] : result[3].tasks || []
    exports.value = tasks.filter(t => t.kind === 'export' && t.status === 'completed' && t.config?.config?.format === 'onnx')
  } finally { loading.value = false }
}
const createDevice = () => run(async () => {
  const result = await api.post('/edge/devices', newDevice)
  credential.value = result; credentialOpen.value = true; await refresh()
})
const rotate = row => run(async () => {
  try { await ElMessageBox.confirm('轮换后旧凭证立即失效，请同步更新上位机。', '轮换设备凭证') } catch { return }
  credential.value = { id: row.id, ...await api.post(`/edge/devices/${row.id}/credential`) }; credentialOpen.value = true
})
const toggle = row => run(async () => {
  await api.post(`/edge/devices/${row.id}/enabled`, { enabled: !row.enabled }); await refresh()
})
const publish = () => run(async () => {
  await api.post('/edge/releases', publication); ElMessage.success('模型版本已固定发布，可分配给匹配工位'); await refresh()
})
const openAssignment = row => { assignmentDevice.value = row; assignedRelease.value = row.desired_release || ''; assignmentOpen.value = true }
const assignRelease = () => run(async () => {
  await api.post(`/edge/devices/${assignmentDevice.value.id}/assignment`, { release_id: assignedRelease.value || null }); assignmentOpen.value = false; await refresh()
})
const annotate = row => router.push({ path: '/annotation', query: { sample: row.id } })
const review = approve => run(async () => {
  await api.post(`/edge/samples/${selected.value.id}/review`, { revision: selected.value.revision, approve, note: reviewNote.value }); selected.value = null; await refresh()
})
const freezeDataset = () => run(async () => {
  if (selection.value.length < 2) { ElMessage.warning('至少选择两个已通过审核、来自独立分组的样本'); return }
  const result = await api.post('/edge/datasets', { name: datasetName.value, sample_ids: selection.value.map(s => s.id) })
  ElMessage.success(`数据集已生成：${result.dataset_id}，可在模型训练中选择`)
})
onMounted(refresh)
</script>

<style scoped>
.workcells { max-width: 1500px; padding: 28px; margin: 0 auto; color: #1e293b; }
.page-heading { display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; }
h1 { margin: 0 0 8px; font-size: 26px; } h2 { margin: 0 0 16px; font-size: 18px; }
p { color: #64748b; line-height: 1.7; }
.panel { background: white; padding: 22px; border: 1px solid #e2e8f0; border-radius: 10px; margin-bottom: 20px; }
.form-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0 20px; }
.form-grid .el-select { width: 100%; }
.sample-actions { display: flex; gap: 12px; flex-wrap: wrap; }
.thumbnail { width: 100px; height: 70px; object-fit: contain; background: #f1f5f9; cursor: pointer; }
.review-image { display: block; width: 100%; max-height: 38vh; background: #f8fafc; }
@media (max-width: 900px) { .form-grid { grid-template-columns: 1fr; } .workcells { padding: 16px; } }
</style>
