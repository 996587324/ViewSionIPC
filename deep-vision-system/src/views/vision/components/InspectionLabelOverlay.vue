<template>
  <div v-if="rows.length" class="inspection-label-overlay" aria-label="逐标签判定">
    <strong class="overlay-title">{{ inspectionLabelTitle(result) }}</strong>
    <ul>
      <li
        v-for="(item, index) in rows"
        :key="index"
        :class="item.verdict === 'OK' ? 'label-ok' : 'label-ng'"
      >
        {{ item.label }}：{{ item.verdict }}<small v-if="item.reason"> · {{ item.reason }}</small>
      </li>
    </ul>
  </div>
</template>

<script setup>
  import { computed } from 'vue'
  import { inspectionLabelLines, inspectionLabelTitle } from '../utils/inspectionImage.mjs'

  const props = defineProps({ result: { type: Object, default: null } })
  const rows = computed(() => inspectionLabelLines(props.result))
</script>

<style scoped>
  .inspection-label-overlay {
    flex-shrink: 0;
    max-height: 7em;
    margin-top: 8px;
    box-sizing: border-box;
    overflow: auto;
    padding: 6px 9px;
    background: #ffffffee;
    border: 1px solid #bcc9d6;
    border-radius: 7px;
    color: #172840;
    font-size: clamp(12px, 1.1vw, 17px);
    line-height: 1.35;
    text-align: left;
    overflow-wrap: anywhere;
  }
  .inspection-label-overlay ul {
    list-style: none;
    margin: 3px 0 0;
    padding: 0;
    font-weight: 650;
  }
  .inspection-label-overlay small {
    font-size: 0.85em;
  }
  .label-ok {
    color: #166534;
  }
  .label-ng {
    color: #a61924;
  }
</style>
