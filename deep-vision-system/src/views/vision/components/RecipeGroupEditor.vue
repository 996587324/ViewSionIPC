<template>
  <section class="group-editor">
    <ElAlert
      title="先画端子组区域，再选择相对顺序、类别数量或固定安装位。"
      type="info"
      :closable="false"
    />
    <div class="group-toolbar">
      <ElSelect v-model="selected" placeholder="选择端子组" style="min-width: 180px"
        ><ElOption v-for="crop in crops" :key="crop.name" :label="crop.name" :value="crop.name"
      /></ElSelect>
      <template v-if="group">
        <span>整组预期总数</span
        ><ElInputNumber
          :model-value="group.expected_total"
          :min="0"
          :max="1000"
          :disabled="lockRules"
          placeholder="不计数"
          @update:model-value="setTotal"
        />
        <template v-if="!group.sequence">
          <ElButton :disabled="lockRules" @click="addSlot">添加安装位</ElButton>
          <ElButton :disabled="lockRules" @click="arrange('vertical')">按上下位置均分</ElButton>
          <ElButton :disabled="lockRules" @click="arrange('horizontal')">按左右位置均分</ElButton>
        </template>
      </template>
    </div>
    <ElRadioGroup
      v-if="group && allowRules"
      :model-value="group.sequence ? (group.sequence.check_order ? 'sequence' : 'counts') : 'fixed'"
      :disabled="lockRules"
      class="group-check-mode"
      @change="changeMode"
    >
      <ElRadioButton value="sequence">类别数量＋相对顺序</ElRadioButton>
      <ElRadioButton value="counts">仅类别数量</ElRadioButton>
      <ElRadioButton value="fixed">固定安装位（高级）</ElRadioButton>
    </ElRadioGroup>
    <GroupSequenceEditor
      v-if="group?.sequence"
      :model-value="group.sequence"
      :labels="labels"
      :disabled="lockRules"
      :text-enabled="textEnabled"
      :alignment-enabled="alignmentEnabled"
      @update:model-value="updateSequence"
    />
    <ElAlert
      v-if="group?.sequence && unbound.length"
      title="仍有未关联端子组的旧位置规则，它们会继续参与判定。请核对是否需要保留；可切回固定安装位编辑这些旧规则。"
      type="warning"
      :closable="false"
    />
    <p v-if="!group?.sequence"
      >添加安装位后可选择均分作为初始位置；均分会重置组内坐标，请按实物调整。数量随安装位合计同步，也可手工指定。</p
    >
    <ElTable
      v-if="group && !group.sequence"
      :data="slots"
      empty-text="为此端子组添加安装位"
      row-key="name"
    >
      <ElTableColumn label="安装位" min-width="130"
        ><template #default="{ row }"
          ><ElInput
            :model-value="row.name"
            :disabled="lockRules"
            @update:model-value="updateSlot(row, { name: $event })" /></template
      ></ElTableColumn>
      <ElTableColumn label="必需类别" min-width="150"
        ><template #default="{ row }"
          ><ElSelect
            :model-value="row.label"
            :disabled="lockRules"
            filterable
            @update:model-value="updateSlot(row, { label: $event })"
            ><ElOption
              v-for="label in labels"
              :key="label"
              :label="label"
              :value="label" /></ElSelect></template
      ></ElTableColumn>
      <ElTableColumn label="数量" width="140"
        ><template #default="{ row }"
          ><ElInputNumber
            :model-value="row.expected_count"
            :min="1"
            :max="1000"
            :disabled="lockRules"
            @update:model-value="updateSlot(row, { expected_count: $event })" /></template
      ></ElTableColumn>
      <ElTableColumn v-if="textEnabled" label="预期线号文字" min-width="160"
        ><template #default="{ row }"
          ><ElInput
            :model-value="row.expected_text"
            :disabled="lockRules"
            placeholder="例如 IPM1-U"
            @update:model-value="updateSlot(row, { expected_text: $event })" /></template
      ></ElTableColumn>
    </ElTable>
    <ElTable
      v-if="group && !group.sequence && unbound.length && !lockRules"
      :data="unbound"
      size="small"
    >
      <ElTableColumn prop="name" label="尚未关联端子组的旧规则" />
      <ElTableColumn prop="label" label="类别" />
      <ElTableColumn label="操作"
        ><template #default="{ row }"
          ><ElButton link @click="bindExisting(row)">关联到当前组</ElButton></template
        ></ElTableColumn
      >
    </ElTable>
    <RecipeRoiEditor
      :image="image"
      :width="width"
      :height="height"
      :crops="crops"
      :regions="regions"
      :labels="labels"
      :lock-rules="lockRules"
      :allow-rules="allowRules && !group?.sequence"
      :min-expected="minExpected"
      :rule-title="ruleTitle"
      :crop-title="wholeFrame ? '端子组区域' : '裁剪区域'"
      @update:crops="updateCrops"
      @update:regions="updateRegions"
    />
  </section>
