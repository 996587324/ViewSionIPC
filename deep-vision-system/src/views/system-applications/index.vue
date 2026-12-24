<template>
  <section class="application-admin" v-loading="loading">
    <div class="toolbar"
      ><h2>系统管理 · 应用与授权</h2
      ><el-button @click="$router.push('/system/user')">返回用户管理</el-button></div
    >
    <el-alert
      title="只有平台管理员可以修改。A/B 的名称、入口和菜单独立；共享中文映射只有一份。授权为空默认拒绝。"
      :closable="false"
    />
    <el-tabs v-model="activeTab" class="mt-4">
      <el-tab-pane label="应用与菜单配置" name="applications">
        <el-card
          v-for="application in applications"
          :key="application.appCode"
          class="application-card"
        >
          <el-form label-width="110px">
            <el-form-item label="固定系统编码">{{ application.appCode }}</el-form-item>
            <el-form-item label="显示名称"
              ><el-input v-model.trim="application.displayName" maxlength="128"
            /></el-form-item>
            <el-form-item label="固定进入地址"
              ><el-input
                v-model.trim="application.entryUrl"
                placeholder="A：站点/#/portal；B：另一个站点/#/auth/entry"
            /></el-form-item>
            <el-form-item label="首页路径"
              ><el-input v-model.trim="application.homePath"
            /></el-form-item>
            <el-form-item label="启用"><el-switch v-model="application.enabled" /></el-form-item>
            <el-form-item label="所属菜单">
              <el-select
                v-model="menuSelection[application.appCode]"
                multiple
                filterable
                collapse-tags
                collapse-tags-tooltip
                style="width: 100%"
              >
                <el-option
                  v-for="menu in availableMenus(application.appCode)"
                  :key="menu.menuId"
                  :value="menu.menuId"
                  :label="`${menu.metaTitle || menu.menuName} (${menu.menuName})`"
                />
              </el-select>
            </el-form-item>
            <el-button type="primary" :loading="saving" @click="saveApplication(application)"
              >保存入口与菜单</el-button
            >
          </el-form>
        </el-card>
      </el-tab-pane>
      <el-tab-pane label="历史账号授权" name="grants">
        <el-alert
          title="日常授权请到角色管理配置 A/B 系统。此处用于维护尚未迁移的账号直接授权。"
          type="info"
          :closable="false"
        />
        <el-form label-width="120px" :disabled="saving || loadingGrant">
          <el-form-item label="后台账号">
            <WorkChoicePicker
              v-model="selectedUsers"
              title="选择授权账号"
              multiple
              :page-size="30"
              :options="
                users.map((u) => ({
                  value: u.userId,
                  label: u.userName,
                  description: u.userId,
                  groupLabel: u.enabled === false ? '已停用' : '启用'
                }))
              "
              @change="loadGrants"
            />
            <el-button text @click="refreshUsers">刷新账号列表</el-button>
          </el-form-item>
          <el-alert
            v-if="isBatch"
            title="批量模式：默认追加选中权限；开关默认保持各账号原值。新账号须明确选择允许进入。"
            type="info"
            :closable="false"
          />
          <el-form-item v-if="isBatch" label="批量方式"
            ><el-radio-group v-model="batchMode"
              ><el-radio value="Append">追加授权</el-radio
              ><el-radio value="Replace">覆盖授权</el-radio></el-radio-group
            ></el-form-item
          >
          <el-form-item label="授权系统"
            ><el-radio-group v-model="selectedCode" @change="selectGrant"
              ><el-radio-button
                v-for="application in applications"
                :key="application.appCode"
                :value="application.appCode"
                >{{ application.displayName }}</el-radio-button
              ></el-radio-group
            ></el-form-item
          >
          <el-form-item label="允许进入"
            ><el-select v-if="isBatch" v-model="batchFlags.enabled"
              ><el-option label="保持原值" value="Keep" /><el-option
                label="允许进入"
                value="On" /><el-option label="禁止进入" value="Off" /></el-select
            ><el-switch v-else v-model="grant.enabled"
          /></el-form-item>
          <el-form-item v-if="selectedCode === 'A'" label="兼容旧角色"
            ><el-select v-if="isBatch" v-model="batchFlags.legacy"
              ><el-option label="保持原值" value="Keep" /><el-option
                label="开启"
                value="On" /><el-option label="关闭" value="Off" /></el-select
            ><el-switch v-else v-model="grant.useLegacyPermissions" /><span class="hint"
              >仅 A 可继承原有角色权限</span
            ></el-form-item
          >
          <el-alert v-if="templateError" :title="templateError" type="error" :closable="false" />
          <el-alert
            v-else-if="
              !templatesLoading && !templates.some((t) => templateApplies(t, selectedCode))
            "
            :title="`当前 ${selectedCode} 应用暂无授权模板，请在授权模板页创建并保存。`"
            type="info"
            :closable="false"
          />
          <el-form-item label="授权模板"
            ><WorkChoicePicker
              v-model="templateId"
              title="选择授权模板"
              :disabled="templatesLoading || !!templateError"
              :page-size="30"
              :options="
                templates
                  .filter((t) => templateApplies(t, selectedCode))
                  .map((t) => ({ value: t.id, label: t.name }))
              "
            /><el-button
              :disabled="templatesLoading || !!templateError || !templateId"
              @click="applyTemplate"
              >应用模板</el-button
            ><el-button text @click="reloadTemplates">刷新模板</el-button></el-form-item
          >
          <GrantSources :sources="sources" />
          <el-form-item label="业务权限">
            <WorkChoicePicker
              v-model="grant.permissions"
              title="选择业务权限"
              multiple
              :page-size="30"
              :options="permissionChoices"
            />
            <el-checkbox
              :model-value="grant.permissions.includes('*')"
              @change="toggleAll('permissions', !!$event)"
              >全部权限（*）</el-checkbox
            >
          </el-form-item>
          <el-form-item label="MCP 工具范围">
            <WorkChoicePicker
              v-model="grant.mcpScopes"
              title="选择 MCP 工具范围"
              multiple
              :page-size="30"
              :options="scopeChoices"
            />
            <el-checkbox
              :model-value="grant.mcpScopes.includes('*')"
              @change="toggleAll('mcpScopes', !!$event)"
              >全部工具（*）</el-checkbox
            >
          </el-form-item>
          <el-form-item label="全部业务资源"
            ><el-select v-if="isBatch" v-model="batchFlags.resources"
              ><el-option label="保持原值" value="Keep" /><el-option
                label="开启"
                value="On" /><el-option label="关闭" value="Off" /></el-select
            ><el-switch v-else v-model="grant.allResources" /><span class="hint"
              >显式授权所有线体、项目和设备；非默认开启</span
            ></el-form-item
          >
          <template v-if="isBatch || !grant.allResources">
            <el-form-item v-for="field in resourceFields" :key="field.key" :label="field.label">
              <el-select
                v-model="grant[field.key]"
                multiple
                filterable
                allow-create
                default-first-option
                collapse-tags
                style="width: 100%"
                :placeholder="field.placeholder"
              >
                <el-option
                  v-for="value in grant[field.key]"
                  :key="value"
                  :label="value"
                  :value="value"
                />
              </el-select>
            </el-form-item>
            <el-form-item label="批量授权编码">
              <el-select v-model="batchField"
                ><el-option
                  v-for="field in resourceFields"
                  :key="field.key"
                  :label="field.label"
                  :value="field.key"
              /></el-select>
              <el-input
                v-model="batchCodes"
                type="textarea"
                placeholder="每行一个编码；数据源每行使用 租户|设备，保存时转换为内部复合标识"
              />
              <el-button @click="applyBatch">批量加入</el-button>
            </el-form-item>
          </template>
          <el-button
            type="primary"
            :disabled="!selectedUsers.length || loadingGrant"
            :loading="saving"
            @click="saveGrant"
            >{{
              isBatch ? `保存 ${selectedUsers.length} 个账号授权` : '保存当前系统授权'
            }}</el-button
          >
        </el-form>
      </el-tab-pane>
      <el-tab-pane label="授权模板" name="templates"
        ><GrantTemplates @changed="templatesChanged"
      /></el-tab-pane>
    </el-tabs>
  </section>
