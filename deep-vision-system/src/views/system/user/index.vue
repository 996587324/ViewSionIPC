<template>
  <section class="art-card p-5" v-loading="loading">
    <div class="flex flex-wrap items-center gap-3 mb-5">
      <h2 class="text-xl mr-auto">用户管理</h2>
      <ElInput
        v-model="query.search"
        placeholder="账号或姓名"
        clearable
        style="width: 240px"
        @keyup.enter="search"
      />
      <ElButton @click="search">查询</ElButton>
      <ElButton type="primary" @click="edit()">新增用户</ElButton>
    </div>
    <ElAlert
      class="mb-4"
      type="info"
      :closable="false"
      title="管理员可分配账号权限，工程师可管理技术员。技术员仅使用工作台。变更权限后，目标账号需重新登录。"
    />
    <ElTable :data="records" row-key="id">
      <ElTableColumn prop="username" label="账号" min-width="150" />
      <ElTableColumn prop="display_name" label="姓名" min-width="130" />
      <ElTableColumn label="角色" min-width="200">
        <template #default="{ row }"
          ><ElTag v-for="role in row.roles" :key="role" class="mr-2">{{
            roleName(role)
          }}</ElTag></template
        >
      </ElTableColumn>
      <ElTableColumn label="状态" width="100"
        ><template #default="{ row }"
          ><ElTag :type="row.enabled ? 'success' : 'info'">{{
            row.enabled ? '启用' : '停用'
          }}</ElTag></template
        ></ElTableColumn
      >
      <ElTableColumn prop="legacy_user_id" label="旧用户编号" min-width="120" />
      <ElTableColumn label="操作" width="220" fixed="right">
        <template #default="{ row }"
          ><ElButton v-if="(admin || engineer && row.roles.length===1 && row.roles[0]==='technician') && row.id!==String(user.info.userId)" link type="primary" @click="authorize(row as UserRecord)">权限</ElButton>
          <ElButton v-if="!engineer || row.roles.length===1 && row.roles[0]==='technician'" link type="primary" @click="edit(row as UserRecord)" >编辑</ElButton
          ><ElButton
            link
            v-if="!engineer || row.roles.length===1 && row.roles[0]==='technician'"
            type="danger" 
            :disabled="row.id === String(user.info.userId)"
            @click="remove(row as UserRecord)"
            >删除</ElButton
          ></template
        >
      </ElTableColumn>
    </ElTable>
    <ElPagination
      class="mt-5 justify-end"
      v-model:current-page="query.current"
      :page-size="query.size"
      :total="total"
      layout="total, prev, pager, next"
      @current-change="reload"
    />
    <ElDialog
      v-model="visible"
      :title="editingId ? '编辑用户' : '新增用户'"
      width="540px"
      destroy-on-close
    >
      <ElForm ref="formRef" :model="form" :rules="rules" label-width="90px" @submit.prevent="save">
        <ElFormItem label="账号" prop="username"
          ><ElInput
            v-model.trim="form.username"
            maxlength="64"
            placeholder="字母、数字、中文、下划线、点或短横线"
        /></ElFormItem>
        <ElFormItem label="姓名" prop="display_name"
          ><ElInput v-model.trim="form.display_name" maxlength="100"
        /></ElFormItem>
        <ElFormItem :label="editingId ? '重置密码' : '密码'" prop="password"
          ><ElInput
            v-model="form.password"
            type="password"
            show-password
            autocomplete="new-password"
            :placeholder="editingId ? '留空保留原密码；设置后需重新登录' : '至少 12 位'"
        /></ElFormItem>
        <ElFormItem label="角色"
          ><ElSelect v-model="form.roles" multiple @change="selectRoles" class="w-full"
            ><ElOption
              v-for="role in options"
              :key="role.id"
              :label="role.name"
              :value="role.id" /></ElSelect
        ></ElFormItem>
        <ElFormItem label="启用账号"><ElSwitch v-model="form.enabled" /></ElFormItem>
      </ElForm>
      <template #footer
        ><ElButton @click="visible = false">取消</ElButton
        ><ElButton type="primary" :loading="saving" @click="save">保存</ElButton></template
      >
    </ElDialog>
    <AccountAccess ref="accessDialog" />
  </section>
