<template>
  <section class="art-card p-5" v-loading="loading">
    <div class="flex items-center gap-3 mb-5"
      ><h2 class="text-xl mr-auto">菜单管理</h2><ElButton @click="reload">刷新</ElButton></div
    >
    <ElAlert
      class="mb-4"
      type="info"
      :closable="false"
      title="可修改菜单名称、图标、排序和启用状态。菜单访问范围在角色授权中设置；修改后重新登录生效。"
    />
    <ElTable :data="records" row-key="id" default-expand-all>
      <ElTableColumn prop="title" label="菜单名称" min-width="180" />
      <ElTableColumn prop="name" label="菜单标识" min-width="170" />
      <ElTableColumn prop="path" label="路径" min-width="150" />
      <ElTableColumn prop="permission" label="所需权限" min-width="150" />
      <ElTableColumn prop="sort" label="排序" width="80" />
      <ElTableColumn label="状态" width="100"
        ><template #default="{ row }"
          ><ElTag :type="row.enabled ? 'success' : 'info'">{{
            row.enabled ? '启用' : '停用'
          }}</ElTag></template
        ></ElTableColumn
      >
      <ElTableColumn label="操作" width="100"
        ><template #default="{ row }"
          ><ElButton v-if="!engineer" link type="primary" @click="edit(row as MenuRecord)">编辑</ElButton></template
        ></ElTableColumn
      >
    </ElTable>
    <ElDialog v-model="visible" title="编辑菜单" width="500px">
      <ElForm label-width="90px" @submit.prevent="save">
        <ElFormItem label="名称"><ElInput v-model.trim="form.title" maxlength="100" /></ElFormItem>
        <ElFormItem label="图标"
          ><ElInput v-model.trim="form.icon" maxlength="100" placeholder="例如 ri:scan-2-line"
        /></ElFormItem>
        <ElFormItem label="排序"
          ><ElInputNumber v-model="form.sort" :min="0" :max="10000"
        /></ElFormItem>
        <ElFormItem label="启用"
          ><ElSwitch
            v-model="form.enabled"
            :disabled="['Dashboard', 'Console'].includes(editingId)"
        /></ElFormItem>
      </ElForm>
      <template #footer
        ><ElButton @click="visible = false">取消</ElButton
        ><ElButton type="primary" :loading="saving" @click="save">保存</ElButton></template
      >
    </ElDialog>
  </section>
</template>
<script setup lang="ts">
  import { identityApi, type MenuRecord } from '@/api/identity'
  import { ElMessage } from 'element-plus'
  import { useUserStore } from '@/store/modules/user'
  const engineer = useUserStore().info.roles?.includes('engineer')
  defineOptions({ name: 'Menu' })
  const records = ref<MenuRecord[]>([])
  const loading = ref(false)
  const saving = ref(false)
  const visible = ref(false)
  const editingId = ref('')
  const form = reactive({ title: '', icon: '', sort: 0, enabled: true })
  async function reload() {
    loading.value = true
    try {
      records.value = await identityApi.menus()
    } catch {
      /* 统一显示接口错误。 */
    } finally {
      loading.value = false
    }
  }
  function edit(row: MenuRecord) {
    editingId.value = row.id
    Object.assign(form, {
      title: row.title,
      icon: row.meta.icon || '',
      sort: row.sort,
      enabled: Boolean(row.enabled)
    })
    visible.value = true
  }
  async function save() {
    if (!form.title) {
      ElMessage.warning('请输入菜单名称')
      return
    }
    saving.value = true
    try {
      await identityApi.updateMenu(editingId.value, form)
      visible.value = false
      ElMessage.success('菜单已保存，重新登录后更新导航')
      await reload()
    } catch {
      /* 保留编辑内容。 */
    } finally {
      saving.value = false
    }
  }
  onMounted(reload)
</script>
