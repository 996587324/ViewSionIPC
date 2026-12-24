<template>
  <section class="enhancement-fields">
    <div class="heading">
      <strong>图像处理</strong>
      <ElSwitch
        :model-value="value.enabled"
        :disabled="disabled"
        active-text="启用"
        @change="patch({ enabled: $event })"
      />
    </div>
    <p
      >处理顺序：亮度与对比度 → Gamma → 亮度通道
      CLAHE。定位和文字核验使用原图。网页配方与上位机配方分别设置。</p
    >
    <div v-if="value.enabled" class="fields">
      <label
        >亮度（-100～100）<ElInputNumber
          :model-value="value.brightness"
          :min="-100"
          :max="100"
          :step="1"
          :disabled="disabled"
          @change="patch({ brightness: $event })"
      /></label>
      <label
        >对比度（0.5～2）<ElInputNumber
          :model-value="value.contrast"
          :min="0.5"
          :max="2"
          :step="0.1"
          :precision="2"
          :disabled="disabled"
          @change="patch({ contrast: $event })"
      /></label>
      <label
        >Gamma（0.3～3）<ElInputNumber
          :model-value="value.gamma"
          :min="0.3"
          :max="3"
          :step="0.1"
          :precision="2"
          :disabled="disabled"
          @change="patch({ gamma: $event })"
      /></label>
      <label
        >局部对比度增强<ElSwitch
          :model-value="value.clahe_enabled"
          :disabled="disabled"
          active-text="CLAHE"
          @change="patch({ clahe_enabled: $event })"
      /></label>
      <template v-if="value.clahe_enabled">
        <label
          >CLAHE 限幅<ElInputNumber
            :model-value="value.clahe_clip_limit"
            :min="0.1"
            :max="8"
            :step="0.1"
            :disabled="disabled"
            @change="patch({ clahe_clip_limit: $event })"
        /></label>
        <label
          >CLAHE 网格数<ElInputNumber
            :model-value="value.clahe_grid_size"
            :min="2"
            :max="32"
            :step="1"
            :disabled="disabled"
            @change="patch({ clahe_grid_size: $event })"
        /></label>
      </template>
    </div>
  </section>
</template>
<script setup>
  import { computed } from 'vue'
  import { defaultImageEnhancement } from '../utils/visualWorkspace.mjs'
  const props = defineProps({ modelValue: Object, disabled: Boolean })
  const emit = defineEmits(['update:modelValue'])
  const value = computed(() => ({ ...defaultImageEnhancement(), ...props.modelValue }))
  function patch(changes) {
    emit('update:modelValue', { ...value.value, ...changes })
  }
</script>
<style scoped>
  .enhancement-fields {
    display: grid;
    gap: 10px;
    border: 1px solid var(--el-border-color-light);
    border-radius: 10px;
    padding: 14px;
    margin: 14px 0;
  }
  .heading {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }
  .fields {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
    gap: 12px;
  }
  label {
    display: grid;
    gap: 6px;
    font-size: 13px;
  }
  .fields :deep(.el-input-number) {
    width: 100%;
  }
  p {
    margin: 0;
    font-size: 12px;
    color: var(--el-text-color-secondary);
    line-height: 1.6;
  }
</style>
