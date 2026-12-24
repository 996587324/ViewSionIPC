<template>
  <el-collapse v-if="sources"
    ><el-collapse-item title="查看当前已保存的权限来源（不含未保存修改）">
      <p>平台管理员：{{ sources.platformAdministrator ? '是（独立管理身份）' : '否' }}</p>
      <p>账号角色：{{ sources.legacyRoles.map((x) => x.roleName).join('、') || '无' }}</p>
      <p>账号旧权限：{{ sources.legacyAccountPermissions.join('、') || '无' }}</p>
      <el-table :data="sources.applications" border
        ><el-table-column prop="appCode" label="应用" width="70" /><el-table-column label="准入"
          ><template #default="{ row }">{{
            row.enabled ? '允许' : '禁止'
          }}</template></el-table-column
        ><el-table-column label="权限来源"
          ><template #default="{ row }">{{ sourceLabel(row.appCode) }}</template></el-table-column
        ><el-table-column label="合并权限（准入后生效）"
          ><template #default="{ row }">{{
            row.effectivePermissions.join('、') || '无'
          }}</template></el-table-column
        ><el-table-column label="工艺看板操作与线体" min-width="280">
          <template #default="{ row }">
            <p v-for="description in row.processDescriptions || []" :key="description">{{
              description
            }}</p>
          </template>
        </el-table-column></el-table
      >
      <p v-for="role in sources.legacyRoles" :key="role.roleCode"
        >{{ role.roleName }}：{{ role.permissions.join('、') || '无权限' }}</p
      >
    </el-collapse-item></el-collapse
  >
</template>
<script setup lang="ts">
  import type { GrantSources } from '@/api/application-administration'
  const props = defineProps<{ sources?: GrantSources }>()
  function sourceLabel(appCode: string) {
    const row = props.sources?.applications.find((x) => x.appCode === appCode)
    if (!row) return '未配置'
    if (row.roleManaged)
      return (
        row.roleTemplates
          ?.map((x) => `${x.roleName || x.roleCode} · ${x.templateName}`)
          .join('、') || '未配置角色模板'
      )
    return row.appCode === 'A' && row.useLegacyPermissions
      ? '应用直接授权 + 旧角色 + 账号旧权限'
      : '应用直接授权'
  }
</script>