</template>
<script setup>
  import { computed, ref, watch } from 'vue'
  import { ElMessageBox } from 'element-plus'
  import RecipeRoiEditor from './RecipeRoiEditor.vue'
  import GroupSequenceEditor from './GroupSequenceEditor.vue'
  import { moveSlots, slotTotal, syncTotals, distributeSlots } from '../utils/recipeGroups.mjs'
  const props = defineProps({
    image: String,
    width: Number,
    height: Number,
    crops: { type: Array, default: () => [] },
    regions: { type: Array, default: () => [] },
    labels: { type: Array, default: () => [] },
    lockRules: Boolean,
    textEnabled: Boolean,
    alignmentEnabled: Boolean,
    wholeFrame: Boolean,
    allowRules: { type: Boolean, default: true },
    minExpected: { type: Number, default: 1 },
    ruleTitle: { type: String, default: '安装位坐标' }
  })
  const emit = defineEmits(['update:crops', 'update:regions'])
  const selected = ref(''),
    group = computed(() => props.crops.find((c) => c.name === selected.value)),
    slots = computed(() => props.regions.filter((r) => r.crop_name === selected.value))
  const unbound = computed(() => props.regions.filter((r) => !r.crop_name))
  function updateSequence(sequence) {
    emit(
      'update:crops',
      props.crops.map((c) => (c.name === group.value.name ? { ...c, sequence } : c))
    )
  }
  async function changeMode(mode) {
    if (!group.value || props.lockRules) return
    const current = group.value
    let regions = props.regions
    if (mode !== 'fixed' && slots.value.length) {
      try {
        await ElMessageBox.confirm(
          '切换后将移除本组固定安装位小框，改为整组内的类别数量与顺序检查；类别和预期文字会带入。',
          '切换检查方式',
          { type: 'warning' }
        )
      } catch {
        return
      }
      regions = regions.filter((r) => r.crop_name !== current.name)
    }
    const items = slots.value.flatMap((r) =>
      Array.from({ length: r.expected_count }, () => ({
        label: r.label,
        expected_text: r.expected_text || ''
      }))
    )
    const sequence =
      mode === 'fixed'
        ? null
        : {
            ...(current.sequence || {
              items: items.length ? items : [{ label: props.labels[0] || '', expected_text: '' }],
              direction: 'left_to_right',
              basis: 'image',
              min_gap_ratio: 0.01
            }),
            check_order: mode === 'sequence'
          }
    emit('update:regions', regions)
    emit(
      'update:crops',
      props.crops.map((c) => (c.name === current.name ? { ...c, sequence } : c))
    )
  }
  watch(
    () => props.crops.map((c) => c.name),
    (names) => {
      if (!names.includes(selected.value)) selected.value = names[0] || ''
    },
    { immediate: true }
  )
  function setTotal(value) {
    emit(
      'update:crops',
      props.crops.map((c) =>
        c.name === selected.value ? { ...c, expected_total: value ?? null } : c
      )
    )
  }
  function commitRegions(next) {
    emit('update:crops', syncTotals(props.crops, props.regions, next))
    emit('update:regions', next)
  }
  function updateSlot(row, change) {
    commitRegions(props.regions.map((r) => (r === row ? { ...r, ...change } : r)))
  }
  function bindExisting(row) {
    const next = props.regions.map((r) => (r === row ? { ...r, crop_name: group.value.name } : r))
    const crops = props.crops.map((c) =>
      c.name === group.value.name && c.expected_total == null
        ? { ...c, expected_total: slotTotal(props.regions, c.name) }
        : c
    )
    emit('update:crops', syncTotals(crops, props.regions, next))
    emit('update:regions', next)
  }
  function addSlot() {
    if (!group.value || props.lockRules) return
    const crop = group.value
    let n = props.regions.length + 1
    while (props.regions.some((r) => r.name === `安装位 ${n}`)) n++
    const slot = {
      name: `安装位 ${n}`,
      label: props.labels[0] || '',
      expected_count: 1,
      expected_text: '',
      crop_name: crop.name,
      x: crop.x,
      y: crop.y,
      width: crop.width,
      height: crop.height
    }
    const next = [...props.regions, slot]
    const currentCrops = props.crops.map((c) =>
      c.name === crop.name && c.expected_total == null
        ? { ...c, expected_total: slotTotal(props.regions, crop.name) }
        : c
    )
    emit('update:crops', syncTotals(currentCrops, props.regions, next))
    emit('update:regions', next)
  }
  function arrange(axis) {
    if (group.value) emit('update:regions', distributeSlots(props.regions, group.value, axis))
  }
  function updateRegions(next) {
    next = next.map((r) => {
      if (r.crop_name || props.regions.some((old) => old.name === r.name) || !group.value) return r
      const c = group.value
      const full = r.x === 0 && r.y === 0 && r.width === props.width && r.height === props.height
      return {
        ...r,
        crop_name: c.name,
        expected_text: '',
        ...(full ? { x: c.x, y: c.y, width: c.width, height: c.height } : {})
      }
    })
    commitRegions(next)
  }
  async function updateCrops(next) {
    let regions = props.regions
    if (next.length === props.crops.length) {
      props.crops.forEach((old, index) => {
        const current = next[index]
        if (JSON.stringify(old) !== JSON.stringify(current)) {
          regions = moveSlots(regions, old, current)
          if (selected.value === old.name) selected.value = current.name
        }
      })
    } else if (next.length < props.crops.length) {
      const removed = props.crops.filter((old) => !next.some((c) => c.name === old.name))
      if (removed.some((c) => regions.some((r) => r.crop_name === c.name))) {
        try {
          await ElMessageBox.confirm('删除端子组将同时删除其中的安装位，确认删除？', '删除端子组', {
            type: 'warning'
          })
        } catch {
          return
        }
        regions = regions.filter((r) => !removed.some((c) => c.name === r.crop_name))
      }
    }
    emit('update:crops', next)
    emit('update:regions', regions)
  }
</script>
<style scoped>
  .group-toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
    margin: 14px 0;
  }
  .group-editor p {
    font-size: 13px;
    color: var(--el-text-color-secondary);
    margin: 10px 0;
    line-height: 1.7;
  }
  .group-editor :deep(.el-input-number) {
    max-width: 100%;
  }
</style>
