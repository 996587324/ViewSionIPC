<template>
  <div class="roi-editor">
    <div class="editor-tools">
      <ElRadioGroup v-model="kind">
        <ElRadioButton value="crops">{{ cropTitle }}</ElRadioButton>
        <ElRadioButton v-if="allowRules" value="regions">{{ ruleTitle }}</ElRadioButton>
      </ElRadioGroup>
      <span>在图片空白处拖动新建，点击已有框可编辑。百分比以当前图片完整宽高为基准。</span>
    </div>
    <div v-if="image" class="drawing-board">
      <img :src="image" alt="配方区域编辑图片" draggable="false" />
      <svg
        :viewBox="`0 0 ${width} ${height}`"
        preserveAspectRatio="none"
        @pointerdown="begin"
        @pointermove="move"
        @pointerup="finish"
        @pointercancel="cancelDraw"
      >
        <g v-for="(box, index) in boxes" :key="index" @pointerdown.stop="selected = index">
          <rect
            :x="box.x"
            :y="box.y"
            :width="box.width"
            :height="box.height"
            :stroke="index === selected ? '#e36c13' : kind === 'crops' ? '#2563eb' : '#168642'"
            fill="transparent"
            :stroke-width="Math.max(2, width / 400)"
          />
          <text
            :x="box.x + 5"
            :y="Math.max(25, box.y + 30)"
            :font-size="Math.max(20, width / 40)"
            fill="#174fb5"
            stroke="white"
            paint-order="stroke"
            :stroke-width="width / 900"
          >
            {{ box.name }}
          </text>
        </g>
        <rect
          v-if="drawing"
          v-bind="drawing"
          fill="#2563eb22"
          stroke="#2563eb"
          :stroke-width="width / 400"
        />
        <text
          v-if="direction != null && crops[0]"
          :x="crops[0].x + crops[0].width / 2"
          :y="crops[0].y + crops[0].height / 2"
          :transform="`rotate(${direction}, ${crops[0].x + crops[0].width / 2}, ${crops[0].y + crops[0].height / 2})`"
          :font-size="Math.max(30, width / 25)"
          fill="#ef4444"
          stroke="white"
          paint-order="stroke"
          :stroke-width="width / 1000"
          style="pointer-events: none"
        >
          →
        </text>
      </svg>
    </div>
    <ElEmpty v-else description="请先上传参考图片" :image-size="70" />
    <div class="editor-tools">
      <ElSelect v-model="selected" placeholder="选择一个区域" style="width: 180px">
        <ElOption v-for="(box, index) in boxes" :key="index" :label="box.name" :value="index" />
      </ElSelect>
      <ElButton
        :disabled="!width || rulesLocked || boxes.length >= (kind === 'crops' ? 16 : 128)"
        @click="addFull"
        >新增整图区域</ElButton
      >
      <ElButton type="danger" plain :disabled="!current || rulesLocked" @click="remove"
        >删除选中区域</ElButton
      >
    </div>
    <div class="coordinate-unit"
      ><span>坐标显示</span
      ><ElRadioGroup v-model="unit" aria-label="区域坐标单位"
        ><ElRadioButton value="percent">百分比 %</ElRadioButton
        ><ElRadioButton value="pixel">像素 px</ElRadioButton></ElRadioGroup
      ></div
    >
    <div v-if="current" class="coordinate-form">
      <label
        >名称<ElInput
          :model-value="current.name"
          :disabled="rulesLocked"
          @update:model-value="patch({ name: $event })"
      /></label>
      <label v-for="key in ['x', 'y', 'width', 'height']" :key="key"
        >{{ titles[key] }}{{ unit === 'percent' ? '（%）' : '（px）' }}
        <ElInputNumber
          :model-value="coordinateValue(current[key], key, width, height, unit)"
          :min="
            key === 'x' || key === 'y'
              ? 0
              : unit === 'percent'
                ? 100 / (key === 'width' ? width : height)
                : 1
          "
          :max="unit === 'percent' ? 100 : key === 'x' || key === 'width' ? width : height"
          :precision="unit === 'percent' ? 4 : 0"
          :step="unit === 'percent' ? 0.1 : 1"
          :controls="false"
          @update:model-value="patchCoordinate(key, $event)"
        />
      </label>
      <template v-if="kind === 'regions'">
        <label
          >检测类别<ElSelect
            :model-value="current.label"
            :disabled="rulesLocked"
            filterable
            allow-create
            @update:model-value="patch({ label: $event })"
          >
            <ElOption
              v-for="label in labels"
              :key="label"
              :label="label"
              :value="label"
            /> </ElSelect
        ></label>
        <label
          >预期数量<ElInputNumber
            :model-value="current.expected_count"
            :disabled="rulesLocked"
            :min="minExpected"
            :max="1000"
            @update:model-value="patch({ expected_count: $event })"
        /></label>
      </template>
    </div>
    <p class="muted"
      >{{ width }} × {{ height }} · 裁剪 {{ crops.length }} 个 · 判定
      {{ regions.length }} 项。裁剪框应留出目标移动余量。</p
    >
  </div>
