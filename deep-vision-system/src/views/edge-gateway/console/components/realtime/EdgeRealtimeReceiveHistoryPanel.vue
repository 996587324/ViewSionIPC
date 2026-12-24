<template>
  <div>
    <el-alert
      title="按服务器接收时间、北京时间自然日统计，每份有效报文计一条，重复上报也累计。只保留今天和昨天，过期硬删除。"
      type="info"
      :closable="false"
    />
    <div class="history-filters"
      ><el-radio-group v-model="offset" @change="search"
        ><el-radio-button :value="0">今天</el-radio-button
        ><el-radio-button :value="-1">昨天</el-radio-button></el-radio-group
      ><span>{{ date }}</span
      ><el-input v-model.trim="tenant" placeholder="租户标识" clearable /><el-input
        v-model.trim="model"
        placeholder="模型标识"
        clearable /><el-input v-model.trim="device" placeholder="设备标识" clearable /><el-button
        @click="search"
        >查询</el-button
      ><el-switch v-model="auto" active-text="今天每15秒刷新"
    /></div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-table :data="rows" v-loading="loading" empty-text="当天暂无接收记录"
      ><el-table-column prop="tenantMark" label="租户" /><el-table-column
        prop="modelMark"
        label="模型"
        ><template #default="{ row }">{{
          row.modelMark || '未识别模型'
        }}</template></el-table-column
      ><el-table-column prop="deviceMark" label="设备" /><el-table-column label="接收条数"
        ><template #default="{ row }"
          ><el-button link type="primary" @click="open(row as Summary)">{{
            row.receiveCount
          }}</el-button></template
        ></el-table-column
      ><el-table-column label="首次接收"
        ><template #default="{ row }">{{ time(row.firstReceivedAtUtc) }}</template></el-table-column
      ><el-table-column label="最后接收"
        ><template #default="{ row }">{{ time(row.lastReceivedAtUtc) }}</template></el-table-column
      ></el-table
    >
    <el-pagination
      v-model:current-page="page"
      :page-size="30"
      :total="total"
      layout="total,prev,pager,next"
      @current-change="load"
    />
    <el-dialog
      v-model="visible"
      :title="`每日接收明细 · ${selected?.deviceMark || ''} · ${selectedDate}`"
      width="90%"
      ><el-alert v-if="detailError" :title="detailError" type="error" :closable="false" /><el-table
        :data="messages"
        v-loading="detailsLoading"
        ><el-table-column label="接收时间"
          ><template #default="{ row }">{{ time(row.receivedAtUtc) }}</template></el-table-column
        ><el-table-column prop="messageId" label="消息编号" /><el-table-column label="设备数据时间"
          ><template #default="{ row }">{{
            row.sourceTimestamp ? new Date(row.sourceTimestamp).toLocaleString() : '未提供'
          }}</template></el-table-column
        ><el-table-column label="处理结果"
          ><template #default="{ row }">{{
            status[row.processingStatus] || row.processingStatus
          }}</template></el-table-column
        ><el-table-column label="内容"
          ><template #default="{ row }"
            ><el-button @click="json(row.id)">查看 JSON</el-button></template
          ></el-table-column
        ></el-table
      ><el-pagination
        v-model:current-page="detailPage"
        :page-size="30"
        :total="detailTotal"
        layout="total,prev,pager,next"
        @current-change="details"
    /></el-dialog>
    <el-dialog v-model="jsonVisible" title="本次上报内容" width="80%">
      <pre class="history-json">{{ payload }}</pre>
    </el-dialog>
  </div>
