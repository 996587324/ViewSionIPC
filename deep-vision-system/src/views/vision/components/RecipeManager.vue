<template>
  <section class="recipe-manager">
    <div class="manager-bar"
      ><div><h2>检测配方</h2><p>绑定模型、检测区域与数量规则。发布后在工作台选择配方检测。</p></div>
      <div class="transfer-actions"
        ><ElButton @click="load">刷新</ElButton
        ><ElButton v-if="isAdmin" :disabled="transferring" @click="packageInput.click()"
          >导入配方包</ElButton
        ><ElButton v-if="isAdmin" type="primary" :disabled="loading || saving" @click="create"
          >新建配方</ElButton
        ></div
      ></div
    >
    <ElAlert v-if="error" :title="error" type="error" :closable="false" />
    <input ref="packageInput" type="file" hidden accept=".zip" @change="selectPackage" />
    <ElDialog
      v-model="importOpen"
      title="导入模型与配方"
      width="min(500px,94vw)"
      :close-on-click-modal="false"
    >
      <template v-if="incoming">
        <p>{{ incoming.recipe.name }} / v{{ incoming.recipe.version }}</p>
        <p>模型 {{ incoming.model_name }} · {{ incoming.model_format.toUpperCase() }}</p>
        <p>{{ boardLabel(incoming.recipe.board) }}</p>
        <ElForm label-position="top">
          <ElFormItem label="现场版本号">
            <ElInput v-model.trim="importVersion" maxlength="50" :disabled="transferring" />
          </ElFormItem>
        </ElForm>
        <p>导入后生成草稿。同名同版本已存在时，请改用新版本号。发布需要 ONNX 模型。</p>
        <ElCheckbox v-model="trusted">已确认文件来自可信的训练电脑</ElCheckbox>
      </template>
      <template #footer>
        <ElButton :disabled="transferring" @click="importOpen = false">取消</ElButton>
        <ElButton
          type="primary"
          :loading="transferring"
          :disabled="!trusted || !importVersion"
          @click="installPackage"
          >确认导入</ElButton
        >
      </template>
    </ElDialog>
    <ElTable :data="items" v-loading="loading" empty-text="暂无配方，请先新建并上传参考图片">
      <ElTableColumn prop="name" label="配方" min-width="150" />
      <ElTableColumn prop="version" label="版本" width="95" />
      <ElTableColumn label="板型 / 装配 / 工序" min-width="210"
        ><template #default="{ row }">{{ boardLabel(row.board) }}</template></ElTableColumn
      >
      <ElTableColumn label="检测场景" width="130"
        ><template #default="{ row }">{{
          scenes[row.settings.inspection_scene || 'legacy']
        }}</template></ElTableColumn
      >
      <ElTableColumn prop="model.name" label="绑定模型" min-width="170" />
      <ElTableColumn label="推理方式" width="120"
        ><template #default="{ row }">{{
          row.settings.inference_mode === 'crop' ? `${row.settings.crops.length} 个 ROI` : '整图'
        }}</template></ElTableColumn
      >
      <ElTableColumn label="状态" width="95"
        ><template #default="{ row }">{{ states[row.state] }}</template></ElTableColumn
      >
      <ElTableColumn label="操作" min-width="355"
        ><template #default="{ row }">
          <ElButton link @click="edit(row)">{{
            row.state === 'draft' && isAdmin ? '编辑' : '查看'
          }}</ElButton>
          <ElButton v-if="isAdmin" link @click="edit(row, true, true)">复制为其他板型</ElButton>
          <ElButton
            v-if="isAdmin"
            link
            type="primary"
            :disabled="transferring"
            @click="exportPackage(row)"
            >导出配方包</ElButton
          >
          <ElButton v-if="isAdmin && row.state !== 'draft'" link @click="edit(row, true)"
            >另存新版本</ElButton
          >
          <ElButton
            v-if="canPublish && row.state === 'draft'"
            link
            type="primary"
            @click="publish(row)"
            >发布</ElButton
          >
          <ElButton
            v-if="canPublish && row.state === 'published'"
            link
            type="danger"
            @click="stop(row)"
            >停用</ElButton
          >
        </template></ElTableColumn
      >
    </ElTable>
    <ElDialog
      v-model="open"
      :title="readOnly ? '查看配方' : '编辑检测配方'"
      width="min(1100px, 97vw)"
      :close-on-click-modal="false"
    >
      <ElAlert
        title="ROI 裁剪推理逐区识别。整图推理识别一次，端子组区域继续用于判定数量和顺序。"
        type="info"
        :closable="false"
      />
      <ElForm label-position="top" :disabled="readOnly || saving" class="recipe-form">
        <div class="form-grid">
          <ElFormItem label="配方名称"><ElInput v-model="draft.name" maxlength="100" /></ElFormItem>
          <ElFormItem label="版本"
            ><ElInput v-model="draft.version" placeholder="例如 1.0.0"
          /></ElFormItem>
          <ElFormItem label="产品"><ElInput v-model="draft.product" /></ElFormItem>
          <ElFormItem label="工位"><ElInput v-model="draft.station" /></ElFormItem>
        </div>
        <div class="form-grid">
          <ElFormItem label="板型编号"
            ><ElInput v-model="draft.board.code" maxlength="100" placeholder="例如 PCB-A01"
          /></ElFormItem>
          <ElFormItem label="装配版本"
            ><ElInput v-model="draft.board.revision" maxlength="100" placeholder="例如 A1"
          /></ElFormItem>
          <ElFormItem label="检测工序"
            ><ElInput
              v-model="draft.board.operation"
              maxlength="100"
              placeholder="例如 正面线路检查"
          /></ElFormItem>
        </div>
        <ElAlert
          v-if="draft.board.code"
          title="工作台按板型、装配版本与工序筛选配方，选好后直接检测。更换板型须重新上传参考图并配置区域。"
          type="info"
          :closable="false"
        />
        <ElFormItem label="参考图片 / 整板 AI 复核标准图"
          ><div class="reference-upload">
            <input
              ref="referenceInput"
              type="file"
              accept="image/*"
              hidden
              aria-label="配方参考图片文件"
              :disabled="readOnly || saving"
              @change="upload"
            />
            <ElButton
              class="reference-upload-button"
              type="primary"
              size="large"
              :icon="UploadFilled"
              :loading="uploading"
              :disabled="readOnly || saving"
              @click="referenceInput?.click()"
            >
              {{
                uploading ? '正在上传参考图片…' : referenceImage ? '更换参考图片' : '上传参考图片'
              }}
            </ElButton>
            <div class="reference-upload-status" role="status">
              <span
                >上限 {{ imagePolicy.max_pixels / 10000 }} 万像素 /
                {{ imagePolicy.max_bytes / 1024 ** 2 }} MiB，单边
                {{ imagePolicy.max_side }} 像素</span
              >
              <span v-if="referenceInfo">{{ referenceInfo }}</span>
              <strong>{{
                referenceImage
                  ? referenceName || '已上传参考图片'
                  : '请先上传一张清晰的产品参考图片'
              }}</strong>
              <span v-if="referenceImage"
                >已上传 · {{ draft.settings.image_width }} ×
                {{ draft.settings.image_height }} 像素</span
              >
              <span>{{
                referenceImage
                  ? '更换图片后按比例保留区域，请核对拍摄范围与位置。'
                  : '上传后，即可在图片上框选端子组区域。'
              }}</span>
              <span>整板 AI 复核会用这张图对照候选。请上传线号清晰、接线正确的照片。</span>
            </div>
          </div>
        </ElFormItem>
        <ElFormItem label="绑定模型（草稿可用 PT 测试，发布必须为 ONNX）">
          <ElSelect
            v-model="draft.settings.model_ref"
            filterable
            placeholder="选择具体模型版本"
            @change="modelChanged"
          >
            <ElOption
              v-for="model in models"
              :key="model.ref"
              :value="model.ref"
              :label="`${model.name} · ${model.format}`"
            />
          </ElSelect>
        </ElFormItem>
        <div class="form-grid">
          <ElFormItem label="推理方式"
            ><ElSelect v-model="draft.settings.inference_mode"
              ><ElOption label="ROI 裁剪推理" value="crop" /><ElOption
                label="整图推理"
                value="whole" /></ElSelect
          ></ElFormItem>
          <ElFormItem label="判定方式"
            ><ElSelect v-model="draft.settings.mode"
              ><ElOption label="仅识别，暂不判定合格" value="model" /><ElOption
                label="按当前场景规则判定"
                value="recipe" /></ElSelect
          ></ElFormItem>
          <ElFormItem label="置信度"
            ><ElInputNumber v-model="draft.settings.confidence" :min="0.01" :max="1" :step="0.05"
          /></ElFormItem>
          <ElFormItem label="IoU 去重阈值"
            ><ElInputNumber v-model="draft.settings.iou" :min="0.01" :max="1" :step="0.05"
          /></ElFormItem>
        </div>
        <ElFormItem label="区域随图片尺寸适配">
          <ElSelect v-model="draft.settings.geometry_mode"
            ><ElOption label="按图片宽高百分比（推荐）" value="relative" /><ElOption
              label="固定像素，要求尺寸一致"
              value="pixel"
          /></ElSelect>
          <p
            >百分比适配分辨率变化；产品位置、拍摄范围或角度变化仍需对齐。检测结果继续输出原图像素。</p
          >
        </ElFormItem>
        <ElFormItem label="标注字体"
          ><ElRadioGroup v-model="draft.settings.label_size"
            ><ElRadioButton value="small">小</ElRadioButton
            ><ElRadioButton value="medium">中</ElRadioButton
            ><ElRadioButton value="large">大</ElRadioButton></ElRadioGroup
          ></ElFormItem
        >

        <InspectionScenarioFields v-model="draft.settings" :labels="labels" />
      </ElForm>
      <fieldset
        class="editor-fieldset"
        :disabled="readOnly || saving"
        :class="{ 'read-only-editor': readOnly || saving }"
      >
        <RecipeGroupEditor
          :image="referenceImage"
          :width="draft.settings.image_width"
          :height="draft.settings.image_height"
          v-model:crops="draft.settings.crops"
          v-model:regions="draft.settings.regions"
          :labels="labels"
          :allow-rules="draft.settings.inspection_scene !== 'defect'"
          :rule-title="
            ['assembly', 'mixed'].includes(draft.settings.inspection_scene)
              ? '必须出现 / 数量'
              : '判定区域'
          "
          :text-enabled="draft.settings.text_verification?.enabled"
          :alignment-enabled="draft.settings.alignment?.enabled"
          :whole-frame="draft.settings.inference_mode === 'whole'"
          :min-expected="['assembly', 'mixed'].includes(draft.settings.inspection_scene) ? 1 : 0"
        />
      </fieldset>
      <ImageEnhancementFields
        v-model="draft.settings.image_enhancement"
        :disabled="readOnly || saving"
      />
      <RecipeVerificationOptions
        v-model="draft.settings"
        :image="referenceImage"
        :disabled="readOnly || saving"
      />
      <ElFormItem label="说明"
        ><ElInput v-model="draft.note" type="textarea" :disabled="readOnly || saving"
      /></ElFormItem>
      <ElAlert v-if="editorError" :title="editorError" type="error" :closable="false" />
      <template #footer
        ><ElButton @click="open = false">关闭</ElButton>
        <ElButton v-if="!readOnly" type="primary" :loading="saving" @click="save"
          >保存草稿</ElButton
        >
      </template>
    </ElDialog>
  </section>
