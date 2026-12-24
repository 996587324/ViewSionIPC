<template>
  <div v-loading="loading" class="plan-page">
    <header class="page-title">
      <div>
        <h1>配方与视觉方案</h1>
        <p>管理网页检测配方，以及上位机上传的工位方案。</p>
      </div>
      <ElButton :loading="loading" @click="refresh">刷新</ElButton>
    </header>

    <RecipeManager />
    <ElCard shadow="never">
      <ElTabs v-model="tab">
        <ElTabPane label="方案版本" name="plans">
          <ElTable :data="plans" row-key="id" empty-text="请在上位机上传螺丝配方草稿">
            <ElTableColumn prop="name" label="方案" min-width="170" />
            <ElTableColumn prop="product" label="产品" min-width="130" />
            <ElTableColumn prop="station" label="工位" min-width="110" />
            <ElTableColumn prop="version" label="版本" width="110" />
            <ElTableColumn label="状态" width="100">
              <template #default="{ row }">
                <ElTag :type="row.state === 'published' ? 'success' : 'info'">
                  {{ row.state === 'published' ? '已发布' : '草稿' }}
                </ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn label="操作" width="195">
              <template #default="{ row }">
                <ElButton link @click="inspect(row)">查看方案</ElButton>
                <ElButton
                  v-if="canPublish && row.state === 'published' && !withdrawnModel(row.release_id)"
                  link
                  type="primary"
                  @click="startAssignment(row)"
                >
                  下发工位
                </ElButton>
              </template>
            </ElTableColumn>
          </ElTable>
        </ElTabPane>

        <ElTabPane label="下发记录" name="deployments">
          <ElTable :data="deployments" row-key="id" empty-text="暂无下发记录">
            <ElTableColumn label="设备" min-width="160">
              <template #default="{ row }">
                {{ row.device_name }}
                <ElTag v-if="row.device_deleted" type="info" class="ml-1">工位已删除</ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn label="方案" min-width="160">
              <template #default="{ row }">{{ row.name }} · v{{ row.version }}</template>
            </ElTableColumn>
            <ElTableColumn label="工位状态" min-width="170">
              <template #default="{ row }">
                <ElTag v-if="row.is_active" type="success">实际启用</ElTag>
                <ElTag v-if="row.is_desired" class="ml-1" type="primary">当前分配</ElTag>
                <div>{{ stateText(row) }}</div>
              </template>
            </ElTableColumn>
            <ElTableColumn prop="message" label="最近反馈" min-width="180" show-overflow-tooltip />
            <ElTableColumn label="更新时间" width="175">
              <template #default="{ row }">{{
                new Date(row.updated_at).toLocaleString()
              }}</template>
            </ElTableColumn>
            <ElTableColumn label="操作" width="185">
              <template #default="{ row }">
                <ElButton link @click="openHistory(row)">状态历史</ElButton>
                <ElButton
                  v-if="
                    canPublish &&
                    !row.device_deleted &&
                    row.state === 'active' &&
                    !row.is_desired &&
                    !withdrawnModel(row.release_id)
                  "
                  link
                  type="warning"
                  @click="rollback(row)"
                >
                  回滚到此版
                </ElButton>
              </template>
            </ElTableColumn>
          </ElTable>
        </ElTabPane>
      </ElTabs>
    </ElCard>

    <ElDialog v-model="detailOpen" title="方案检查" width="min(880px, 95vw)">
      <template v-if="detail">
        <p>{{ detail.name }} · {{ detail.product }} / {{ detail.station }}</p>
        <p>
          图像 {{ detail.spec.image_width }} × {{ detail.spec.image_height }} · 置信度
          {{ detail.spec.confidence }} · IoU {{ detail.spec.iou_threshold }}
        </p>
        <p v-if="detail.spec.use_location">
          定位基准 ({{ detail.spec.reference_x }}, {{ detail.spec.reference_y }}) · 匹配阈值
          {{ detail.spec.match_threshold }} · 角度范围 ±{{ detail.spec.angle_range }}°
        </p>
        <p v-if="detail.spec.defect_labels?.length">
          禁止出现的缺陷类别：{{ detail.spec.defect_labels.join('、') }}
        </p>
        <img
          v-if="detail.has_template"
          class="template-preview"
          :src="resourceUrl('/api/edge/plans/' + detail.id + '/template')"
          alt="工位上传的定位模板"
        />
        <ElTable :data="detail.spec.regions" max-height="280">
          <ElTableColumn prop="name" label="安装位" />
          <ElTableColumn prop="label" label="类别" />
          <ElTableColumn label="区域 (X, Y, 宽, 高)" min-width="165">
            <template #default="{ row }">
              {{ [row.x, row.y, row.width, row.height].join(', ') }}
            </template>
          </ElTableColumn>
          <ElTableColumn prop="expected_count" label="预期数量" width="100" />
        </ElTable>
        <template v-if="detail.state === 'published'">
          <p>审核备注：{{ detail.note }}</p>
          <ElAlert
            v-if="withdrawnModel(detail.release_id)"
            title="关联模型已撤回，此方案版本已停止下发。"
            type="warning"
            :closable="false"
          />
        </template>
        <ElForm
          v-if="canPublish && detail.state === 'draft'"
          class="mt-4"
          label-position="top"
          @submit.prevent="publish"
        >
          <ElFormItem label="匹配的已发布模型">
            <ElSelect v-model="publication.release_id" placeholder="请选择模型版本">
              <ElOption
                v-for="model in matchingModels"
                :key="model.id"
                :value="model.id"
                :label="model.name + ' / v' + model.version"
              />
            </ElSelect>
          </ElFormItem>
          <ElFormItem label="方案版本号">
            <ElInput v-model.trim="publication.version" placeholder="例如 1.0.0" maxlength="50" />
          </ElFormItem>
          <ElFormItem label="审核备注">
            <ElInput v-model.trim="publication.note" type="textarea" maxlength="1000" />
          </ElFormItem>
          <ElButton
            native-type="submit"
            type="primary"
            :loading="saving"
            :disabled="!publication.release_id || !publication.version || !publication.note"
          >
            发布方案
          </ElButton>
        </ElForm>
      </template>
    </ElDialog>

    <ElDialog v-model="assignmentOpen" title="下发方案" width="min(500px, 95vw)">
      <p>{{ assignmentPlan?.name }} · v{{ assignmentPlan?.version }}</p>
      <ElSelect v-model="targetDevice" placeholder="请选择匹配设备">
        <ElOption
          v-for="device in matchingDevices"
          :key="device.id"
          :value="device.id"
          :label="device.name"
        />
      </ElSelect>
      <p>工位收到方案后，需要用回放图片试跑并由现场工程师启用。</p>
      <template #footer>
        <ElButton type="primary" :loading="saving" :disabled="!targetDevice" @click="assign">
          确认下发
        </ElButton>
      </template>
    </ElDialog>

    <ElDialog v-model="historyOpen" title="下发状态历史" width="min(650px, 95vw)">
      <ElTimeline>
        <ElTimelineItem
          v-for="(event, index) in events"
          :key="index"
          :timestamp="new Date(event.created_at).toLocaleString()"
        >
          {{ labels[event.state] }} · {{ event.message }}
        </ElTimelineItem>
      </ElTimeline>
    </ElDialog>
  </div>