</template>
<script setup lang="ts">
  import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
  import { applicationRequest } from '@/utils/system-applications/client'
  const props = defineProps<{ active: boolean }>()
  interface Summary {
    tenantMark: string
    deviceMark: string
    modelMark: string
    receiveCount: number
    firstReceivedAtUtc: string
    lastReceivedAtUtc: string
  }
  interface Message {
    id: string
    receivedAtUtc: string
    messageId?: string
    sourceTimestamp?: number
    processingStatus: string
  }
  const rows = ref<Summary[]>([]),
    messages = ref<Message[]>([]),
    selected = ref<Summary>(),
    page = ref(1),
    total = ref(0),
    offset = ref(0),
    tenant = ref(''),
    model = ref(''),
    device = ref(''),
    auto = ref(true),
    loading = ref(false),
    error = ref(''),
    visible = ref(false),
    selectedDate = ref(''),
    detailPage = ref(1),
    detailTotal = ref(0),
    detailsLoading = ref(false),
    detailError = ref(''),
    jsonVisible = ref(false),
    payload = ref('')
  const today = () =>
    new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' }).format(new Date())
  const currentDay = ref(today())
  const date = computed(() => {
    const d = new Date(currentDay.value + 'T00:00:00+08:00')
    d.setUTCDate(d.getUTCDate() + offset.value)
    return new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' }).format(d)
  })
  const time = (s: string) =>
    new Date(s.endsWith('Z') ? s : s + 'Z').toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })
  const status: Record<string, string> = {
    Received: '已接收，处理结果待确认',
    OlderIgnored: '旧时间报文，未更新快照',
    SnapshotApplied: '已更新快照',
    Failed: '后续处理失败'
  }
  let revision = 0,
    detailRevision = 0,
    timer: ReturnType<typeof setInterval> | undefined
  async function load() {
    const request = ++revision
    loading.value = true
    try {
      const query = new URLSearchParams({
        date: date.value,
        page: String(page.value),
        tenantMark: tenant.value,
        modelMark: model.value,
        deviceMark: device.value
      })
      const result = await applicationRequest<{ records: Summary[]; total: number }>(
        '/api/EdgeGateway/realtime-history?' + query
      )
      if (request === revision) {
        rows.value = result.records
        total.value = result.total
        error.value = ''
      }
    } catch (e) {
      if (request === revision) error.value = (e as Error).message
    } finally {
      if (request === revision) loading.value = false
    }
  }
  function search() {
    currentDay.value = today()
    page.value = 1
    void load()
  }
  function open(row: Summary) {
    selected.value = row
    selectedDate.value = date.value
    detailPage.value = 1
    messages.value = []
    visible.value = true
    void details()
  }
  function messageQuery(id?: string) {
    return new URLSearchParams({
      date: selectedDate.value,
      tenantMark: selected.value!.tenantMark,
      deviceMark: selected.value!.deviceMark,
      modelMark: selected.value!.modelMark,
      page: String(detailPage.value),
      ...(id ? { id } : {})
    })
  }
  async function details() {
    if (!selected.value) return
    const request = ++detailRevision
    detailsLoading.value = true
    try {
      const result = await applicationRequest<{ records: Message[]; total: number }>(
        '/api/EdgeGateway/realtime-history/messages?' + messageQuery()
      )
      if (request === detailRevision) {
        messages.value = result.records
        detailTotal.value = result.total
        detailError.value = ''
      }
    } catch (e) {
      if (request === detailRevision) detailError.value = (e as Error).message
    } finally {
      if (request === detailRevision) detailsLoading.value = false
    }
  }
  async function json(id: string) {
    try {
      const result = await applicationRequest<{ payloadJson: string }>(
        '/api/EdgeGateway/realtime-history/messages?' + messageQuery(id)
      )
      payload.value = JSON.stringify(JSON.parse(result.payloadJson), null, 2)
      jsonVisible.value = true
    } catch (e) {
      detailError.value = (e as Error).message
    }
  }
  onMounted(() => {
    void load()
    timer = setInterval(() => {
      if (
        props.active &&
        !document.hidden &&
        auto.value &&
        offset.value === 0 &&
        !visible.value &&
        !loading.value
      ) {
        currentDay.value = today()
        void load()
      }
    }, 15000)
  })
  onBeforeUnmount(() => {
    revision++
    detailRevision++
    if (timer) clearInterval(timer)
  })
</script>
<style scoped>
  .history-filters {
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
    margin: 16px 0;
  }
  .history-filters .el-input {
    width: 170px;
  }
  .history-json {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    max-height: 60vh;
    overflow: auto;
  }
</style>
