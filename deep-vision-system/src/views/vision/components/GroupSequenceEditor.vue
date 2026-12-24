<template>
  <section class="sequence-editor">
    <div class="sequence-options" v-if="modelValue.check_order">
      <label
        >排列方向<ElSelect
          :model-value="modelValue.direction"
          :disabled="disabled"
          @change="patch({ direction: $event })"
        >
          <ElOption
            v-for="(name, key) in directions"
            :key="key"
            :label="name"
            :value="key"
          /> </ElSelect
      ></label>
      <label
        >方向依据<ElSelect
          :model-value="modelValue.basis"
          :disabled="disabled"
          @change="patch({ basis: $event })"
        >
          <ElOption label="当前画面方向（保持拍摄朝向）" value="image" />
          <ElOption label="产品基准方向（需自动对齐）" value="reference" /> </ElSelect
      ></label>
      <label
        >最小中心间隔 %<ElInputNumber
          :model-value="modelValue.min_gap_ratio * 100"
          :min="0.1"
          :max="20"
          :step="0.5"
          :disabled="disabled"
          @change="patch({ min_gap_ratio: $event / 100 })"
      /></label>
    </div>
    <ElAlert
      v-if="modelValue.check_order && modelValue.basis === 'reference' && !alignmentEnabled"
      title="请在下方启用铭牌与辅助自动对齐，并保存定位基准。方向不可靠时会要求复核。"
      type="warning"
      :closable="false"
    />
    <p
      >每行代表一个必需目标；相同类别需要两个时添加两行。{{
        modelValue.check_order
          ? '按所选方向依次填写，整体移动和间距变化不影响规则。'
          : '只检查类别数量，不检查排列顺序。'
      }}
      不要求目标位于固定安装位小框。</p
    >
    <ElTable :data="modelValue.items" class="sequence-items">
      <ElTableColumn label="序号" width="64"
        ><template #default="{ $index }">{{ $index + 1 }}</template></ElTableColumn
      >
      <ElTableColumn label="必需类别" min-width="150"
        ><template #default="{ row, $index }"
          ><ElSelect
            :model-value="row.label"
            filterable
            :disabled="disabled"
            @change="updateItem($index, { label: $event })"
            ><ElOption
              v-for="label in labels"
              :key="label"
              :label="label"
              :value="label" /></ElSelect></template
      ></ElTableColumn>
      <ElTableColumn v-if="textEnabled" label="预期文字（可选）" min-width="170"
        ><template #default="{ row, $index }"
          ><ElInput
            :model-value="row.expected_text"
            :disabled="disabled"
            @input="updateItem($index, { expected_text: $event })" /></template
      ></ElTableColumn>
      <ElTableColumn label="操作" min-width="165"
        ><template #default="{ $index }"
          ><ElButton link :disabled="disabled || $index === 0" @click="move($index, -1)"
            >上移</ElButton
          ><ElButton
            link
            :disabled="disabled || $index === modelValue.items.length - 1"
            @click="move($index, 1)"
            >下移</ElButton
          ><ElButton
            link
            type="danger"
            :disabled="disabled || modelValue.items.length === 1"
            @click="patch({ items: modelValue.items.filter((_, i) => i !== $index) })"
            >删除</ElButton
          ></template
        ></ElTableColumn
      >
    </ElTable>
    <ElButton
      :disabled="disabled || modelValue.items.length >= 128"
      @click="
        patch({ items: [...modelValue.items, { label: labels[0] || '', expected_text: '' }] })
      "
      >添加必需目标</ElButton
    >
    <p
      >必需数量：{{ summary
      }}<template v-if="modelValue.check_order"
        >；预期顺序：{{ modelValue.items.map((i) => i.label || '未选择').join(' → ') }}</template
      ></p
    >
  </section>
</template>
<script setup>
  import { computed } from 'vue'
  const props = defineProps({
    modelValue: Object,
    labels: Array,
    disabled: Boolean,
    textEnabled: Boolean,
    alignmentEnabled: Boolean
  })
  const emit = defineEmits(['update:modelValue'])
  const directions = {
    left_to_right: '从左到右',
    right_to_left: '从右到左',
    top_to_bottom: '从上到下',
    bottom_to_top: '从下到上'
  }
  const summary = computed(() => {
    const counts = {}
    for (const item of props.modelValue.items) counts[item.label] = (counts[item.label] || 0) + 1
    return Object.entries(counts)
      .map(([label, n]) => `${label || '未选择'} × ${n}`)
      .join('、')
  })
  const patch = (changes) => emit('update:modelValue', { ...props.modelValue, ...changes })
  function updateItem(index, change) {
    patch({ items: props.modelValue.items.map((r, i) => (i === index ? { ...r, ...change } : r)) })
  }
  function move(index, offset) {
    const items = [...props.modelValue.items]
    ;[items[index], items[index + offset]] = [items[index + offset], items[index]]
    patch({ items })
  }
</script>
<style scoped>
  .sequence-options {
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
    margin: 12px 0;
  }
  .sequence-options label {
    display: grid;
    gap: 6px;
    min-width: 180px;
    flex: 1;
  }
  .sequence-editor p {
    font-size: 13px;
    margin: 12px 0;
    overflow-wrap: anywhere;
  }
  .sequence-items {
    margin-bottom: 12px;
  }
</style>