</template>

<script setup>
  import { computed, onMounted, reactive, ref } from 'vue'
  import { ElMessage, ElMessageBox } from 'element-plus'
  import api, { resourceUrl } from '../utils/api'
  import { useAccess } from '../composables/useAccess'
  import RecipeManager from '../components/RecipeManager.vue'

  const { canPublish } = useAccess()
  const tab = ref('plans')
  const loading = ref(false)
  const saving = ref(false)
  const plans = ref([])
  const devices = ref([])
  const models = ref([])
  const deployments = ref([])
  const detail = ref(null)
  const detailOpen = ref(false)
  const assignmentOpen = ref(false)
  const assignmentPlan = ref(null)
  const targetDevice = ref('')
  const historyOpen = ref(false)
  const events = ref([])
  const publication = reactive({ release_id: '', version: '', note: '' })
  const labels = {
    pending: '待下载',
    downloaded: '已校验',
    validated: '试跑通过，待启用',
    active: '曾启用',
    failed: '失败'
  }

  const matches = (item, plan) =>
    plan && item.product === plan.product && item.station === plan.station
  const withdrawnModel = (id) => models.value.some((item) => item.id === id && item.withdrawn_at)
  const matchingModels = computed(() =>
    models.value.filter((item) => !item.withdrawn_at && matches(item, detail.value))
  )
  const matchingDevices = computed(() =>
    devices.value.filter((item) => item.enabled && matches(item, assignmentPlan.value))
  )
  const stateText = (row) => (row.is_active ? '工位正在运行此方案' : labels[row.state] || row.state)

  async function refresh() {
    if (loading.value) return
    loading.value = true
    try {
      const [planRows, deviceRows, modelRows, tasks] = await Promise.all([
        api.get('/edge/plans'),
        api.get('/edge/devices'),
        api.get('/edge/releases'),
        api.get('/edge/plan-deployments')
      ])
      plans.value = planRows
      devices.value = deviceRows
      models.value = modelRows
      deployments.value = tasks
    } catch {
      // The vision HTTP client displays the request error.
    } finally {
      loading.value = false
    }
  }

  async function inspect(row) {
    try {
      detail.value = await api.get('/edge/plans/' + row.id)
      Object.assign(publication, { release_id: '', version: '', note: '' })
      detailOpen.value = true
    } catch {
      /* The HTTP client displays the error. */
    }
  }

  async function run(action) {
    if (saving.value) return
    saving.value = true
    try {
      await action()
      await refresh()
    } catch {
      // The vision HTTP client displays the request error.
    } finally {
      saving.value = false
    }
  }

  function publish() {
    return run(async () => {
      await api.post('/edge/plans/' + detail.value.id + '/publish', { ...publication })
      detailOpen.value = false
      ElMessage.success('方案版本已发布')
    })
  }

  function startAssignment(plan) {
    assignmentPlan.value = plan
    targetDevice.value = ''
    assignmentOpen.value = true
  }

  async function submitAssignment(deviceId, planId) {
    // 自定义工位 ID 可含中文、空格，作为路径段时统一编码。
    await api.post('/edge/devices/' + encodeURIComponent(deviceId) + '/plan-assignment', {
      plan_id: planId
    })
    tab.value = 'deployments'
    ElMessage.success('已下发，等待工位下载并试跑')
  }

  function assign() {
    return run(async () => {
      await submitAssignment(targetDevice.value, assignmentPlan.value.id)
      assignmentOpen.value = false
    })
  }

  async function rollback(row) {
    try {
      await ElMessageBox.confirm(
        '会重新下发该历史版本。现场通过试跑并确认启用后，才会切换实际运行方案。',
        '确认下发历史版本',
        { type: 'warning' }
      )
    } catch {
      return
    }
    return run(() => submitAssignment(row.device_id, row.plan_id))
  }

  async function openHistory(row) {
    try {
      events.value = await api.get('/edge/plan-deployments/' + row.id + '/events')
      historyOpen.value = true
    } catch {
      /* The HTTP client displays the error. */
    }
  }

  onMounted(refresh)
</script>

<style scoped>
  .plan-page {
    padding: 16px;
  }
  .page-title {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    margin-bottom: 16px;
  }
  .page-title h1 {
    font-size: 24px;
    margin-bottom: 6px;
  }
  .page-title p {
    color: var(--el-text-color-secondary);
  }
  .template-preview {
    display: block;
    max-width: 250px;
    max-height: 180px;
    margin: 12px 0;
    object-fit: contain;
  }
</style>
