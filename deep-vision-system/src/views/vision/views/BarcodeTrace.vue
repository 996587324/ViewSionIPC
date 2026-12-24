<template>
  <div class="trace-page">
    <h2>条码追溯查询</h2>
    <p>按上传时间倒序显示，每次发送及重试分别记录。</p>
    <div class="filters">
      <ElInput v-model="filters.barcode" placeholder="条码（支持部分输入）" clearable @keydown.enter.prevent="search" />
      <ElInput v-model="filters.station" placeholder="工位标识（精确匹配）" clearable @keydown.enter.prevent="search" />
      <ElDatePicker v-model="filters.time" type="datetimerange" range-separator="至" start-placeholder="开始时间" end-placeholder="结束时间" />
      <ElButton type="primary" :loading="loading" @click="search">查询</ElButton>
      <ElButton @click="reset">重置</ElButton>
    </div>
    <ElTable :data="rows" v-loading="loading" row-key="id" empty-text="暂无上传记录">
      <ElTableColumn type="expand"><template #default="{ row }">
        <div class="details"><p><strong>上传地址：</strong>{{ row.address }}</p><p><strong>HTTP 状态：</strong>{{ row.status_code ?? '无' }}</p>
          <p><strong>上传报文</strong></p><pre>{{ format(row.request) }}</pre>
          <p><strong>返回报文</strong></p><pre>{{ row.response == null ? '无返回报文' : format(row.response) }}</pre>
        </div>
      </template></ElTableColumn>
      <ElTableColumn label="上传时间" min-width="180"><template #default="{ row }">{{ new Date(row.attempted_at).toLocaleString() }}</template></ElTableColumn>
      <ElTableColumn prop="barcode" label="条码" min-width="180" show-overflow-tooltip />
      <ElTableColumn prop="station" label="工位" min-width="130" />
      <ElTableColumn label="上传结果" min-width="200"><template #default="{ row }"><ElTag :type="row.error ? 'danger' : 'success'">{{ row.error || '发送成功' }}</ElTag></template></ElTableColumn>
    </ElTable>
    <ElPagination class="pagination" v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[10, 20, 30]" :total="total" layout="total, sizes, prev, pager, next" @current-change="load" @size-change="sizeChanged" />
  </div>
</template>
<script setup>
import { ref, reactive, onMounted } from 'vue'
import api from '../utils/api'
const filters = reactive({ barcode: '', station: '', time: null })
const rows = ref([]), loading = ref(false), page = ref(1), pageSize = ref(10), total = ref(0)
let activeFilters = {}, requestId = 0
async function load() {
  const id = ++requestId
  loading.value = true
  try {
    const result = await api.get('/visual-debug/iot/trace', { params: { ...activeFilters, page: page.value, page_size: pageSize.value } })
    if (id !== requestId) return
    rows.value = result.items
    total.value = result.total
  } finally { if (id === requestId) loading.value = false }
}
function search() {
  activeFilters = { barcode: filters.barcode.trim(), station: filters.station.trim(), start: filters.time?.[0]?.toISOString(), end: filters.time?.[1]?.toISOString() }
  page.value = 1
  return load()
}
function reset() { filters.barcode = ''; filters.station = ''; filters.time = null; return search() }
function sizeChanged() { page.value = 1; return load() }
function format(value) { try { return JSON.stringify(JSON.parse(value), null, 2) } catch { return value || '（空）' } }
onMounted(load)
</script>
<style scoped>
.trace-page { padding: 24px; background: var(--el-bg-color); border-radius: 8px; }
.filters { display: flex; flex-wrap: wrap; gap: 10px; margin: 20px 0; }
.filters > .el-input { width: 210px; }
.details { padding: 12px 30px; overflow-wrap: anywhere; }
.pagination { margin-top: 20px; justify-content: flex-end; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; max-height: 260px; overflow: auto; background: #f4f5f7; padding: 12px; }
</style>
