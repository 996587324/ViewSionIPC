import { parse } from 'vue/compiler-sfc'
import { readFileSync, readdirSync } from 'node:fs'
import { resolve } from 'node:path'
import { createHash } from 'node:crypto'
import type { Plugin } from 'vite'

// 相同组件内复用同一处理函数的按钮共享权限，动态标题变化不改变编号。
const actions: Record<string,string> = {
  'RecipeManager.save':'recipeSave','RecipeManager.publish':'recipePublish','RecipeManager.stop':'recipeStop',
  'AgentProviderSettings.save':'provider','ModelHub.showUploadModal = true':'modelUpload',
  'Workcells.rotate':'rotate','Workcells.deleteDevice':'deleteDevice','Workcells.toggle':'toggle',
  'Workcells.withdrawRelease':'withdraw','Workcells.deleteRelease':'deleteRelease',
  'Workcells.freezeDataset':'freeze','Workcells.assignRelease':'assign',
  'VisualDebug.saveWorkspace':'workspace','VisualDebug.compareEnhancement':'compare',
  'role.save':'roleSave','role.remove':'roleDelete','menu.save':'menuSave',
  'InspectionUpload.settings':'settings',
  'PhotoInspection.predict':'detect','QuickPhotoInspection.shoot':'detect',
  'InspectionUpload.submit':'bind','InspectionUpload.history':'history','InspectionUpload.save':'config',
  'Training.startTraining':'train','Training.stopTask':'stop','Training.togglePause':'pause',
  'ModelHub.runExport':'export','ModelHub.confirmDelete':'modelDelete','Dataset.deleteDataset':'datasetDelete',
  'BarcodeTrace.search':'trace','user.edit()':'userCreate','user.edit':'userEdit','user.remove':'userDelete',
  'user.authorize':'grant'
}
export function buttonAccess(): Plugin {
  const root = resolve('src/views')
  const catalog: Record<string,Record<string,string>> = {}
  function transform(code:string, file:string) {
    const group = file.replace(/\\/g,'/').split('/views/').pop()!.replace('.vue','').replace('/index','').split('/').pop()!
    const edits: [number,string][] = []
    const template = parse(code, {filename:file}).descriptor.template
    if (!template?.ast) return code
    function visit(node:any) {
      if (/^(button|el-button|ElButton)$/.test(node.tag)) {
        const event = node.props.find((p:any)=>p.name==='on' && p.arg?.content==='click')
        const handler = event?.exp?.content.trim() || ''
        const label = node.props.find((p:any)=>p.name==='aria-label'||p.name==='title')?.value?.content ||
          node.children.map((c:any)=>c.type===2?c.content:'').join('').trim() ||
          node.loc.source.match(/['"]([^'"]*[\u4e00-\u9fff][^'"]*)['"]/u)?.[1] || handler || '提交'
        const name = group+'.'+(handler==='edit()'?handler:handler.split('(')[0])
        const key = 'btn:'+(actions[name] || group+':'+createHash('sha256').update(handler||label).digest('hex').slice(0,16))
        ;(catalog[group] ||= {})[key] = label.slice(0,42)
        edits.push([node.loc.start.offset+1+node.tag.length,key])
      }
      for (const child of node.children || []) visit(child)
    }
    visit(template.ast)
    for(const [pos,key] of edits.reverse()) code = code.slice(0,pos)+' v-account-button="\''+key+'\'"'+code.slice(pos)
    return code
  }
  const files = new Set<string>()
  for(const name of readdirSync(root,{recursive:true,encoding:'utf8'})) {
    if(name.endsWith('AccountAccess.vue')) continue
    if(!/^(vision|system)[\\/].+\.vue$/.test(name)) continue
    const file = resolve(root,name)
    files.add(file.replace(/\\/g,'/'))
    transform(readFileSync(file,'utf8'),file)
  }
  return {
    name:'account-buttons', enforce:'pre',
    config:()=>({define:{__BUTTONS__:JSON.stringify(catalog)}}),
    transform(code,id) { if(files.has(id)) return transform(code,id) }
  }
}
