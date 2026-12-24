<template>
  <div v-loading="loading">
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-alert
      title="日常授权在角色上配置。这里可查看权限来源，或维护尚未切换的历史账号授权。"
      type="info"
      :closable="false"
    />
    <GrantSources :sources="sources" />
    <el-collapse v-if="userId"
      ><el-collapse-item title="历史账号直接授权">
        <el-alert v-if="templateError" :title="templateError" type="error" :closable="false" />
        <el-alert
          v-else-if="ready && !templatesLoading && !templates.length"
          title="暂无可用的授权模板。"
          type="info"
          :closable="false"
        />
        <el-button :loading="templatesLoading" @click="reloadTemplates">刷新模板列表</el-button>
        <el-tabs v-if="ready" v-model="code"
          ><el-tab-pane
            v-for="app in applications"
            :key="app.appCode"
            :name="app.appCode"
            :label="app.displayName"
          >
            <el-alert
              v-if="!isDirect(app.appCode)"
              title="此系统的准入由角色决定。请到角色管理调整。"
              type="info"
              :closable="false"
            />
            <template v-else>
              <el-form-item label="授权模板"
                ><WorkChoicePicker
                  v-model="templateId"
                  title="选择授权模板"
                  :disabled="templatesLoading || !!templateError"
                  :page-size="30"
                  :options="
                    templates
                      .filter((t) => templateApplies(t, app.appCode))
                      .map((t) => ({ value: t.id, label: t.name }))
                  "
                /><el-button
                  :disabled="templatesLoading || !!templateError || !templateId"
                  @click="applyTemplate(app.appCode)"
                  >应用模板</el-button
                ></el-form-item
              >
              <GrantFields :value="grants[app.appCode]" :menus="menus" />
            </template> </el-tab-pane
        ></el-tabs> </el-collapse-item
    ></el-collapse>
  </div>
</template>
<script setup lang="ts">
  import { onMounted, ref, reactive } from 'vue'
  import { ElMessageBox } from 'element-plus'
  import { applicationRequest, type ApplicationCode } from '@/utils/system-applications/client'
  import {
    emptyApplicationGrant,
    grantCatalog,
    grantTemplates,
    grantSources,
    templateApplies,
    type ApplicationGrant,
    type GrantTemplate,
    type GrantSources as Sources
  } from '@/api/application-administration'
  import WorkChoicePicker from '@/components/business/work-choice-picker/index.vue'
  import GrantFields from './GrantFields.vue'
  import GrantSources from './GrantSources.vue'
  const props = defineProps<{ userId?: string }>()
  const loading = ref(true),
    ready = ref(false),
    error = ref(''),
    code = ref('A'),
    templateId = ref('')
  const grants = reactive({ A: emptyApplicationGrant('A'), B: emptyApplicationGrant('B') })
  const applications = ref<{ appCode: ApplicationCode; displayName: string }[]>([]),
    menus = ref<{ menuName: string; metaTitle: string }[]>([]),
    templates = ref<GrantTemplate[]>([]),
    sources = ref<Sources>()
  const templateError = ref(''),
    templatesLoading = ref(false)
  async function reloadTemplates() {
    templatesLoading.value = true
    try {
      templates.value = await grantTemplates()
      templateError.value = ''
    } catch (e) {
      templateError.value = `授权模板加载失败：${(e as Error).message}`
    } finally {
      templatesLoading.value = false
    }
  }
  let original = { A: '', B: '' }
  const isDirect = (app: ApplicationCode) =>
    sources.value?.applications.some((x) => x.appCode === app && !x.roleManaged)
  onMounted(async () => {
    try {
      const [catalog, existing, source] = await Promise.all([
        grantCatalog(),
        props.userId
          ? applicationRequest<ApplicationGrant[]>(
              `/api/system-applications/grants/${encodeURIComponent(props.userId)}`
            )
          : Promise.resolve([]),
        props.userId ? grantSources(props.userId) : Promise.resolve(undefined)
      ])
      applications.value = catalog.applications.filter((app) => app.appCode === 'A')
      menus.value = catalog.menus
      sources.value = source && {
        ...source,
        applications: source.applications.filter((app) => app.appCode === 'A')
      }
      for (const g of existing)
        if (g.appCode === 'A' || g.appCode === 'B') Object.assign(grants[g.appCode], g)
      original = { A: JSON.stringify(grants.A), B: JSON.stringify(grants.B) }
      ready.value = true
      if (props.userId) await reloadTemplates()
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      loading.value = false
    }
  })
  async function applyTemplate(app: ApplicationCode) {
    const template = templates.value.find(
      (x) => x.id === templateId.value && templateApplies(x, app)
    )
    if (!template) return
    try {
      await ElMessageBox.confirm(
        `将用“${template.name}”替换当前 ${app} 应用的授权草稿，包括准入、旧角色继承和资源范围；保存账号后才生效。`,
        '应用模板'
      )
      Object.assign(grants[app], JSON.parse(JSON.stringify(template.grant)), {
        appCode: app,
        userId: props.userId || ''
      })
    } catch {
      /* cancelled */
    }
  }
  function changes() {
    if (!ready.value) throw new Error(error.value || '应用授权尚未加载完成')
    return (['A', 'B'] as const)
      .filter((c) => isDirect(c) && JSON.stringify(grants[c]) !== original[c])
      .map((c) => JSON.parse(JSON.stringify(grants[c])) as ApplicationGrant)
  }
  defineExpose({ changes })
</script>
