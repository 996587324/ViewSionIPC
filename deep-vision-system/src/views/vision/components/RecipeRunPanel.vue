<template>
  <section class="recipe-run-panel">
    <label>板型 / 装配版本 / 检测工序</label>
    <ElSelect
      :model-value="boardKey(boardSelection)"
      :disabled="busy || cameraOpen"
      filterable
      @change="selectBoard"
    >
      <ElOption label="全部配方 / 自由模型测试" value="" />
      <ElOption
        v-for="board in boards"
        :key="boardKey(board)"
        :value="boardKey(board)"
        :label="boardLabel(board)"
      />
    </ElSelect>
    <label>检测方式</label>
    <ElSelect :model-value="recipe?.id || ''" :disabled="busy || cameraOpen" @change="selectRecipe">
      <ElOption
        :label="boardSelection?.code ? '请选择该板型的配方' : '模型测试（自由选择模型）'"
        value=""
      />
      <ElOption
        v-for="item in filteredRecipes"
        :key="item.id"
        :value="item.id"
        :label="`${item.name} / v${item.version}${item.state === 'draft' ? ' · 草稿试跑' : ''}`"
      />
    </ElSelect>
    <p v-if="recipe?.board?.code">{{ boardLabel(recipe.board) }}</p>
    <p v-if="recipe"
      >{{ recipe.model.name }} ·
      {{
        inspectionMode === 'local_group'
          ? `${recipe.settings.crops.filter((c) => c.sequence).length} 个组模板 · 整张照片识别`
          : recipe.settings.inference_mode === 'crop'
            ? `${recipe.settings.crops.length} 个裁剪区域`
            : recipe.settings.crops.length && recipe.settings.mode === 'recipe'
              ? '整图推理 · 按区域判定'
              : '整图推理'
      }}
      · {{ scenes[recipe.settings.inspection_scene || 'legacy'] }} ·
      {{ recipe.settings.mode === 'recipe' ? '按场景规则判定' : '仅识别，不判定合格' }}</p
    >
    <p v-if="loadError" role="alert"
      >{{ loadError }} <ElButton link @click="load">重新加载</ElButton></p
    >
    <div class="font-control"
      ><span>标注字体</span
      ><ElRadioGroup v-model="labelSize" :disabled="busy || continuous" @change="changedModel">
        <ElRadioButton value="small">小</ElRadioButton
        ><ElRadioButton value="medium">中</ElRadioButton
        ><ElRadioButton value="large">大</ElRadioButton>
      </ElRadioGroup></div
    >
    <template v-if="recipe && inspectionMode !== 'local_group'">
      <ElSwitch
        v-model="reviewEveryPhoto"
        :disabled="busy || cameraOpen"
        active-text="每张手动核对区域"
      />
      <p
        >默认拍照后直接按配方检测，百分比区域自动适配图片尺寸。位置或角度变化请使用自动对齐，也可手动调整本张
        ROI。</p
      >
    </template>
    <ElButton
      v-if="recipe && photo && inspectionMode !== 'local_group'"
      :disabled="busy || cameraOpen"
      @click="recipeConfirmOpen = true"
      >{{
        recipe.settings.alignment?.enabled ? '手动确认本次位置（备用）' : '检查 / 调整本次 ROI'
      }}</ElButton
    >
    <ElButton
      v-if="recipe?.settings.alignment?.enabled && photo && inspectionMode !== 'local_group'"
      :disabled="busy || cameraOpen"
      @click="retryAutomatic"
      >重新自动对齐检测</ElButton
    >
    <p v-if="recipe?.settings.alignment?.enabled && inspectionMode !== 'local_group'"
      >已启用铭牌与辅助定位，拍照后自动对齐；失败时重拍，或明确选择手动确认。</p
    >
    <ElDialog
      v-model="recipeConfirmOpen"
      title="确认当前照片的检测区域"
      width="min(1000px, 96vw)"
      append-to-body
      :close-on-click-modal="false"
    >
      <ElAlert
        title="手机拍摄的位置、角度可能变化。请核对所有区域；坐标调整仅用于本次照片，不修改已发布配方，也不代表已自动完成对齐。"
        type="info"
        :closable="false"
      />
      <ElButton class="mt-3" @click="scaleToPhoto">按宽高比例换算参考坐标</ElButton>
      <p
        >{{
          recipe?.settings.geometry_mode !== 'pixel'
            ? '已按当前图片宽高百分比换算初始区域。'
            : '当前为固定像素模式，可手动换算。'
        }}比例换算不能修正旋转、位置偏移或透视，请在下方确认。</p
      >
      <ElAlert
        v-if="aspectChanged"
        title="当前图片宽高比与参考图不同。百分比换算不代表拍摄范围一致，请仔细核对区域；有位置或角度变化时建议使用自动对齐。"
        type="warning"
        :closable="false"
      />
      <RecipeGroupEditor
        v-if="photo && recipe"
        :image="preview"
        :width="photo.width"
        :height="photo.height"
        v-model:crops="draftCrops"
        v-model:regions="draftRegions"
        :labels="recipeLabels"
        :text-enabled="recipe.settings.text_verification?.enabled"
        :alignment-enabled="recipe.settings.alignment?.enabled"
        :whole-frame="recipe.settings.inference_mode === 'whole'"
        lock-rules
      />
      <p v-if="confirmError" role="alert" class="confirm-error">{{ confirmError }}</p>
      <template #footer
        ><ElButton @click="recipeConfirmOpen = false">取消</ElButton
        ><ElButton type="primary" @click="confirm">确认区域并检测</ElButton></template
      >
    </ElDialog>
  </section>
