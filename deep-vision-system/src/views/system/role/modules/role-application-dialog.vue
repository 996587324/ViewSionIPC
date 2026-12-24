<template>
  <ElDialog
    v-model="visible"
    :title="`后台访问权限 · ${role?.roleName || ''}`"
    width="760px"
    @open="load"
  >
    <div v-loading="busy">
      <ElAlert
        title="为角色选择访问权限模板。已有账号可先预览权限迁移结果。"
        type="info"
        :closable="false"
      />
      <ElAlert v-if="error" :title="error" type="error" :closable="false" />
      <ElForm v-if="ready" label-width="90px">
        <template v-for="app in ['A'] as const" :key="app">
          <ElFormItem label="权限模板">
            <WorkChoicePicker
              v-model="selection[app]"
              title="选择后台访问权限模板"
              :page-size="30"
              :options="options(app)"
            />
            <ElButton :disabled="!selection[app]" @click="selection[app] = ''">不开通</ElButton>
          </ElFormItem>
          <template v-if="selection[app]">
            <ElFormItem label="资源范围">
              <el-radio-group v-model="scopeMode[app]">
                <el-radio-button value="custom">单独选择</el-radio-button>
                <el-radio-button value="group">使用资源组</el-radio-button>
                <el-radio-button value="template">沿用模板默认</el-radio-button>
              </el-radio-group>
            </ElFormItem>
            <ResourceScopePicker v-if="scopeMode[app] === 'custom'" :value="scopes[app]" />
            <ElFormItem v-else-if="scopeMode[app] === 'group'" label="资源组">
              <WorkChoicePicker
                v-model="groupIds[app]"
                title="选择资源组"
                :page-size="30"
                :options="
                  groups
                    .filter((x) => x.appCode === app || x.appCode === 'AB')
                    .map((x) => ({ value: x.id, label: x.name }))
                "
              />
            </ElFormItem>
            <p v-else>使用所选模板保存的默认资源范围，模板发布后同步更新。</p>
          </template>
        </template>
        <ElButton type="primary" :disabled="busy" @click="save">保存角色授权</ElButton>
        <ElButton
          :disabled="busy || !saved.A"
          @click="preview('A')"
        >
          预览迁移
        </ElButton>
      </ElForm>
      <template v-if="previewApp">
        <p>{{ previewApp }} 系统历史账号 · {{ rows.length }} 个待核对。仅权限一致的账号可切换。</p>
        <ElTable :data="rows" max-height="320" @selection-change="selectedRows = $event">
          <ElTableColumn type="selection" :selectable="canSwitch" />
          <ElTableColumn prop="name" label="账号" min-width="120" />
          <ElTableColumn label="权限差异" min-width="300">
            <template #default="{ row }">{{ row.differences.join('；') || '一致' }}</template>
          </ElTableColumn>
        </ElTable>
        <ElButton
          type="primary"
          :disabled="busy || !selectedRows.length || selectedRows.length > 100"
          @click="migrate"
          >切换所选账号（每次最多 100 个）</ElButton
        >
      </template>
    </div>
  </ElDialog>
</template>

