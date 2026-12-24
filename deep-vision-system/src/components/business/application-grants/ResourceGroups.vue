<template>
  <section v-loading="loading">
    <el-alert
      title="资源组可供多个角色复用。发布修改后，引用该组的角色同步使用新范围。"
      type="info"
      :closable="false"
    />
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-button :loading="loading" @click="load">刷新资源组</el-button>
    <el-form label-width="130px" :disabled="loading || saving || !!error">
      <el-form-item label="已有资源组">
        <WorkChoicePicker
          v-model="selected"
          title="选择资源组"
          :options="groups.map((x) => ({ value: x.id, label: x.name, description: x.appCode }))"
          :page-size="30"
          @change="edit"
        />
        <el-button @click="reset">新建资源组</el-button>
      </el-form-item>
      <el-form-item label="名称"><el-input v-model.trim="name" maxlength="128" /></el-form-item>
      <el-form-item label="适用系统">
        <el-radio-group v-model="appCode">
          <el-radio-button value="A">A</el-radio-button>
          <el-radio-button value="B">B</el-radio-button>
          <el-radio-button value="AB">A、B 通用</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <ResourceScopePicker :value="scope" />
      <el-button type="primary" :loading="saving" @click="save">{{
        selected ? '发布修改' : '保存资源组'
      }}</el-button>
      <AuthorizationHistory
        :id="selected"
        kind="resource-group"
        :disabled="saving"
        @restore="restore"
      />
    </el-form>
  </section>
</template>

<script setup lang="ts">
  import { onMounted, reactive, ref } from 'vue'
  import { ElMessage, ElMessageBox } from 'element-plus'
  import WorkChoicePicker from '@/components/business/work-choice-picker/index.vue'
  import {
    emptyResourceScope,
    resourceGroups,
    type ResourceGroup
  } from '@/api/application-administration'
  import { applicationRequest } from '@/utils/system-applications/client'
  import ResourceScopePicker from './ResourceScopePicker.vue'
  import AuthorizationHistory from './AuthorizationHistory.vue'

  const groups = ref<ResourceGroup[]>([])
  const selected = ref('')
  const name = ref('')
  const appCode = ref<ResourceGroup['appCode']>('AB')
  const version = ref(0)
  const scope = reactive(emptyResourceScope())
  const loading = ref(false)
  const saving = ref(false)
  const error = ref('')
  async function load() {
    loading.value = true
    error.value = ''
    try {
      groups.value = await resourceGroups()
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      loading.value = false
    }
  }
  function reset() {
    selected.value = ''
    name.value = ''
    version.value = 0
    appCode.value = 'AB'
    Object.assign(scope, emptyResourceScope())
  }
  function edit() {
    const group = groups.value.find((x) => x.id === selected.value)
    if (!group) return
    name.value = group.name
    appCode.value = group.appCode
    version.value = group.version
    Object.assign(scope, JSON.parse(JSON.stringify(group.scope)))
  }
  function restore(definition: unknown) {
    const item = definition as ResourceGroup
    name.value = item.name
    appCode.value = item.appCode
    Object.assign(scope, item.scope)
  }
  async function save() {
    if (!name.value) {
      ElMessage.warning('请填写名称')
      return
    }
    saving.value = true
    try {
      let confirmPublish = false
      if (selected.value) {
        const impact = await applicationRequest<{
          links: { roleCode: string; appCode: string }[]
          accountCount: number
        }>(`/api/system-applications/resource-groups/${encodeURIComponent(selected.value)}/impact`)
        const links = impact.links
        if (links.length) {
          const previous = groups.value.find((x) => x.id === selected.value)!.scope
          const changes = ['lineCodes', 'projectCodes', 'deviceCodes', 'sourceKeys'].map((key) => {
            const field = key as 'lineCodes' | 'projectCodes' | 'deviceCodes' | 'sourceKeys'
            const labels = {
              lineCodes: '线体',
              projectCodes: '项目',
              deviceCodes: '设备',
              sourceKeys: '数据源'
            }
            return `${labels[field]}增加 ${scope[field].filter((id) => !previous[field].includes(id)).length}、减少 ${previous[field].filter((id) => !scope[field].includes(id)).length}`
          })
          if (previous.allResources !== scope.allResources)
            changes.unshift(
              `全部资源由${previous.allResources ? '允许' : '限定'}改为${scope.allResources ? '允许' : '限定'}`
            )
          try {
            await ElMessageBox.confirm(
              `影响 ${links.map((x) => `${x.roleCode}（${x.appCode}）`).join('、')}，涉及 ${impact.accountCount} 个启用账号。${changes.join('；')}。`,
              '确认发布资源组'
            )
          } catch {
            return
          }
          confirmPublish = true
        }
      }
      const result = await applicationRequest<ResourceGroup>(
        '/api/system-applications/resource-groups',
        {
          id: selected.value,
          name: name.value,
          appCode: appCode.value,
          version: version.value,
          scope,
          confirmPublish
        }
      )
      selected.value = result.id
      version.value = result.version
      await load()
      ElMessage.success('资源组已保存')
    } catch (e) {
      ElMessage.error((e as Error).message)
    } finally {
      saving.value = false
    }
  }
  onMounted(load)
</script>
