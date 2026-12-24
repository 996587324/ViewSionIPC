<template>
  <div v-loading="loading">
    <el-tabs>
      <el-tab-pane label="权限模板" name="permissions">
        <el-alert
          title="模板在这里统一维护。角色引用已发布的模板，历史账号直接授权继续使用已保存的配置。"
          type="info"
          :closable="false"
        />
        <el-alert v-if="loadError" :title="loadError" type="error" :closable="false" />
        <el-alert
          v-else-if="!loading && !templates.length"
          title="暂无已保存的授权模板。请填写模板名称、适用应用及授权范围后保存；旧角色和已有账号不会自动转换为模板。"
          type="info"
          :closable="false"
        />
        <el-button :loading="loading" :disabled="saving" @click="load">刷新模板列表</el-button>
        <el-form label-width="130px" :disabled="saving || loading || !!loadError"
          ><el-form-item label="已有模板"
            ><WorkChoicePicker
              v-model="selected"
              title="选择授权模板"
              :page-size="30"
              :options="
                templates.map((t) => ({ value: t.id, label: t.name, description: t.grant.appCode }))
              "
              @change="edit"
            /><el-button @click="reset">新建模板</el-button></el-form-item
          >
          <el-form-item label="模板名称"
            ><el-input v-model.trim="name" maxlength="128"
          /></el-form-item>
          <el-form-item label="适用应用"
            ><el-select v-model="appScope" @change="changeScope"
              ><el-option
                v-for="app in applications"
                :key="app.appCode"
                :value="app.appCode"
                :label="app.displayName"
              />
              <el-option value="AB" label="A、B 通用" /> </el-select
          ></el-form-item>
          <GrantFields :value="value" :menus="menus" /><el-button
            type="primary"
            :loading="saving"
            @click="save"
            >{{ selected ? '发布模板修改' : '保存新模板' }}</el-button
          >
          <AuthorizationHistory
            :id="selected"
            kind="template"
            :disabled="saving"
            @restore="restore"
          />
        </el-form>
      </el-tab-pane>
      <el-tab-pane label="资源组" name="resources" lazy><ResourceGroups /></el-tab-pane>
    </el-tabs>
  </div>
</template>
<script setup lang="ts">
  import { onMounted, reactive, ref } from 'vue'
  import { ElMessage, ElMessageBox } from 'element-plus'
  import { applicationRequest } from '@/utils/system-applications/client'
  import {
    grantCatalog,
    grantTemplates,
    emptyApplicationGrant,
    type GrantTemplate
  } from '@/api/application-administration'
  import WorkChoicePicker from '@/components/business/work-choice-picker/index.vue'
  import GrantFields from './GrantFields.vue'
  import ResourceGroups from './ResourceGroups.vue'
  import AuthorizationHistory from './AuthorizationHistory.vue'
  const emit = defineEmits<{ changed: [templates: GrantTemplate[]] }>()
  const loadError = ref('')
  const loading = ref(true),
    saving = ref(false),
    selected = ref(''),
    name = ref(''),
    version = ref(0)
  const value = reactive(emptyApplicationGrant('A'))
  const appScope = ref<GrantTemplate['grant']['appCode']>('A')
  function changeScope() {
    value.appCode = appScope.value === 'A' ? 'A' : 'B'
    value.useLegacyPermissions = false
  }
  const templates = ref<GrantTemplate[]>([]),
    menus = ref<Awaited<ReturnType<typeof grantCatalog>>['menus']>([]),
    applications = ref<Awaited<ReturnType<typeof grantCatalog>>['applications']>([])
  async function load() {
    loading.value = true
    loadError.value = ''
    try {
      const [catalog, list] = await Promise.all([grantCatalog(), grantTemplates()])
      menus.value = catalog.menus
      applications.value = catalog.applications
      templates.value = list
      emit('changed', list)
    } catch (e) {
      loadError.value = `授权模板加载失败：${(e as Error).message}`
    } finally {
      loading.value = false
    }
  }
  onMounted(load)

  function reset() {
    selected.value = ''
    name.value = ''
    version.value = 0
    appScope.value = 'A'
    Object.assign(value, emptyApplicationGrant('A'))
  }
  function edit() {
    const item = templates.value.find((x) => x.id === selected.value)
    if (item) {
      name.value = item.name
      version.value = item.version
      appScope.value = item.grant.appCode
      Object.assign(value, JSON.parse(JSON.stringify(item.grant)), {
        appCode: appScope.value === 'A' ? 'A' : 'B'
      })
    }
  }
  function restore(definition: unknown) {
    const item = definition as GrantTemplate
    name.value = item.name
    appScope.value = item.grant.appCode
    Object.assign(value, item.grant, { appCode: item.grant.appCode === 'A' ? 'A' : 'B' })
  }
  async function save() {
    if (!name.value) {
      ElMessage.warning('请填写模板名称')
      return
    }
    saving.value = true
    try {
      let confirmPublish = false
      if (selected.value) {
        const impact = await applicationRequest<{
          links: { roleCode: string; appCode: string }[]
          accountCount: number
        }>(`/api/system-applications/grant-templates/${encodeURIComponent(selected.value)}/impact`)
        if (impact.links.length) {
          try {
            await ElMessageBox.confirm(
              `关联角色与系统：${impact.links.map((x) => `${x.roleCode}（${x.appCode}）`).join('、')}。涉及 ${impact.accountCount} 个启用账号。角色授权会在发布后更新。`,
              '确认发布模板'
            )
          } catch {
            return
          }
          confirmPublish = true
        }
      }
      const result = await applicationRequest<GrantTemplate>(
        '/api/system-applications/grant-templates',
        {
          id: selected.value,
          name: name.value,
          version: version.value,
          confirmPublish,
          grant: { ...value, appCode: appScope.value }
        }
      )
      templates.value = await grantTemplates()
      emit('changed', templates.value)
      selected.value = result.id
      version.value = result.version
      ElMessage.success('模板已发布')
    } catch (e) {
      ElMessage.error((e as Error).message)
    } finally {
      saving.value = false
    }
  }
</script>
