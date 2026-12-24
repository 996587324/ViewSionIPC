<template>
  <section v-if="recipe" class="inspection-scope-control">
    <span class="scope-label">检测范围</span>
    <ElRadioGroup
      v-model="inspectionMode"
      :disabled="busy || cameraOpen"
      aria-label="工作台检测范围"
    >
      <ElRadioButton value="whole_board">整板检测</ElRadioButton>
      <ElRadioButton value="local_group" :disabled="!available">局部组检测</ElRadioButton>
    </ElRadioGroup>
    <p v-if="inspectionMode === 'local_group'"
      >按预设方向拍完整一组。固定检测组后，未检出的必需标签也会列为 NG。</p
    >
    <p v-else-if="!available">局部模式需配方启用规则判定，并配置“类别数量”或“相对顺序”组模板。</p>
    <p v-else>{{
      recipe.settings.inference_mode === 'whole'
        ? '整图识别一次，按各区域检查端子组。'
        : '按整板配方定位、裁剪并检查全部检测组。'
    }}</p>
    <p v-if="inspectionMode === 'local_group'" class="group-directions">{{ directions }}</p>
    <div class="ai-review-control">
      <ElSelect
        v-if="inspectionMode === 'local_group'"
        v-model="localGroupPreset"
        aria-label="本次检测组"
        :disabled="busy || cameraOpen"
        placeholder="本次检测组"
      >
        <ElOption label="拍照时自动匹配检测组" value="" />
        <ElOption
          v-for="group in templates"
          :key="group.name"
          :label="group.name"
          :value="group.name"
        />
      </ElSelect>
      <div class="ai-review-action">
        <ElSwitch
          v-model="reviewEnabled"
          aria-label="AI 复核"
          :disabled="!target || busy || cameraOpen"
        />
        <strong>AI 复核</strong>
        <ElButton
          v-if="!reviewEnabled"
          text
          type="primary"
          :loading="loadingTarget"
          :disabled="busy"
          @click="loadReviewTarget"
          >刷新配置</ElButton
        >
      </div>
      <template v-if="target">
        <p>{{
          inspectionMode === 'whole_board'
            ? '开启后，整板拍照会把配方标准图、实拍照片和候选裁片发送到以下模型服务。'
            : '开启后，单张拍照检测会发送照片和标签细节到以下模型服务。'
        }}</p>
        <p>{{ target.model }} · {{ target.endpoint }}</p>
      </template>
      <template v-else-if="!loadingTarget">
        <p>{{ targetError || '管理员启用并配置复核模型后可用。' }}</p>
      </template>
    </div>
  </section>
</template>
<script setup>
  import { computed, onUnmounted, ref, watch } from 'vue'
  import api from '../utils/api'
  const props = defineProps({
    controller: { type: Object, required: true },
    accountKey: { type: String, default: 'current' }
  })
  const { recipe, inspectionMode, localGroupPreset, aiReviewTarget, busy, cameraOpen } =
    props.controller
  const target = ref(null),
    loadingTarget = ref(false),
    targetError = ref('')
  let targetRequest
  const reviewEnabled = computed({
    get: () => Boolean(aiReviewTarget.value),
    set: (enabled) => {
      aiReviewTarget.value = enabled ? target.value : null
    }
  })
  async function loadReviewTarget() {
    targetRequest?.abort()
    targetRequest = null
    aiReviewTarget.value = null
    target.value = null
    targetError.value = ''
    loadingTarget.value = false
    if (!recipe.value) return
    const request = new AbortController()
    targetRequest = request
    loadingTarget.value = true
    try {
      const value = await api.get('/visual-debug/photo/review-target', {
        signal: request.signal,
        suppressErrorMessage: true
      })
      if (!request.signal.aborted) target.value = value.target
    } catch {
      if (!request.signal.aborted) targetError.value = '无法读取复核配置，请刷新后重试。'
    } finally {
      if (targetRequest === request) {
        targetRequest = null
        loadingTarget.value = false
      }
    }
  }
  const templates = computed(() => recipe.value?.settings.crops?.filter((c) => c.sequence) || [])
  const available = computed(
    () => recipe.value?.settings.mode === 'recipe' && templates.value.length > 0
  )
  const directionNames = {
    left_to_right: '从左到右',
    right_to_left: '从右到左',
    top_to_bottom: '从上到下',
    bottom_to_top: '从下到上'
  }
  const directions = computed(() =>
    templates.value
      .map(
        (c) =>
          `${c.name}：${c.sequence.check_order ? directionNames[c.sequence.direction] : '仅类别数量'}`
      )
      .join('；')
  )
  const preferenceKey = computed(
    () => `vision:inspection-scope:${props.accountKey}:${recipe.value?.id || ''}`
  )
  watch(
    [preferenceKey, available],
    () => {
      try {
        inspectionMode.value =
          available.value && localStorage.getItem(preferenceKey.value) === 'local_group'
            ? 'local_group'
            : 'whole_board'
      } catch {
        inspectionMode.value = 'whole_board'
      }
    },
    { immediate: true }
  )
  watch(inspectionMode, (value) => {
    if (!recipe.value) return
    try {
      localStorage.setItem(preferenceKey.value, value)
    } catch {
      /* 存储不可用仍可检测。 */
    }
  })
  watch([() => recipe.value?.id, inspectionMode], loadReviewTarget, { immediate: true })
  onUnmounted(() => targetRequest?.abort())
  defineExpose({ loadReviewTarget })
</script>
<style scoped>
  .inspection-scope-control {
    display: grid;
    gap: 8px;
    margin-bottom: 14px;
    padding: 12px;
    border: 1px solid var(--el-border-color-light);
    border-radius: 10px;
  }
  .scope-label {
    font-size: 14px;
    font-weight: 600;
  }
  .inspection-scope-control p {
    margin: 0;
    font-size: 12px;
    line-height: 1.6;
    color: var(--el-text-color-secondary);
    overflow-wrap: anywhere;
  }
  .inspection-scope-control :deep(.el-radio-group) {
    display: flex;
  }
  .inspection-scope-control :deep(.el-radio-button) {
    flex: 1;
  }
  .inspection-scope-control :deep(.el-radio-button__inner) {
    width: 100%;
  }
  .ai-review-control {
    display: grid;
    justify-items: start;
    gap: 5px;
    padding-top: 6px;
    border-top: 1px solid var(--el-border-color-light);
  }
  .ai-review-control :deep(.el-select) {
    width: 100%;
  }
  .ai-review-action {
    display: flex;
    align-items: center;
    gap: 8px;
  }
</style>
