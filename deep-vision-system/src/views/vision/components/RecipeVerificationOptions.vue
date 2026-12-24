<template>
  <section class="verification-options">
    <h3>铭牌与辅助定位</h3>
    <ElSwitch
      :model-value="alignment.enabled"
      :disabled="disabled"
      active-text="启用自动对齐"
      @update:model-value="patchAlignment({ enabled: $event })"
    />
    <p v-if="modelValue.inference_mode === 'whole'"
      >自动对齐适用于 ROI 裁剪推理。保存整图推理配方前请关闭自动对齐。</p
    >
    <template v-if="alignment.enabled">
      <ElAlert
        title="第一个定位框是铭牌，其余是辅助固定结构。请避开待检端子组；每个基准都必须可靠匹配，失败时只提示复核，不会自动判 OK。"
        type="info"
        :closable="false"
      />
      <div class="verification-grid">
        <label
          >对齐方式<ElSelect
            :model-value="alignment.method"
            :disabled="disabled"
            @update:model-value="patchAlignment({ method: $event })"
            ><ElOption label="平移、旋转与缩放（推荐）" value="similarity" /><ElOption
              label="透视校正（基准须近似共面）"
              value="perspective" /></ElSelect
        ></label>
        <label
          >参考方向（0°向右，90°向下）<ElInputNumber
            :model-value="alignment.direction_degrees"
            :min="-180"
            :max="180"
            :disabled="disabled"
            @update:model-value="patchAlignment({ direction_degrees: $event })"
        /></label>
      </div>
      <fieldset :disabled="disabled" :class="{ 'disabled-editor': disabled }">
        <RecipeRoiEditor
          :image="image"
          :width="modelValue.image_width"
          :height="modelValue.image_height"
          :crops="anchors"
          :allow-rules="false"
          :direction="alignment.direction_degrees"
          @update:crops="setAnchors"
        />
      </fieldset>
      <ElCollapse
        ><ElCollapseItem title="对齐验收条件" name="alignment">
          <div class="verification-grid">
            <label
              >最少一致匹配点<ElInputNumber
                :model-value="alignment.min_inliers"
                :min="6"
                :max="200"
                :disabled="disabled"
                @update:model-value="patchAlignment({ min_inliers: $event })"
            /></label>
            <label
              >最低一致比例<ElInputNumber
                :model-value="alignment.min_inlier_ratio"
                :min="0.3"
                :max="1"
                :step="0.05"
                :disabled="disabled"
                @update:model-value="patchAlignment({ min_inlier_ratio: $event })"
            /></label>
            <label
              >最大误差（缩略图像素）<ElInputNumber
                :model-value="alignment.max_error"
                :min="0.5"
                :max="10"
                :step="0.5"
                :disabled="disabled"
                @update:model-value="patchAlignment({ max_error: $event })"
            /></label>
          </div> </ElCollapseItem
      ></ElCollapse>
    </template>
    <h3>标签文字核验</h3>
    <ElSwitch
      :model-value="text.enabled"
      :disabled="disabled"
      active-text="YOLO 找标签，OCR 读取实际线号"
      @update:model-value="patchText({ enabled: $event })"
    />
    <template v-if="text.enabled">
      <p>{{ ocrStatus.reason || '正在检查本地文字模型…' }} · {{ ocrStatus.version || '' }}</p>
      <ElAlert
        title="在安装位表中填写预期线号。仅统一空格、连字符及大小写，不将 U/V/W 等字符互相替换；文字不清或不同方向结果冲突时待复核。"
        type="info"
        :closable="false"
      />
      <div class="verification-grid">
        <label
          >最低文字置信度<ElInputNumber
            :model-value="text.min_confidence"
            :min="0.5"
            :max="1"
            :step="0.05"
            :disabled="disabled"
            @update:model-value="patchText({ min_confidence: $event })"
        /></label>
        <label
          >尝试的文字方向<ElSelect
            :model-value="text.rotations"
            multiple
            :disabled="disabled"
            @update:model-value="patchText({ rotations: $event })"
            ><ElOption
              v-for="angle in [0, 90, 180, 270]"
              :key="angle"
              :value="angle"
              :label="`${angle}°`" /></ElSelect
        ></label>
      </div>
    </template>
  </section>
</template>
<script setup>
  import { computed, onMounted, ref } from 'vue'
  import { ElMessage } from 'element-plus'
  import api from '../utils/api'
  import RecipeRoiEditor from './RecipeRoiEditor.vue'
  import { defaultAlignment, defaultTextVerification } from '../utils/visualWorkspace.mjs'
  const props = defineProps({
    modelValue: { type: Object, required: true },
    image: String,
    disabled: Boolean
  })
  const emit = defineEmits(['update:modelValue'])
  const alignment = computed(() => ({ ...defaultAlignment(), ...props.modelValue.alignment })),
    text = computed(() => ({ ...defaultTextVerification(), ...props.modelValue.text_verification }))
  const anchors = computed(() => [
    ...(alignment.value.primary ? [alignment.value.primary] : []),
    ...alignment.value.auxiliaries
  ])
  const ocrStatus = ref({})
  function patchAlignment(change) {
    emit('update:modelValue', { ...props.modelValue, alignment: { ...alignment.value, ...change } })
  }
  function patchText(change) {
    emit('update:modelValue', {
      ...props.modelValue,
      text_verification: { ...text.value, ...change }
    })
  }
  function setAnchors(boxes) {
    if (boxes.length > 5) {
      ElMessage.warning('最多一个铭牌和四个辅助定位区域')
      return
    }
    patchAlignment({ primary: boxes[0] || null, auxiliaries: boxes.slice(1) })
  }
  onMounted(async () => {
    try {
      ocrStatus.value = await api.get('/visual-debug/ocr-status')
    } catch {
      ocrStatus.value = { reason: '本地文字模型状态获取失败' }
    }
  })
</script>
<style scoped>
  .verification-options {
    padding: 16px;
    margin: 16px 0;
    border: 1px solid var(--el-border-color-light);
    border-radius: 12px;
  }
  .verification-options h3 {
    font-size: 18px;
    margin: 12px 0;
  }
  .verification-options .el-alert {
    margin: 12px 0;
  }
  .verification-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
    gap: 14px;
    margin: 12px 0;
  }
  .verification-grid label {
    display: grid;
    gap: 7px;
  }
  .verification-options fieldset {
    border: 0;
    padding: 0;
    min-width: 0;
  }
  .disabled-editor {
    pointer-events: none;
    opacity: 0.8;
  }
</style>
