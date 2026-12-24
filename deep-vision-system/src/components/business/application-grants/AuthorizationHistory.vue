<template>
  <el-button :disabled="!id || disabled" :loading="loading" @click="open">历史版本</el-button>
  <el-dialog v-model="visible" title="授权历史版本" width="640px" append-to-body>
    <p>载入后可核对修改，发布后才生效。</p>
    <el-table :data="rows.slice((page - 1) * 30, page * 30)">
      <el-table-column prop="version" label="版本" width="80" />
      <el-table-column label="记录时间">
        <template #default="{ row }">{{
          new Date(
            row.recordedAtUtc + (row.recordedAtUtc.endsWith('Z') ? '' : 'Z')
          ).toLocaleString()
        }}</template>
      </el-table-column>
      <el-table-column label="操作" width="120">
        <template #default="{ row }"
          ><el-button link @click="restore(row.version)">载入为草稿</el-button></template
        >
      </el-table-column>
    </el-table>
    <el-pagination
      v-model:current-page="page"
      :page-size="30"
      :total="rows.length"
      layout="total, prev, pager, next"
    />
  </el-dialog>
</template>
<script setup lang="ts">
  import { ref } from 'vue'
  import { ElMessage } from 'element-plus'
  import { applicationRequest, normalizeObject } from '@/utils/system-applications/client'
  const props = defineProps<{
    id: string
    kind: 'template' | 'resource-group'
    disabled?: boolean
  }>()
  const emit = defineEmits<{ restore: [definition: unknown] }>()
  interface Revision {
    version: number
    recordedAtUtc: string
    definitionJson: string
  }
  const rows = ref<Revision[]>([])
  const visible = ref(false)
  const loading = ref(false)
  const page = ref(1)
  async function open() {
    loading.value = true
    try {
      rows.value = await applicationRequest<Revision[]>(
        `/api/system-applications/authorization-revisions/${props.kind}/${encodeURIComponent(props.id)}`
      )
      page.value = 1
      visible.value = true
    } catch (e) {
      ElMessage.error((e as Error).message)
    } finally {
      loading.value = false
    }
  }
  function restore(version: number) {
    const revision = rows.value.find((x) => x.version === version)
    if (!revision) return
    emit('restore', normalizeObject(JSON.parse(revision.definitionJson)))
    visible.value = false
    ElMessage.success(`已载入版本 ${version}，请核对草稿后发布`)
  }
</script>