</template>

<script setup>
  import { computed, ref, watch } from 'vue'
  import { coordinateValue, pixelValue } from '../utils/relativeGeometry.mjs'
  const props = defineProps({
    image: String,
    width: Number,
    height: Number,
    crops: { type: Array, default: () => [] },
    regions: { type: Array, default: () => [] },
    labels: { type: Array, default: () => [] },
    allowRules: { type: Boolean, default: true },
    lockRules: { type: Boolean, default: false },
    ruleTitle: { type: String, default: '判定区域' },
    cropTitle: { type: String, default: '裁剪区域' },
    minExpected: { type: Number, default: 0 },
    direction: { type: Number, default: null }
  })
  const emit = defineEmits(['update:crops', 'update:regions'])
  const unit = ref('percent')
  const kind = ref('crops'),
    selected = ref(0),
    drawing = ref(null)
  const titles = { x: 'X', y: 'Y', width: '宽 W', height: '高 H' }
  const boxes = computed(() => props[kind.value]),
    current = computed(() => boxes.value[selected.value])
  const rulesLocked = computed(() => props.lockRules && kind.value === 'regions')
  watch(
    () => props.allowRules,
    (allowed) => {
      if (!allowed) kind.value = 'crops'
    }
  )
  watch(kind, () => {
    selected.value = 0
  })
  let start, svg
  function point(event) {
    const rect = svg.getBoundingClientRect()
    return {
      x: Math.round(
        Math.max(0, Math.min(props.width, ((event.clientX - rect.left) * props.width) / rect.width))
      ),
      y: Math.round(
        Math.max(
          0,
          Math.min(props.height, ((event.clientY - rect.top) * props.height) / rect.height)
        )
      )
    }
  }
  function begin(event) {
    if (event.button !== 0 || !props.width || rulesLocked.value) return
    svg = event.currentTarget
    svg.setPointerCapture(event.pointerId)
    start = point(event)
    drawing.value = { x: start.x, y: start.y, width: 0, height: 0 }
  }
  function move(event) {
    if (!start) return
    const end = point(event)
    drawing.value = {
      x: Math.min(start.x, end.x),
      y: Math.min(start.y, end.y),
      width: Math.abs(end.x - start.x),
      height: Math.abs(end.y - start.y)
    }
  }
  function add(bounds) {
    if (boxes.value.length >= (kind.value === 'crops' ? 16 : 128)) return
    let number = boxes.value.length + 1
    const prefix = kind.value === 'crops' ? '裁剪' : '判定'
    while (boxes.value.some((box) => box.name === `${prefix} ${number}`)) number++
    const box = { name: `${prefix} ${number}`, ...bounds }
    if (kind.value === 'regions')
      Object.assign(box, { label: props.labels[0] || '', expected_count: 1 })
    emit(`update:${kind.value}`, [...boxes.value, box])
    selected.value = boxes.value.length
  }
  function finish() {
    if (drawing.value?.width >= 4 && drawing.value?.height >= 4) add(drawing.value)
    cancelDraw()
  }
  function cancelDraw() {
    start = null
    drawing.value = null
  }
  function addFull() {
    add({ x: 0, y: 0, width: props.width, height: props.height })
  }
  function patchCoordinate(key, value) {
    const pixel = pixelValue(value, key, props.width, props.height, unit.value)
    if (pixel != null) patch({ [key]: pixel })
  }
  function patch(change) {
    emit(
      `update:${kind.value}`,
      boxes.value.map((box, index) => (index === selected.value ? { ...box, ...change } : box))
    )
  }
  function remove() {
    emit(
      `update:${kind.value}`,
      boxes.value.filter((_, index) => index !== selected.value)
    )
    selected.value = 0
  }
</script>

<style scoped>
  .coordinate-unit {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
    margin: 12px 0;
  }
  .drawing-board {
    position: relative;
    max-width: 850px;
    margin: 12px auto;
  }
  .drawing-board img {
    display: block;
    width: 100%;
  }
  .drawing-board svg {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    touch-action: none;
    cursor: crosshair;
  }
  .drawing-board text {
    pointer-events: none;
  }
  .editor-tools {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    margin: 12px 0;
  }
  .editor-tools span,
  .muted {
    color: var(--el-text-color-secondary);
    font-size: 13px;
  }
  .coordinate-form {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
    gap: 12px;
  }
  .coordinate-form label {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .coordinate-form .el-input-number {
    width: 100%;
  }
</style>