</template>

<script setup>
  import { onMounted, ref } from 'vue'
  import { saveAs } from 'file-saver'
  import { resizeGeometry } from '../utils/relativeGeometry.mjs'
  import { emptyBoard, boardLabel } from '../utils/boardProfiles.mjs'
  import { ElMessage, ElMessageBox } from 'element-plus'
  import { UploadFilled } from '@element-plus/icons-vue'
  import api, { resourceUrl } from '../utils/api'
  import { defaultSettings } from '../utils/visualWorkspace.mjs'
  import { useAccess } from '../composables/useAccess'
  import RecipeGroupEditor from './RecipeGroupEditor.vue'
  import RecipeVerificationOptions from './RecipeVerificationOptions.vue'
  import ImageEnhancementFields from './ImageEnhancementFields.vue'
  import InspectionScenarioFields from './InspectionScenarioFields.vue'
  import { defaultImagePolicy, inspectImageFile } from '../utils/imageUpload.mjs'
  const { isAdmin, canPublish } = useAccess()
  const transferring = ref(false)
  const packageInput = ref()
  const importOpen = ref(false)
  const incoming = ref(null)
  const importVersion = ref('')
  const trusted = ref(false)
  let selectedPackage
  async function exportPackage(row) {
    transferring.value = true
    try {
      const blob = await api.get('/visual-debug/recipes/' + row.id + '/package', {
        responseType: 'blob',
        timeout: 180000,
        suppressErrorMessage: true
      })
      saveAs(blob, row.name + '_v' + row.version + '_' + row.model.format + '.zip')
    } catch (cause) {
      const data = cause.response?.data
      const detail =
        data instanceof Blob
          ? await data
              .text()
              .then(JSON.parse)
              .catch(() => null)
          : data
      ElMessage.error(detail?.detail || '配方导出失败，请检查模型和参考图')
    } finally {
      transferring.value = false
    }
  }
  async function selectPackage(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    transferring.value = true
    try {
      const { default: JSZip } = await import('jszip')
      const zip = await JSZip.loadAsync(file)
      const manifest = JSON.parse(await zip.file('manifest.json').async('string'))
      if (
        manifest.format !== 'vision-recipe-package-v1' ||
        !manifest.recipe?.name ||
        !['pt', 'onnx'].includes(manifest.model_format)
      )
        throw new Error()
      selectedPackage = file
      incoming.value = manifest
      importVersion.value = manifest.recipe.version
      trusted.value = false
      importOpen.value = true
    } catch {
      ElMessage.error('请选择从检测配方导出的 ZIP 文件')
    } finally {
      transferring.value = false
    }
  }
  async function installPackage() {
    const form = new FormData()
    form.append('file', selectedPackage)
    form.append('version', importVersion.value)
    form.append('trusted', String(trusted.value))
    transferring.value = true
    try {
      await api.post('/visual-debug/recipes/import-package', form, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: 180000
      })
      importOpen.value = false
      selectedPackage = null
      ElMessage.success('已导入模型与配方草稿，请在工作台试跑')
      await load()
    } catch {
      // 接口已显示具体原因，保留文件和版本号供修改后重试。
    } finally {
      transferring.value = false
    }
  }
  const imagePolicy = ref({ ...defaultImagePolicy }),
    referenceInfo = ref('')
  const scenes = {
    assembly: '正常装配检查',
    defect: '缺陷检查',
    mixed: '混合检查',
    legacy: '原有规则'
  }
  const items = ref([]),
    models = ref([]),
    labels = ref([]),
    loading = ref(false),
    saving = ref(false)
  const open = ref(false),
    readOnly = ref(false),
    error = ref(''),
    editorError = ref(''),
    identity = ref(''),
    referenceImage = ref('')
  const referenceInput = ref(null),
    referenceName = ref(''),
    uploading = ref(false)
  const fresh = () => ({
    name: '',
    board: emptyBoard(),
    product: '',
    station: '',
    version: '1.0.0',
    note: '',
    revision: 0,
    reference_frame_id: '',
    base_id: '',
    settings: {
      ...defaultSettings(),
      inspection_scene: 'assembly',
      allowed_labels: [],
      other_label_policy: 'review',
      mode: 'recipe',
      inference_mode: 'crop',
      crops: [],
      label_size: 'large',
      confidence: 0.35
    }
  })
  const draft = ref(fresh()),
    states = { draft: '草稿', published: '已发布', stopped: '已停用' }
  async function load() {
    loading.value = true
    error.value = ''
    try {
      ;[items.value, models.value, imagePolicy.value] = await Promise.all([
        api.get('/visual-debug/recipes'),
        api.get('/visual-debug/models'),
        api.get('/visual-debug/image-policy')
      ])
    } catch {
      error.value = '配方加载失败，请重试'
    } finally {
      loading.value = false
    }
  }
  function create() {
    if (loading.value || saving.value) return
    identity.value = ''
    readOnly.value = false
    draft.value = fresh()
    referenceImage.value = ''
    referenceName.value = ''
    referenceInfo.value = ''
    labels.value = []
    editorError.value = ''
    open.value = true
  }
  async function edit(row, copy = false, anotherBoard = false) {
    if (loading.value || saving.value) return
    identity.value = copy ? '' : row.id
    readOnly.value = !isAdmin || (row.state !== 'draft' && !copy)
    draft.value = {
      copy_for_board: anotherBoard,
      name: anotherBoard ? `${row.name}_副本` : row.name,
      board: { ...emptyBoard(), ...row.board },
      product: row.product,
      station: row.station,
      version: anotherBoard ? '1.0.0' : copy ? `${row.version}.1` : row.version,
      note: row.note || '',
      revision: copy ? 0 : row.revision,
      reference_frame_id: '',
      base_id: copy ? row.id : '',
      settings: { ...defaultSettings(), ...JSON.parse(JSON.stringify(row.settings)) }
    }
    referenceImage.value = row.has_reference
      ? resourceUrl(`/api/visual-debug/recipes/${row.id}/reference`)
      : ''
    referenceName.value = ''
    referenceInfo.value = ''
    editorError.value = ''
    labels.value = [...new Set(row.settings.regions.map((r) => r.label))]
    open.value = true
    if (anotherBoard) {
      draft.value.board = emptyBoard()
      draft.value.product = ''
      referenceImage.value = ''
      draft.value.settings.alignment = defaultSettings().alignment
      editorError.value =
        '已复制模型、场景和区域模板。请填写新板型并上传对应参考图片；百分比模式会换算区域模板供调整，定位基准须重设。'
    }
    await modelChanged(false)
  }
  async function modelChanged(clearRules = true) {
    if (clearRules) {
      draft.value.settings.regions = []
      draft.value.settings.defect_labels = []
      draft.value.settings.allowed_labels = []
    }
    try {
      const result = await api.get('/visual-debug/model-labels', {
        params: { model_ref: draft.value.settings.model_ref }
      })
      labels.value = result.labels
    } catch {
      editorError.value = '模型无法加载，请重新选择可用版本'
    }
  }
  async function upload(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file || readOnly.value || saving.value) return
    saving.value = true
    uploading.value = true
    editorError.value = ''
    try {
      imagePolicy.value = await api.get('/visual-debug/image-policy')
      const info = await inspectImageFile(file, imagePolicy.value)
      referenceInfo.value = `${file.name} · ${info.width ? `${info.width}×${info.height}（${(info.width * info.height) / 10000} 万像素） · ` : ''}${(file.size / 1024 ** 2).toFixed(1)} MiB`
      const body = new FormData()
      body.append('file', file)
      const frame = await api.post('/visual-debug/frames', body, {
        headers: { 'Content-Type': 'multipart/form-data' }
      })
      const keepGeometry =
        draft.value.settings.geometry_mode === 'relative' &&
        draft.value.settings.image_width > 0 &&
        draft.value.settings.image_height > 0
      const keepTemplate =
        draft.value.copy_for_board &&
        frame.width === draft.value.settings.image_width &&
        frame.height === draft.value.settings.image_height
      if (keepGeometry)
        draft.value.settings = resizeGeometry(draft.value.settings, frame.width, frame.height)
      draft.value.reference_frame_id = frame.id
      draft.value.settings.image_width = frame.width
      draft.value.settings.image_height = frame.height
      if (!keepGeometry && !keepTemplate) {
        draft.value.settings.crops = []
        draft.value.settings.regions = []
        draft.value.settings.alignment = defaultSettings().alignment
      } else if (draft.value.settings.crops.length || draft.value.settings.regions.length) {
        ElMessage.warning(
          '已保留并按当前图片比例换算区域，请核对位置、类别、数量及定位基准，再保存草稿'
        )
      }
      referenceImage.value = resourceUrl(`/api/visual-debug/frames/${frame.id}/preview`)
      referenceName.value = file.name
    } catch (cause) {
      editorError.value = cause.response?.data?.detail || '参考图片上传失败'
    } finally {
      uploading.value = false
      saving.value = false
    }
  }
  async function save() {
    if (saving.value) return
    saving.value = true
    editorError.value = ''
    try {
      if (identity.value) await api.put(`/visual-debug/recipes/${identity.value}`, draft.value)
      else await api.post('/visual-debug/recipes', draft.value)
      open.value = false
      ElMessage.success('配方草稿已保存，可发布后在工作台使用')
      await load()
    } catch (cause) {
      editorError.value =
        typeof cause.response?.data?.detail === 'string'
          ? cause.response.data.detail
          : cause.message || '保存失败，请检查名称、版本、模型和区域配置'
    } finally {
      saving.value = false
    }
  }
  async function publish(row) {
    try {
      await ElMessageBox.confirm(
        `发布 ${row.name} / v${row.version}？发布后修改需要另存新版本。`,
        '发布配方'
      )
      await api.post(`/visual-debug/recipes/${row.id}/publish`)
      await load()
    } catch {
      /* 取消和请求错误由对应入口显示。 */
    }
  }
  async function stop(row) {
    try {
      await ElMessageBox.confirm(`停用 ${row.name} 后将无法继续检测，确认停用？`, '停用配方', {
        type: 'warning'
      })
      await api.post(`/visual-debug/recipes/${row.id}/stop`)
      await load()
    } catch {
      /* 同上。 */
    }
  }
  onMounted(load)
