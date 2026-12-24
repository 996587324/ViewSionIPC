<template>
  <el-alert
    title="旧账号保持现有兼容设置。关闭旧角色继承会改变 A 的实际权限，请先核对权限来源。工作任务业务角色须在工作设置中单独配置。"
    type="info"
    :closable="false"
  />
  <el-form-item label="允许进入"><el-switch v-model="value.enabled" /></el-form-item>
  <el-form-item v-if="value.appCode === 'A'" label="继承旧角色"
    ><el-switch v-model="value.useLegacyPermissions"
  /></el-form-item>
  <el-form-item label="业务权限"
    ><WorkChoicePicker
      v-model="value.permissions"
      title="选择业务权限"
      multiple
      :page-size="30"
      :options="permissionChoices"
    /><el-checkbox
      :model-value="value.permissions.includes('*')"
      @change="all('permissions', !!$event)"
      >全部权限（*）</el-checkbox
    ></el-form-item
  >
  <el-form-item label="MCP 工具范围"
    ><WorkChoicePicker
      v-model="value.mcpScopes"
      title="选择 MCP 工具范围"
      multiple
      :page-size="30"
      :options="scopeChoices"
    /><el-checkbox :model-value="value.mcpScopes.includes('*')" @change="all('mcpScopes', !!$event)"
      >全部工具（*）</el-checkbox
    ></el-form-item
  >
  <ResourceScopePicker :value="value" />
</template>
<script setup lang="ts">
  import { computed } from 'vue'
  import WorkChoicePicker from '@/components/business/work-choice-picker/index.vue'
  import ResourceScopePicker from './ResourceScopePicker.vue'
  import { mcpScopeChoices, type ApplicationGrant } from '@/api/application-administration'
  const value = defineModel<ApplicationGrant>('value', { required: true })
  const props = defineProps<{
    menus: { menuName: string; metaTitle: string }[]
  }>()
  const permissionChoices = computed(() =>
    [
      ...new Set([
        ...props.menus.map((x) => x.menuName),
        'shared-dictionary.read',
        'shared-dictionary.write',
        'source.read',
        ...value.value.permissions
      ])
    ]
      .filter((x) => x !== '*')
      .map((value) => ({
        value,
        label: props.menus.find((x) => x.menuName === value)?.metaTitle || value,
        description: value
      }))
  )
  const scopeChoices = computed(() =>
    [...new Set([...mcpScopeChoices, ...value.value.mcpScopes])]
      .filter((x) => x !== '*')
      .map((value) => ({ value, label: value }))
  )
  function all(field: 'permissions' | 'mcpScopes', enabled: boolean) {
    value.value[field] = enabled
      ? [...new Set([...value.value[field], '*'])]
      : value.value[field].filter((x) => x !== '*')
  }
</script>
