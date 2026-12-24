<template>
  <ElDialog v-model="visible" :title="'账号权限 · '+name" width="min(760px,95vw)" destroy-on-close>
    <p>{{ tech ? '技术员仅可使用工作台。' : '路由和按钮以当前角色可用范围为上限。' }}取消勾选可限制操作，保存后该账号需重新登录。</p>
    <h3>路由权限</h3>
    <ElCheckbox checked disabled>工作台</ElCheckbox>
    <ElCheckbox v-for="r in routes" :key="r.id" :model-value="!blocked.has(r.id)" @change="toggle(r.id,!!$event)">{{r.name}}</ElCheckbox>
    <h3>组件按钮权限</h3>
    <ElInput v-model="query" placeholder="搜索组件或操作" clearable />
    <ElCollapse class="groups">
      <ElCollapseItem v-for="g in groups" :key="g.key" :title="g.title+' · '+g.items.filter(([id])=>!blocked.has(id)).length+'/'+g.items.length">
        <ElCheckbox v-for="[id,label] in g.items" :key="id" :model-value="!blocked.has(id)" @change="toggle(id,!!$event)">{{label}}</ElCheckbox>
      </ElCollapseItem>
    </ElCollapse>
    <template #footer>
      <ElButton @click="blocked.clear()">恢复角色默认</ElButton>
      <ElButton @click="visible=false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="save">保存权限</ElButton>
    </template>
  </ElDialog>
</template>
<script setup lang="ts">
import {identityApi,type Choice,type UserRecord} from '@/api/identity'
import {ElMessage} from 'element-plus'
declare const __BUTTONS__:Record<string,Record<string,string>>
const visible=ref(false),saving=ref(false),tech=ref(false),query=ref(''),name=ref(''),uid=ref('')
const routes=ref<Choice[]>([]),blocked=ref(new Set<string>())
const work:Record<string,string>={PhotoInspection:'工作台 · 拍照检测',QuickPhotoInspection:'工作台 · 快捷检测',PhotoInferenceLog:'工作台 · 检测记录',RecipeRunPanel:'工作台 · 配方',InspectionUpload:'工作台 · 扫码上传',InspectionScopeControl:'工作台 · 检测范围'}
const titles:Record<string,string>={...work,user:'用户管理',role:'角色管理',menu:'菜单管理',Training:'模型训练',BarcodeTrace:'条码追溯查询',ModelHub:'模型中心',Annotation:'数据标注',Dataset:'数据集管理',VisualDebug:'视觉调试',Monitor:'实时监控',Plans:'视觉方案',Workcells:'工位联动与复核',AgentProviderSettings:'AI 设置',RecipeManager:'配方管理'}
const groups=computed(()=>Object.entries(__BUTTONS__).filter(([key])=>key!=='AccountAccess' && (!tech.value || work[key])).map(([key,buttons])=>{
  const title=titles[key]||key
  const items=Object.entries(buttons).filter(([id,label])=>(title+label).includes(query.value.trim()) && !(tech.value && ['btn:config','btn:settings'].includes(id)))
  return {key,title,items}
}).filter(g=>g.items.length))
function toggle(key:string,allow:boolean){if(allow) blocked.value.delete(key);else blocked.value.add(key)}
async function open(row:UserRecord){
 const data=await identityApi.access(row.id)
 uid.value=row.id
 name.value=row.display_name
 tech.value=data.roles.includes('technician')
 routes.value=data.routes
 blocked.value=new Set(data.restrictions)
 query.value=''
 visible.value=true
}
async function save(){
 saving.value=true
 try{
   await identityApi.saveAccess(uid.value,[...blocked.value])
   visible.value=false
   ElMessage.success('权限已保存')
 }finally{saving.value=false}
}
defineExpose({open})
</script>
<style scoped>
.groups{max-height:40vh;overflow:auto;margin-top:12px}
h3{margin:16px 0 8px}
</style>
