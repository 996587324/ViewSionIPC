<template>
  <section class="scenario-fields">
    <ElFormItem label="检测场景">
      <ElSelect :model-value="scene" @change="changeScene">
        <ElOption label="正常装配检查" value="assembly" />
        <ElOption label="缺陷检查" value="defect" />
        <ElOption label="混合检查" value="mixed" />
        <ElOption v-if="scene === 'legacy'" label="原有规则（兼容历史配方）" value="legacy" />
      </ElSelect>
    </ElFormItem>
    <template v-if="scene === 'assembly' || scene === 'mixed'">
      <ElFormItem label="允许出现的类别（可选，不要求必须存在）">
        <ElSelect
          :model-value="modelValue.allowed_labels || []"
          multiple
          filterable
          placeholder="选择允许出现的正常类别"
          @update:model-value="patch({ allowed_labels: $event })"
        >
          <ElOption v-for="label in labels" :key="label" :label="label" :value="label" />
        </ElSelect>
        <small>必须存在的标签请在下方“必须出现 / 数量”中配置；这些类别自动计入允许范围。</small>
      </ElFormItem>
      <ElFormItem label="检出其他类别时">
        <ElSelect
          :model-value="modelValue.other_label_policy || 'ignore'"
          @update:model-value="patch({ other_label_policy: $event })"
        >
          <ElOption label="提示人工复核" value="review" />
          <ElOption label="判定 NG" value="ng" />
          <ElOption label="忽略" value="ignore" />
        </ElSelect>
        <small>按所有实际推理区域汇总检出的类别检查。模型未检出的未知物体无法据此判断。</small>
      </ElFormItem>
    </template>
    <ElFormItem v-if="scene !== 'assembly'" label="禁止出现的缺陷类别">
      <ElSelect
        :model-value="modelValue.defect_labels || []"
        multiple
        filterable
        placeholder="仅选择划伤、破损等禁止出现的类别"
        @update:model-value="patch({ defect_labels: $event })"
      >
        <ElOption v-for="label in labels" :key="label" :label="label" :value="label" />
      </ElSelect>
    </ElFormItem>
    <p v-if="scene === 'assembly' || scene === 'mixed'" class="scene-hint"
      >允许类别用于限定范围；必须出现的类别与数量用于检查缺装、错装。只有允许类别而未检出有效目标时，结果为“待复核”。</p
    >
  </section>
</template>
<script setup>
  import { computed } from 'vue'
  const props = defineProps({
    modelValue: { type: Object, required: true },
    labels: { type: Array, default: () => [] }
  })
  const emit = defineEmits(['update:modelValue'])
  const scene = computed(() => props.modelValue.inspection_scene || 'legacy')
  function patch(changes) {
    emit('update:modelValue', { ...props.modelValue, ...changes })
  }
  function changeScene(value) {
    const changes = { inspection_scene: value }
    if (value === 'assembly') changes.defect_labels = []
    if (value === 'defect')
      Object.assign(changes, { allowed_labels: [], regions: [], other_label_policy: 'ignore' })
    if ((value === 'assembly' || value === 'mixed') && ['defect', 'legacy'].includes(scene.value))
      changes.other_label_policy = 'review'
    patch(changes)
  }
</script>
<style scoped>
  .scenario-fields small,
  .scene-hint {
    display: block;
    color: var(--el-text-color-secondary);
    font-size: 13px;
    line-height: 1.7;
    margin-top: 6px;
  }
  .scene-hint {
    padding: 10px 12px;
    background: var(--el-fill-color-light);
    border-radius: 8px;
    margin-bottom: 12px;
  }
</style>