</template>

<script setup>
  import { computed, onMounted, ref, watch } from 'vue'
  import api from '../utils/api'
  import RecipeGroupEditor from './RecipeGroupEditor.vue'
  import { useAccess } from '../composables/useAccess'
  import { resizeGeometry } from '../utils/relativeGeometry.mjs'
  import { boardKey, boardLabel, boardOptions } from '../utils/boardProfiles.mjs'
  const props = defineProps({
    controller: { type: Object, required: true },
    accountKey: { type: String, default: 'current' }
  })
  const {
    recipe,
    inspectionMode,
    boardSelection,
    reviewEveryPhoto,
    cropOverrides,
    recipeConfirmOpen,
    labelSize,
    modelRef,
    photo,
    preview,
    busy,
    continuous,
    cameraOpen,
    changedModel,
    predict,
    cancel
  } = props.controller
  const { isAdmin } = useAccess()
  const scenes = {
    assembly: '正常装配检查',
    defect: '缺陷检查',
    mixed: '混合检查',
    legacy: '原有规则'
  }
  const recipes = ref([]),
    loadError = ref(''),
    draftCrops = ref([]),
    draftRegions = ref([]),
    confirmError = ref('')
  const clone = (value) => JSON.parse(JSON.stringify(value))
  const aspectChanged = computed(
    () =>
      photo.value &&
      recipe.value &&
      recipe.value.settings.image_height > 0 &&
      Math.abs(
        photo.value.width /
          photo.value.height /
          (recipe.value.settings.image_width / recipe.value.settings.image_height) -
          1
      ) > 0.01
  )
  const recipeLabels = computed(() => [
    ...new Set([
      ...(recipe.value?.settings.regions.map((r) => r.label) || []),
      ...(recipe.value?.settings.crops.flatMap(
        (c) => c.sequence?.items.map((i) => i.label) || []
      ) || [])
    ])
  ])
  const boards = computed(() => boardOptions(recipes.value))
  const filteredRecipes = computed(() =>
    recipes.value.filter(
      (item) =>
        !boardKey(boardSelection.value) || boardKey(item.board) === boardKey(boardSelection.value)
    )
  )
  function selectBoard(key) {
    selectRecipe('')
    boardSelection.value = boards.value.find((board) => boardKey(board) === key) || null
    if (key) modelRef.value = ''
  }
  const preferenceKey = `vision:recipe-selection:${props.accountKey}`
  async function load() {
    loadError.value = ''
    try {
      const rows = await api.get('/visual-debug/recipes')
      recipes.value = rows.filter(
        (item) => item.state === 'published' || (isAdmin && item.state === 'draft')
      )
      let remembered = ''
      try {
        remembered = localStorage.getItem(preferenceKey) || ''
      } catch {
        /* 隐私模式下仍可手动选择。 */
      }
      if (!recipe.value && remembered && recipes.value.some((item) => item.id === remembered))
        selectRecipe(remembered)
    } catch {
      loadError.value = '配方列表加载失败，仍可使用模型测试。'
    }
  }
  function selectRecipe(id) {
    cancel()
    changedModel()
    cropOverrides.value = null
    recipe.value = recipes.value.find((item) => item.id === id) || null
    boardSelection.value = recipe.value?.board || null
    if (recipe.value) {
      modelRef.value = recipe.value.settings.model_ref
      labelSize.value = recipe.value.settings.label_size || 'large'
    }
    try {
      if (id) localStorage.setItem(preferenceKey, id)
      else localStorage.removeItem(preferenceKey)
    } catch {
      /* 不影响检测。 */
    }
  }
  watch(recipeConfirmOpen, (open) => {
    if (!open || !recipe.value) return
    confirmError.value = ''
    try {
      const settings =
        cropOverrides.value ||
        resizeGeometry(recipe.value.settings, photo.value.width, photo.value.height)
      draftCrops.value = clone(settings.crops)
      draftRegions.value = clone(settings.regions)
    } catch (cause) {
      confirmError.value = cause.message
      draftCrops.value = []
      draftRegions.value = []
    }
  })
  function scaleToPhoto() {
    if (!recipe.value || !photo.value) return
    try {
      const settings = resizeGeometry(
        recipe.value.settings,
        photo.value.width,
        photo.value.height,
        true
      )
      draftCrops.value = clone(settings.crops)
      draftRegions.value = clone(settings.regions)
      confirmError.value = ''
    } catch (cause) {
      confirmError.value = cause.message
    }
  }
  function confirm() {
    const boxes = [...draftCrops.value, ...draftRegions.value]
    if (recipe.value.settings.inference_mode === 'crop' && !draftCrops.value.length) {
      confirmError.value = '至少保留一个裁剪区域'
      return
    }
    if (
      boxes.some(
        (b) =>
          !b.name.trim() ||
          b.width < 1 ||
          b.height < 1 ||
          b.x < 0 ||
          b.y < 0 ||
          b.x + b.width > photo.value.width ||
          b.y + b.height > photo.value.height
      )
    ) {
      confirmError.value = '存在无效或越界区域，请调整后再确认'
      return
    }
    cropOverrides.value = {
      crops: clone(draftCrops.value),
      regions: clone(draftRegions.value),
      image_width: photo.value.width,
      image_height: photo.value.height,
      manual_alignment: Boolean(recipe.value.settings.alignment?.enabled)
    }
    changedModel()
    recipeConfirmOpen.value = false
    void predict()
  }
  function retryAutomatic() {
    cropOverrides.value = null
    changedModel()
    void predict()
  }
  onMounted(load)
</script>

<style scoped>
  .recipe-run-panel {
    display: grid;
    gap: 10px;
    margin: 12px 0;
    padding: 14px;
    border: 1px solid var(--el-border-color-light);
    border-radius: 12px;
    background: var(--el-bg-color);
  }
  .recipe-run-panel p {
    font-size: 13px;
    color: var(--el-text-color-secondary);
  }
  .font-control {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }
  .confirm-error {
    color: var(--el-color-danger) !important;
  }
</style>