<script setup lang="ts">
  import { ElMessage, ElMessageBox } from 'element-plus'
  import WorkChoicePicker from '@/components/business/work-choice-picker/index.vue'
  import {
    grantTemplates,
    templateApplies,
    resourceGroups,
    emptyResourceScope,
    type RoleApplicationGrant,
    type GrantTemplate,
    type ResourceGroup
  } from '@/api/application-administration'
  import { applicationRequest, type ApplicationCode } from '@/utils/system-applications/client'
  import ResourceScopePicker from '@/components/business/application-grants/ResourceScopePicker.vue'

  const visible = defineModel<boolean>({ required: true })
  const props = defineProps<{ role?: { roleCode: string; roleName: string } }>()
  const codes = ['A', 'B'] as const
  const selection = reactive({ A: '', B: '' })
  const saved = reactive({ A: '', B: '' })
  const templates = ref<GrantTemplate[]>([])
  const groups = ref<ResourceGroup[]>([])
  const scopeMode = reactive<Record<ApplicationCode, 'custom' | 'group' | 'template'>>({
    A: 'custom',
    B: 'custom'
  })
  const groupIds = reactive({ A: '', B: '' })
  const scopes = reactive({ A: emptyResourceScope(), B: emptyResourceScope() })
  const busy = ref(false)
  const ready = ref(false)
  const error = ref('')
  const previewApp = ref<ApplicationCode>()
  interface MigrationRow {
    userId: string
    name: string
    canSwitch: boolean
    differences: string[]
  }
  const canSwitch = (row: MigrationRow) => row.canSwitch
  const rows = ref<MigrationRow[]>([])
  const selectedRows = ref<MigrationRow[]>([])
  const endpoint = () =>
    `/api/system-applications/role-grants/${encodeURIComponent(props.role!.roleCode)}`
  const options = (app: ApplicationCode) =>
    templates.value
      .filter(
        (x) =>
          templateApplies(x, app) &&
          !x.grant.useLegacyPermissions &&
          (x.grant.enabled || x.id === saved[app])
      )
      .map((x) => ({
        value: x.id,
        label: x.name,
        description: x.grant.enabled ? '' : '模板已停用'
      }))

  async function load() {
    if (!props.role) return
    busy.value = true
    ready.value = false
    error.value = ''
    previewApp.value = undefined
    try {
      const [list, grants, resourceList] = await Promise.all([
        grantTemplates(),
        applicationRequest<RoleApplicationGrant[]>(endpoint()),
        resourceGroups()
      ])
      templates.value = list
      groups.value = resourceList
      for (const app of codes) {
        const grant = grants.find((x) => x.appCode === app)
        selection[app] = saved[app] = grant?.templateId || ''
        groupIds[app] = grant?.resourceGroupId || ''
        Object.assign(scopes[app], emptyResourceScope(), grant?.scope || {})
        scopeMode[app] = grant?.resourceGroupId
          ? 'group'
          : grant?.scope || !grant
            ? 'custom'
            : 'template'
      }
      ready.value = true
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      busy.value = false
    }
  }

  async function save() {
    if (codes.some((app) => selection[app] && scopeMode[app] === 'group' && !groupIds[app])) {
      ElMessage.warning('请选择资源组')
      return
    }
    try {
      await ElMessageBox.confirm(
        '保存后，使用该角色授权的账号会按最新配置访问后台。',
        '保存角色授权'
      )
    } catch {
      return
    }
    busy.value = true
    try {
      await applicationRequest(
        endpoint(),
        codes.map((appCode) => ({
          appCode,
          templateId: selection[appCode],
          scope: scopeMode[appCode] === 'custom' ? scopes[appCode] : null,
          resourceGroupId: scopeMode[appCode] === 'group' ? groupIds[appCode] : null
        }))
      )
      ElMessage.success('角色授权已保存')
      await load()
    } catch (e) {
      ElMessage.error((e as Error).message)
    } finally {
      busy.value = false
    }
  }

  async function preview(app: ApplicationCode) {
    busy.value = true
    previewApp.value = undefined
    selectedRows.value = []
    try {
      rows.value = await applicationRequest<MigrationRow[]>(`${endpoint()}/migration/${app}`)
      previewApp.value = app
    } catch (e) {
      ElMessage.error((e as Error).message)
    } finally {
      busy.value = false
    }
  }

  async function migrate() {
    const appCode = previewApp.value
    if (!appCode) return
    const userIds = selectedRows.value.map((x) => x.userId)
    try {
      await ElMessageBox.confirm(
        `将 ${userIds.length} 个账号的 ${appCode} 系统权限交由角色管理。之后角色变更会同步生效。`,
        '确认切换'
      )
    } catch {
      return
    }
    busy.value = true
    try {
      const count = await applicationRequest<number>(`${endpoint()}/migration`, {
        appCode,
        userIds
      })
      ElMessage.success(`已切换 ${count} 个账号`)
      await preview(appCode)
    } catch (e) {
      ElMessage.error((e as Error).message)
    } finally {
      busy.value = false
    }
  }
</script>
