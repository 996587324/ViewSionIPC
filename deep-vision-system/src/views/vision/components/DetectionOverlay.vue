<template>
  <g style="pointer-events: none">
    <g v-for="(item, index) in boxes" :key="index">
      <rect
        :x="item.d.x"
        :y="item.d.y"
        :width="item.d.width"
        :height="item.d.height"
        fill="none"
        stroke="#168642"
        stroke-width="2"
        vector-effect="non-scaling-stroke"
      />
      <rect
        :x="item.x"
        :y="item.y"
        :width="item.width"
        :height="item.height"
        rx="3"
        fill="#126334"
      />
      <text
        :x="item.x + font * 0.2"
        :y="item.y + font"
        :font-size="font"
        font-weight="600"
        fill="white"
      >
        <tspan
          v-for="(line, n) in item.lines"
          :key="n"
          :x="item.x + font * 0.2"
          :dy="n ? font * 1.2 : 0"
          >{{ line }}</tspan
        >
      </text>
    </g>
  </g>
</template>
<script setup>
  import { computed } from 'vue'
  const props = defineProps({
    detections: { type: Array, default: () => [] },
    width: Number,
    height: Number,
    size: { type: String, default: 'large' }
  })
  const font = computed(() =>
    Math.max(12, props.width / ({ small: 48, medium: 34, large: 24 }[props.size] || 24))
  )
  const boxes = computed(() =>
    props.detections.map((d) => {
      const text = `${d.label} ${d.confidence.toFixed(2)}`
      // 为中文字与长类别名称留出宽度，分行后仍限制在图像内。
      const limit = Math.max(1, Math.floor(props.width / font.value) - 1)
      const lines = text.match(new RegExp(`.{1,${limit}}`, 'gu')) || []
      const width = Math.min(
        props.width,
        Math.max(
          ...lines.map((line) =>
            [...line].reduce((n, c) => n + (c.charCodeAt(0) > 255 ? 1 : 0.65), 0)
          )
        ) *
          font.value +
          font.value * 0.4
      )
      const height = lines.length * font.value * 1.2
      return {
        d,
        lines,
        width,
        height,
        x: Math.max(0, Math.min(d.x, props.width - width)),
        y: Math.max(
          0,
          Math.min(d.y >= height ? d.y - height : d.y + d.height, props.height - height)
        )
      }
    })
  )
</script>