</script>

<style scoped>
  .reference-upload {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 14px;
    width: 100%;
    padding: 18px;
    border: 1px dashed var(--el-color-primary-light-5);
    border-radius: 12px;
    background: var(--el-color-primary-light-9);
  }
  .reference-upload-button {
    min-height: 48px;
    padding: 0 24px;
    font-size: 16px;
    font-weight: 600;
  }
  .reference-upload-status {
    display: grid;
    gap: 4px;
    min-width: 0;
    flex: 1 1 220px;
    line-height: 1.6;
  }
  .reference-upload-status strong {
    overflow-wrap: anywhere;
  }
  .reference-upload-status span {
    color: var(--el-text-color-secondary);
    font-size: 13px;
  }
  @media (max-width: 600px) {
    .reference-upload-button {
      width: 100%;
    }
  }
  .editor-fieldset {
    border: 0;
    padding: 0;
    min-width: 0;
  }
  .recipe-manager {
    margin-bottom: 24px;
    padding: 20px;
    border: 1px solid var(--el-border-color-light);
    border-radius: 12px;
    background: var(--el-bg-color);
  }
  .transfer-actions {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
  }
  .transfer-actions .el-button {
    margin-left: 0;
  }
  .manager-bar {
    display: flex;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
    margin-bottom: 16px;
  }
  .manager-bar h2 {
    font-size: 22px;
    margin-bottom: 6px;
  }
  .manager-bar p {
    color: var(--el-text-color-secondary);
  }
  .recipe-form {
    margin-top: 18px;
  }
  .form-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 12px;
  }
  .read-only-editor {
    pointer-events: none;
    opacity: 0.8;
  }
</style>
