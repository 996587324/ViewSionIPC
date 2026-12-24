<template>
  <section class="art-card p-5" v-loading="loading">
    <div class="flex items-center gap-3 mb-5"
      ><h2 class="text-xl mr-auto">角色管理</h2><ElButton @click="reload">刷新</ElButton
      ><ElButton v-if="!engineer" type="primary" @click="edit()">新增角色</ElButton></div
    >
    <ElTable :data="records" row-key="id">
      <ElTableColumn prop="name" label="角色名称" min-width="150" />
      <ElTableColumn prop="description" label="说明" min-width="200" />
      <ElTableColumn label="类型" width="100"
        ><template #default="{ row }">{{
          row.built_in ? '内置' : '自定义'
        }}</template></ElTableColumn
      >
      <ElTableColumn label="操作" width="180"
        ><template #default="{ row }"
          ><ElButton link type="primary" @click="edit(row as RoleRecord)">{{
            locked(row.id) ? '查看权限' : '编辑授权'
          }}</ElButton
          ><ElButton
            link
            type="danger"
            :disabled="engineer || Boolean(row.built_in)"
            @click="remove(row as RoleRecord)"
            >删除</ElButton
          ></template
        ></ElTableColumn
      >
    </ElTable>
    <ElDialog
      v-model="visible"
      :title="editingId ? '角色与授权' : '新增角色'"
      width="740px"
      destroy-on-close
    >
      <ElForm ref="formRef" :model="form" label-position="top" :disabled="locked(editingId)">
        <ElFormItem
          label="角色名称"
          prop="name"
          :rules="[{ required: true, message: '请输入角色名称', trigger: 'blur' }]"
          ><ElInput v-model.trim="form.name" maxlength="100"
        /></ElFormItem>
        <ElFormItem label="说明"><ElInput v-model="form.description" maxlength="500" /></ElFormItem>
        <ElDivider content-position="left">操作权限</ElDivider>
        <ElCheckboxGroup v-model="form.permissions" class="choices"
          ><ElCheckbox v-for="item in catalog.permissions" :key="item.id" :value="item.id">{{
            item.name
          }}</ElCheckbox></ElCheckboxGroup
        >
        <ElDivider content-position="left">可见菜单</ElDivider>
        <p class="text-sm text-g-600 mb-3"
          >页面还需要对应操作权限才能显示；隐藏菜单不会撤销接口权限。工作台始终可用。</p
        >
        <ElCheckboxGroup v-model="form.menu_ids" class="choices"
          ><ElCheckbox v-for="item in catalog.menus" :key="item.id" :value="item.id">{{
            item.name
          }}</ElCheckbox></ElCheckboxGroup
        >
      </ElForm>
      <template #footer
        ><ElButton @click="visible = false">关闭</ElButton
        ><ElButton v-if="!locked(editingId)" type="primary" :loading="saving" @click="save"
          >保存</ElButton
        ></template
      >
    </ElDialog>
  </section>
</template>
<script setup lang="ts">
  import { identityApi, type RoleRecord, type RoleSave, type Choice } from '@/api/identity'
  import { ElMessage, ElMessageBox, type FormInstance } from 'element-plus'
  import { useUserStore } from '@/store/modules/user'
  const engineer = useUserStore().info.roles?.includes('engineer')
  const locked = (id:string) => engineer || ['admin','engineer','technician'].includes(id)
  defineOptions({ name: 'Role' })
  const records = ref<RoleRecord[]>([])
  const catalog = reactive<{ permissions: Choice[]; menus: Choice[] }>({
    permissions: [],
    menus: []
  })
  const form = reactive<RoleSave>({ name: '', description: '', permissions: [], menu_ids: [] })
  const formRef = ref<FormInstance>()
  const editingId = ref('')
  const visible = ref(false)
  const loading = ref(false)
  const saving = ref(false)
  async function reload() {
    loading.value = true
    try {
      records.value = await identityApi.roles()
    } catch {
      /* 统一显示接口错误。 */
    } finally {
      loading.value = false
    }
  }
  function edit(row?: RoleRecord) {
    editingId.value = row?.id || ''
    Object.assign(form, {
      name: row?.name || '',
      description: row?.description || '',
      permissions: [...(row?.permissions || [])],
      menu_ids: [...(row?.menu_ids || [])]
    })
    visible.value = true
    nextTick(() => formRef.value?.clearValidate())
  }
  async function save() {
    if (!(await formRef.value?.validate().catch(() => false))) return
    saving.value = true
    try {
      if (editingId.value) await identityApi.updateRole(editingId.value, form)
      else await identityApi.createRole(form)
      visible.value = false
      ElMessage.success('角色权限已保存，下次请求按新权限校验')
      await reload()
    } catch {
      /* 保留授权选择。 */
    } finally {
      saving.value = false
    }
  }
  async function remove(row: RoleRecord) {
    try {
      await ElMessageBox.confirm(`确认删除角色“${row.name}”？`, '删除角色', { type: 'warning' })
      await identityApi.deleteRole(row.id)
      ElMessage.success('角色已删除')
      await reload()
    } catch {
      /* 取消或错误不修改页面数据。 */
    }
  }
  onMounted(async () => {
    try {
      Object.assign(catalog, await identityApi.catalog())
    } catch {
      /* 统一显示接口错误。 */
    }
    await reload()
  })
</script>
<style scoped>
  .choices {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
  }
</style>