</template>
<script setup lang="ts">
  import { identityApi, type UserRecord, type UserSave, type Choice } from '@/api/identity'
  import { useUserStore } from '@/store/modules/user'
  import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
  defineOptions({ name: 'User' })
  import AccountAccess from './AccountAccess.vue'
  const user = useUserStore()
  const admin = user.info.roles?.includes('admin')
  const engineer = user.info.roles?.includes('engineer')
  const accessDialog = ref<InstanceType<typeof AccountAccess>>()
  function authorize(row:UserRecord){ accessDialog.value?.open(row) }
  const records = ref<UserRecord[]>([])
  const options = ref<Choice[]>([])
  const query = reactive({ search: '', current: 1, size: 20 })
  const total = ref(0)
  const loading = ref(false)
  const saving = ref(false)
  const visible = ref(false)
  const editingId = ref('')
  const formRef = ref<FormInstance>()
  const form = reactive<UserSave>({
    username: '',
    display_name: '',
    enabled: true,
    roles: [],
    password: ''
  })
  const rules = computed<FormRules>(() => ({
    username: [{ required: true, message: '请输入账号', trigger: 'blur' }],
    display_name: [{ required: true, message: '请输入姓名', trigger: 'blur' }],
    password: [
      {
        validator: (_rule, value, callback) => {
          if ((!editingId.value && !value) || (value && (value.length < 12 || value.length > 256)))
            callback(new Error('密码长度应为 12 至 256 位'))
          else callback()
        },
        trigger: 'blur'
      }
    ]
  }))
  const roleName = (id: string) => options.value.find((role) => role.id === id)?.name || id
  async function reload() {
    loading.value = true
    try {
      const data = await identityApi.users(query)
      records.value = data.records
      total.value = data.total
    } catch {
      /* 请求组件统一显示错误。 */
    } finally {
      loading.value = false
    }
  }
  function search() {
    query.current = 1
    void reload()
  }
  function selectRoles(values:string[]) {
    const last = values[values.length-1]
    const primary = ['admin','engineer','technician']
    form.roles = primary.includes(last) ? [last] : values.filter(id=>!primary.includes(id))
  }
  function edit(row?: UserRecord) {
    editingId.value = row?.id || ''
    Object.assign(form, {
      username: row?.username || '',
      display_name: row?.display_name || '',
      enabled: row ? Boolean(row.enabled) : true,
      roles: [...(row?.roles || (admin || engineer ? ['technician'] : []))],
      password: ''
    })
    visible.value = true
    nextTick(() => formRef.value?.clearValidate())
  }
  async function save() {
    if (!(await formRef.value?.validate().catch(() => false))) return
    saving.value = true
    try {
      const data = { ...form, roles: [...form.roles], password: form.password || undefined }
      if (editingId.value) await identityApi.updateUser(editingId.value, data)
      else await identityApi.createUser(data)
      visible.value = false
      ElMessage.success('用户已保存')
      await reload()
    } catch {
      /* 保留表单以便修正。 */
    } finally {
      saving.value = false
    }
  }
  async function remove(row: UserRecord) {
    try {
      await ElMessageBox.confirm(
        `确认删除账号“${row.username}”？该账号将无法登录，历史业务记录保留。`,
        '删除用户',
        { type: 'warning' }
      )
      await identityApi.deleteUser(row.id)
      ElMessage.success('用户已删除')
      await reload()
    } catch {
      /* 取消删除或接口错误均保留列表。 */
    }
  }
  onMounted(async () => {
    try {
      options.value = await identityApi.roleOptions()
    } catch {
      /* 页面仍可显示用户列表。 */
    }
    await reload()
  })
</script>
