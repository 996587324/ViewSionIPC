import { createRequire } from 'node:module'
import { readFileSync } from 'node:fs'
import assert from 'node:assert/strict'
const require=createRequire(import.meta.url)
const vue=require('vue'), ts=require('typescript'), {parse,compileScript}=require('vue/compiler-sfc')
Object.assign(globalThis,{ref:vue.ref,reactive:vue.reactive,computed:vue.computed,onMounted:()=>{}})
let list=[],fail=false,saved=false
const mocks={grantCatalog:async()=>({applications:[{appCode:'A',displayName:'A'}],menus:[]}),grantTemplates:async()=>{if(fail)throw new Error('模拟接口不可用');return list},applicationRequest:async()=>{saved=true;return {id:'created',version:1}},grantSources:async()=>undefined,emptyApplicationGrant:(appCode)=>({appCode,enabled:false,permissions:[],mcpScopes:[],lineCodes:[],projectCodes:[],deviceCodes:[],sourceKeys:[]})}
globalThis.__grantMocks=mocks;globalThis.__vue={...vue,onMounted:()=>{}}
globalThis.__messages={ElMessage:{success(){},warning(){},error(){}},ElMessageBox:{confirm:async()=>{}}}
async function setup(file,emit=()=>{}){
 const {descriptor}=parse(readFileSync(file,'utf8'));let source=compileScript(descriptor,{id:file}).content
 source=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext}}).outputText
 source=source.replace(/import\s*{([\s\S]*?)}\s*from\s*["']vue["'];?/g,(_,names)=>`const {${names.replace(/\bas\b/g,':')}}=globalThis.__vue;`)
 source=source.replace(/import\s*{([\s\S]*?)}\s*from\s*["']element-plus["'];?/g,(_,names)=>`const {${names}}=globalThis.__messages;`)
 source=source.replace(/import\s*{([\s\S]*?)}\s*from\s*["']vue-router["'];?/g,()=>`const useRoute=()=>({query:{}});`)
 source=source.replace(/import\s*{([\s\S]*?)}\s*from\s*["'][^"']*(?:application-administration|system-applications\/client)["'];?/g,(_,names)=>`const {${names}}=globalThis.__grantMocks;`)
 source=source.replace(/import\s+(\w+)\s+from\s*["'][^"']+\.vue["'];?/g,(_,name)=>`const ${name}={};`)
 const module=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'))
 return module.default.setup({}, {expose(){},emit})
}
const page=await setup('src/views/system-applications/index.vue')
const manager=await setup('src/components/business/application-grants/GrantTemplates.vue',(event,rows)=>{if(event==='changed')page.templatesChanged(rows)})
await manager.load();assert.equal(manager.loadError.value,'');assert.equal(manager.templates.value.length,0);console.log('PASS empty list is separate from load failure')
fail=true;await manager.load();assert.match(manager.loadError.value,/接口不可用/);console.log('PASS failure exposes actionable error')
fail=false;list=[{id:'existing',name:'原模板',version:1,grant:{appCode:'A'}}];await manager.load();assert.equal(page.templates.value[0].id,'existing');console.log('PASS successful refresh synchronizes account authorization list')
manager.name.value='新增模板';list=[...list,{id:'created',name:'新增模板',version:1,grant:{appCode:'A'}}];await manager.save();assert.ok(saved);assert.equal(page.templates.value.length,2);assert.equal(manager.selected.value,'created');console.log('PASS saving template immediately synchronizes parent list')
fail=true;await page.reloadTemplates();assert.match(page.templateError.value,/接口不可用/);fail=false;await page.reloadTemplates();assert.equal(page.templateError.value,'');console.log('PASS retry clears error and preserves readable state')
