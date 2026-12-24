<template>
  <section
    v-if="result?.recipe || result?.roi_results?.length || result?.alignment"
    class="recipe-result"
  >
    <h3 v-if="result.recipe"
      >{{ result.recipe.name }} / v{{ result.recipe.version }}
      <ElTag
        :type="
          result.verdict === 'OK'
            ? 'success'
            : result.verdict === 'NG'
              ? 'danger'
              : result.verdict === 'REVIEW'
                ? 'warning'
                : 'info'
        "
        >{{
          result.ai_review
            ? result.verdict
            : result.verdict === 'TEST'
              ? '仅识别'
              : result.verdict === 'REVIEW'
                ? '待复核'
                : result.inspection_scope?.mode === 'local_group'
                  ? result.verdict === 'OK'
                    ? '本组通过'
                    : '本组 NG'
                  : result.verdict
        }}</ElTag
      ></h3
    >
    <section
      v-if="result.inspection_scope?.mode === 'local_group'"
      class="local-group-scope"
      aria-live="polite"
    >
      <strong
        >局部组检测<span v-if="result.inspection_scope.matched_group">
          · {{ result.inspection_scope.matched_group }}</span
        ></strong
      >
      <p>{{ result.inspection_scope.reason }}</p>
      <p>本次只检查当前组，不代表整板通过。方向由拍摄者按预设基准保证。</p>
      <p v-if="result.inspection_scope.not_inspected.length"
        >未检测：{{ result.inspection_scope.not_inspected.join('、') }}</p
      >
      <template
        v-if="
          !readOnly &&
          !result.inspection_scope.matched_group &&
          result.inspection_scope.candidates.length
        "
      >
        <p>请选择本次拍摄的组，或重新拍摄完整标签：</p>
        <ElButton
          v-for="candidate in result.inspection_scope.candidates"
          :key="candidate.name"
          :disabled="busy"
          @click="$emit('select-group', candidate.name)"
          >{{ candidate.name }}</ElButton
        >
      </template>
    </section>
    <details v-if="result.label_checks?.length" class="label-check-details">
      <summary>查看逐标签结果</summary>
      <div v-for="(item, index) in result.label_checks" :key="index" class="rule-row">
        <strong>{{ item.label }} · {{ item.verdict }}</strong>
        <span
          >{{ item.group ? item.group + ' · ' : ''
          }}{{ typeof item.slot === 'number' ? '位置 ' + item.slot : item.slot }}</span
        >
        <small>{{
          [item.observed_text || item.observed_label, item.reason].filter(Boolean).join(' · ')
        }}</small>
      </div>
    </details>
    <section v-if="result.ai_review" class="ai-review-result" aria-live="polite">
      <strong>AI 复核 · {{ result.verdict }}</strong>
      <p>{{ result.ai_review.reason }}</p>
      <p
        >原检测判定
        {{
          result.ai_review.base_verdict === 'REVIEW' ? '待复核' : result.ai_review.base_verdict
        }}</p
      >
      <ul v-if="result.ai_review.observations?.length">
        <li v-for="(item, index) in result.ai_review.observations" :key="index">
          <strong>{{
            item.position
              ? `位置 ${item.position}`
              : item.candidate_id
                ? `候选 ${item.candidate_id}`
                : '额外目标'
          }}</strong>
          <span v-if="item.yolo_label"> · YOLO {{ item.yolo_label }}</span>
          <span v-if="item.correction"> · 已修正为 {{ item.correction.label }}</span>
          <span v-else> · AI {{ item.label || '未确认' }}</span>
          <span v-if="item.text"> · 线号 {{ item.text }}</span>
          <small v-if="item.reason">{{ item.reason }}</small>
        </li>
      </ul>
    </section>
    <p v-if="result.recipe?.board?.code"
      >板型 {{ result.recipe.board.code }} · 装配 {{ result.recipe.board.revision }} ·
      {{ result.recipe.board.operation }}</p
    >
    <p v-if="result.recipe?.board_verification">{{ result.recipe.board_verification.reason }}</p>
    <p v-if="result.image_enhancement?.enabled"
      >模型输入已启用图像处理：亮度 {{ result.image_enhancement.brightness }}，对比度
      {{ result.image_enhancement.contrast }}，Gamma {{ result.image_enhancement.gamma }}，CLAHE
      {{ result.image_enhancement.clahe_enabled ? '启用' : '关闭' }}。</p
    >
    <ElAlert
      v-if="result.coordinate_mapping"
      :title="result.coordinate_mapping.reason"
      :type="result.coordinate_mapping.aspect_ratio_changed ? 'warning' : 'info'"
      :closable="false"
    />
    <p v-if="result.coordinates_adjusted">已人工确认本次区域；原配方保持不变。</p>
    <ElAlert
      v-if="result.alignment"
      :type="result.alignment.status === 'passed' ? 'success' : 'warning'"
      :title="result.alignment.reason"
      :closable="false"
    />
    <p v-if="result.alignment?.status === 'passed'"
      >旋转 {{ result.alignment.rotation_degrees }}° · 缩放 {{ result.alignment.scale }} · 一致匹配
      {{ result.alignment.inliers }} 个 · 误差
      {{ result.alignment.error_pixels }} 像素。检测框坐标已还原到当前原图。</p
    >
    <div v-if="result.aligned_preview" class="alignment-preview">
      <strong>对齐后的参考视图（仅用于核对，裁剪坐标仍使用当前原图）</strong>
      <ElImage
        :src="result.aligned_preview"
        :preview-src-list="[result.aligned_preview]"
        preview-teleported
        fit="contain"
      />
    </div>
    <div v-for="rule in result.rules" :key="rule.name" class="rule-row">
      <strong>{{ rule.name }} · {{ rule.label }}</strong
      ><span
        >预期 {{ rule.expected }} / 实际 {{ rule.actual }} ·
        {{
          rule.verdict === 'REVIEW' ? '待复核' : rule.verdict === 'INFO' ? '已忽略' : rule.verdict
        }}</span
      ><small>{{ rule.reason }}</small>
      <small v-if="rule.expected_order"
        >排序依据：{{ rule.basis === 'reference' ? '产品基准方向' : '当前画面方向' }}；{{
          rule.label
        }}。<template v-if="!result.label_checks?.length">序号标在整图检测框上。</template></small
      >
      <small v-if="rule.expected_text"
        >预期线号：{{ rule.expected_text }}；实际：{{
          rule.observed_texts
            ?.map((o) => `${o.text || '未读出'} (${(o.confidence * 100).toFixed(1)}%)`)
            .join('、') || '无目标'
        }}</small
      >
    </div>
    <div class="roi-results"
      ><article v-for="roi in result.roi_results" :key="roi.name">
        <h4>{{ roi.name }} · {{ roi.detections.length }} 个目标</h4>
        <small v-if="roi.annotated_image">{{
          result.ai_review?.corrections?.length
            ? '区域图显示复核前的检测。修正后的类别和判定见上方复核结果。'
            : result.inference_mode === 'whole'
              ? '按端子组区域展示整图识别结果。'
              : '模型原始局部结果。'
        }}</small>
        <ElImage
          v-if="roi.annotated_image"
          :src="roi.annotated_image"
          :preview-src-list="[roi.annotated_image, roi.image]"
          preview-teleported
          fit="contain"
        />
        <small
          >{{
            roi.coordinate_space === 'reference'
              ? '参考图区域'
              : result.inference_mode === 'whole'
                ? '当前图区域'
                : '当前图裁剪'
          }}
          X {{ roi.x }} / Y {{ roi.y }} / W {{ roi.width }} / H {{ roi.height }}</small
        >
        <small v-if="roi.coordinate_space === 'reference'"
          >当前原图四角：{{
            roi.source_polygon?.map((p) => `(${Math.round(p[0])}, ${Math.round(p[1])})`).join('、')
          }}</small
        >
      </article></div
    >
  </section>
