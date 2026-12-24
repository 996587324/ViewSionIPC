<template>
  <el-form-item label="全部业务资源"><el-switch v-model="value.allResources" /></el-form-item>
  <template v-if="!value.allResources">
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-form-item v-for="field in fields" :key="field.key" :label="field.label">
      <WorkChoicePicker
        v-model="value[field.key]"
        :title="field.label"
        :options="options(field.key)"
        :disabled="loading || !!error"
        multiple
        :page-size="30"
      />
    </el-form-item>
    <el-button text :loading="loading" @click="load">刷新资源列表</el-button>
  </template>
</template>

<script setup lang="ts">
  import { onMounted, ref } from 'vue'
  import WorkChoicePicker from '@/components/business/work-choice-picker/index.vue'
  import { applicationRequest } from '@/utils/system-applications/client'
  import type { ResourceScope } from '@/api/application-administration'

  const value = defineModel<ResourceScope>('value', { required: true })
  type Field = Exclude<keyof ResourceScope, 'allResources'>
  interface Choice {
    value: string
    label: string
    description: string
  }
  const fields: { key: Field; label: string }[] = [
    { key: 'lineCodes', label: '允许线体' },
    { key: 'projectCodes', label: '允许项目' },
    { key: 'deviceCodes', label: '允许边缘设备' },
    { key: 'sourceKeys', label: '允许数据源' }
  ]
  const choices = ref<Record<Field, Choice[]>>({
    lineCodes: [],
    projectCodes: [],
    deviceCodes: [],
    sourceKeys: []
  })
  const loading = ref(false)
  const error = ref('')
  function options(field: Field) {
    const current = value.value[field]
    const rows = choices.value[field]
    return [
      ...rows,
      ...current
        .filter((id) => !rows.some((x) => x.value === id))
        .map((id) => ({
          value: id,
          label: id.replaceAll('\u001f', ' / '),
          description: '已保存的资源编码'
        }))
    ]
  }
  async function load() {
    loading.value = true
    error.value = ''
    try {
      choices.value = await applicationRequest<Record<Field, Choice[]>>(
        '/api/system-applications/resource-choices'
      )
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      loading.value = false
    }
  }
  onMounted(load)
</script>