</template>

<script setup lang="ts">
  import { ElMessage, ElMessageBox } from 'element-plus'
  import {
    applicationRequest,
    getApplicationCode,
    setApplicationName,
    type ApplicationInfo,
    type ApplicationCode
  } from '@/utils/system-applications/client'

  import { useRoute } from 'vue-router'
  import GrantTemplates from '@/components/business/application-grants/GrantTemplates.vue'
  import GrantSources from '@/components/business/application-grants/GrantSources.vue'
  import {
    grantTemplates,
    templateApplies,
    grantSources,
    type GrantTemplate,
    type GrantSources as Sources
  } from '@/api/application-administration'
  const activeTab = ref(useRoute().query.tab === 'grants' ? 'grants' : 'applications')
  const templates = ref<GrantTemplate[]>([])
  const templateId = ref('')
  const sources = ref<Sources>()
  const templatesLoading = ref(false)
  const templateError = ref('')
  function templatesChanged(list: GrantTemplate[]) {
    templates.value = list
    templateError.value = ''
  }
  async function reloadTemplates() {
    templatesLoading.value = true
    try {
      templatesChanged(await grantTemplates())
    } catch (e) {
      templateError.value = `授权模板加载失败：${(e as Error).message}`
    } finally {
      templatesLoading.value = false
    }
  }

  async function applyTemplate() {
    const template = templates.value.find(
      (x) => x.id === templateId.value && templateApplies(x, selectedCode.value)
    )
    if (!template) return
    try {
      await ElMessageBox.confirm(
        `应用“${template.name}”会替换当前授权草稿，包括准入和资源范围；保存后才生效。`,
        '应用授权模板'
      )
      Object.assign(grant, JSON.parse(JSON.stringify(template.grant)), {
        appCode: selectedCode.value,
        userId: selectedUsers.value.length === 1 ? selectedUsers.value[0] : ''
      })
      if (isBatch.value)
        Object.assign(batchFlags, {
          enabled: grant.enabled ? 'On' : 'Off',
          legacy: grant.useLegacyPermissions ? 'On' : 'Off',
          resources: grant.allResources ? 'On' : 'Off'
        })
    } catch {
      /* cancelled */
    }
  }
  import WorkChoicePicker from '@/components/business/work-choice-picker/index.vue'

  interface Menu {
    menuId: string
    menuName: string
    metaTitle: string
    component: string
  }
  interface Grant {
    userId: string
    appCode: ApplicationCode
    enabled: boolean
    useLegacyPermissions: boolean
    allResources: boolean
    permissions: string[]
    mcpScopes: string[]
    lineCodes: string[]
    projectCodes: string[]
    deviceCodes: string[]
    sourceKeys: string[]
  }
  type ResourceField = 'lineCodes' | 'projectCodes' | 'deviceCodes' | 'sourceKeys'
  const loading = ref(false)
  const saving = ref(false)
  const applications = ref<ApplicationInfo[]>([])
  const menus = ref<Menu[]>([])
  const users = ref<{ userId: string; userName: string; enabled?: boolean }[]>([])
  const menuSelection = reactive<Record<ApplicationCode, string[]>>({ A: [], B: [] })
  const selectedUsers = ref<string[]>([])
  const isBatch = computed(() => selectedUsers.value.length > 1)
  const loadingGrant = ref(false)
  const batchMode = ref('Append')
  const batchFlags = reactive({ enabled: 'Keep', legacy: 'Keep', resources: 'Keep' })
  let grantRevision = 0
  function toggleAll(field: 'permissions' | 'mcpScopes', value: boolean) {
    grant[field] = value
      ? [...new Set([...grant[field], '*'])]
      : grant[field].filter((x) => x !== '*')
  }
  const permissionChoices = computed(() =>
    [...new Set([...permissions.value, ...grant.permissions])]
      .filter((x) => x !== '*')
      .map((value) => ({
        value,
        label: menus.value.find((m) => m.menuName === value)?.metaTitle || value,
        description: value
      }))
  )
  const scopeChoices = computed(() =>
    [...new Set([...mcpScopes, ...grant.mcpScopes])]
      .filter((x) => x !== '*')
      .map((value) => ({
        value,
        label: value,
        description: value.endsWith('.read')
          ? '读取'
          : value.endsWith('.write')
            ? '写入'
            : '工具权限'
      }))
  )
  async function refreshUsers() {
    const result = await applicationRequest<{ users: typeof users.value }>(
      '/api/system-applications/administration'
    )
    users.value = result.users
  }
  const selectedCode = ref<ApplicationCode>('A')
  const grants = ref<Grant[]>([])
  const grant = reactive<Grant>(emptyGrant())
  const batchCodes = ref('')
  const batchField = ref<ResourceField>('lineCodes')
  const resourceFields: { key: ResourceField; label: string; placeholder: string }[] = [
    {
      key: 'lineCodes',
      label: '允许线体',
      placeholder: '生产线体编码；工艺线体使用 process:ID（配置页可查 ID）'
    },
    { key: 'projectCodes', label: '允许项目', placeholder: '输入项目编码并回车，也可批量粘贴' },
    { key: 'deviceCodes', label: '允许边缘设备', placeholder: '输入边缘设备编码并回车' },
    { key: 'sourceKeys', label: '允许实时数据源', placeholder: '建议通过下方批量输入 租户|设备' }
  ]
  const permissions = computed(() => [
    ...new Set([
      ...menus.value.map((item) => item.menuName),
      '*',
      'shared-dictionary.read',
      'shared-dictionary.write',
      'source.read'
    ])
  ])
  const mcpScopes = [
    '*',
    'dashboard.read',
    'device-card.read',
    'device-history.read',
    'device-alert.read',
    'device-alert.write',
    'project.read',
    'edge.overview.read',
    'edge.device.read',
    'edge.queue.read',
    'edge.event.read',
    'user.audit.read',
    'clawbot.read',
    'clawbot.write'
  ]

  function emptyGrant(): Grant {
    return {
      userId: '',
      appCode: 'A',
      enabled: false,
      useLegacyPermissions: false,
      allResources: false,
      permissions: [],
      mcpScopes: [],
      lineCodes: [],
      projectCodes: [],
      deviceCodes: [],
      sourceKeys: []
    }
  }

  function availableMenus(code: ApplicationCode) {
    return code === 'A'
      ? menus.value.filter((item) => !item.menuName.startsWith('SystemB'))
      : menus.value.filter((item) => item.menuName !== 'SystemBSharedModelDictionary')
  }

  onMounted(async () => {
    loading.value = true
    try {
      const data = await applicationRequest<{
        applications: ApplicationInfo[]
        users: typeof users.value
        menus: Menu[]
        applicationMenus: { appCode: ApplicationCode; menuId: string }[]
      }>('/api/system-applications/administration')
      await reloadTemplates()
      applications.value = data.applications
      users.value = data.users
      menus.value = data.menus
      for (const code of ['A', 'B'] as const)
        menuSelection[code] = data.applicationMenus
          .filter((item) => item.appCode === code)
          .map((item) => item.menuId)
    } catch (error) {
      ElMessage.error((error as Error).message)
    } finally {
      loading.value = false
    }
  })

  async function saveApplication(application: ApplicationInfo) {
    saving.value = true
    try {
      await applicationRequest('/api/system-applications/configuration', application)
      await applicationRequest(
        `/api/system-applications/menus/${application.appCode}`,
        menuSelection[application.appCode]
      )
      if (application.appCode === getApplicationCode()) setApplicationName(application.displayName)
      ElMessage.success('系统配置已保存；菜单授权下次进入系统生效')
    } catch (error) {
      ElMessage.error((error as Error).message)
    } finally {
      saving.value = false
    }
  }

  async function loadGrants() {
    const revision = ++grantRevision
    sources.value = undefined
    grants.value = []
    batchMode.value = 'Append'
    Object.assign(batchFlags, { enabled: 'Keep', legacy: 'Keep', resources: 'Keep' })
    selectGrant()
    if (selectedUsers.value.length !== 1) {
      loadingGrant.value = false
      return
    }
    loadingGrant.value = true
    try {
      const [result, source] = await Promise.all([
        applicationRequest<Grant[]>(
          `/api/system-applications/grants/${encodeURIComponent(selectedUsers.value[0])}`
        ),
        grantSources(selectedUsers.value[0])
      ])
      if (revision !== grantRevision) return
      sources.value = source
      grants.value = result
      selectGrant()
    } catch (error) {
      if (revision === grantRevision) {
        selectedUsers.value = []
        ElMessage.error((error as Error).message)
      }
    } finally {
      if (revision === grantRevision) loadingGrant.value = false
    }
  }

  function selectGrant() {
    const existing =
      !isBatch.value && grants.value.find((item) => item.appCode === selectedCode.value)
    Object.assign(grant, emptyGrant(), existing ? JSON.parse(JSON.stringify(existing)) : {}, {
      userId: selectedUsers.value.length === 1 ? selectedUsers.value[0] : '',
      appCode: selectedCode.value
    })
    Object.assign(batchFlags, { enabled: 'Keep', legacy: 'Keep', resources: 'Keep' })
  }

  function applyBatch() {
    const values = batchCodes.value
      .split(/[\r\n,，;；]+/)
      .map((item) => item.trim())
      .filter(Boolean)
      .map((item) => (batchField.value === 'sourceKeys' ? item.replace('|', '\u001f') : item))
    grant[batchField.value] = [...new Set([...grant[batchField.value], ...values])]
    batchCodes.value = ''
  }

  async function saveGrant() {
    saving.value = true
    try {
      if (isBatch.value) {
        await ElMessageBox.confirm(
          `将对 ${selectedUsers.value.length} 个账号执行${batchMode.value === 'Replace' ? '覆盖授权：未选的原权限及资源将被移除' : '追加授权：保留各自原权限及资源'}。是否保存？`,
          '确认批量授权'
        )
        const flag = (value: string) => (value === 'Keep' ? null : value === 'On')
        await applicationRequest('/api/system-applications/grants-batch', {
          userIds: [...selectedUsers.value],
          mode: batchMode.value,
          grant: JSON.parse(JSON.stringify(grant)),
          enabled: flag(batchFlags.enabled),
          useLegacyPermissions: selectedCode.value === 'A' ? flag(batchFlags.legacy) : null,
          allResources: flag(batchFlags.resources),
          confirm: true
        })
      } else await applicationRequest('/api/system-applications/grants', grant)
      await loadGrants()
      ElMessage.success('授权已保存；撤销后已有令牌也会拒绝访问')
    } catch (error) {
      if (error === 'cancel' || error === 'close') return
      ElMessage.error((error as Error).message)
    } finally {
      saving.value = false
    }
  }
</script>

<style scoped>
  .application-admin {
    padding: 20px;
  }
  .toolbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 18px;
  }
  .application-card {
    margin: 18px 0;
  }
  .hint {
    margin-left: 12px;
    color: var(--el-text-color-secondary);
  }
</style>