</template>
<script setup>
  defineProps({ result: Object, busy: Boolean, readOnly: Boolean })
  defineEmits(['select-group'])
</script>
<style scoped>
  .label-check-details {
    margin: 10px 0;
  }
  .label-check-details summary {
    cursor: pointer;
  }
  .ai-review-result {
    padding: 12px;
    margin: 12px 0;
    border: 1px solid var(--el-border-color-light);
    border-radius: 8px;
    overflow-wrap: anywhere;
  }
  .ai-review-result p {
    margin: 6px 0;
  }
  .ai-review-result ul {
    margin: 8px 0 0;
    padding-left: 20px;
  }
  .ai-review-result li + li {
    margin-top: 6px;
  }
  .ai-review-result small {
    display: block;
    color: var(--el-color-danger);
  }
  .local-group-scope {
    padding: 12px;
    border: 1px solid var(--el-color-primary-light-7);
    border-radius: 10px;
    margin: 12px 0;
    background: var(--el-color-primary-light-9);
    overflow-wrap: anywhere;
  }
  .local-group-scope p {
    font-size: 13px;
    margin: 8px 0;
    line-height: 1.6;
  }
  .local-group-scope .el-button {
    margin: 4px 8px 4px 0;
    max-width: 100%;
    height: auto;
    min-height: 36px;
    white-space: normal;
  }
  .alignment-preview {
    display: grid;
    gap: 10px;
    margin: 14px 0;
  }
  .alignment-preview .el-image {
    width: 100%;
    max-height: 360px;
  }
  .recipe-result {
    margin: 16px 0;
  }
  .recipe-result h3 {
    font-size: 18px;
    margin-bottom: 12px;
  }
  .rule-row {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    padding: 12px;
    border-bottom: 1px solid var(--el-border-color-light);
  }
  .rule-row small {
    width: 100%;
    color: var(--el-text-color-secondary);
  }
  .roi-results {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr));
    gap: 14px;
    margin-top: 14px;
  }
  .roi-results article {
    padding: 12px;
    border: 1px solid var(--el-border-color-light);
    border-radius: 10px;
  }
  .roi-results .el-image {
    width: 100%;
    height: 180px;
    margin: 8px 0;
  }
  .roi-results small {
    display: block;
  }
</style>
