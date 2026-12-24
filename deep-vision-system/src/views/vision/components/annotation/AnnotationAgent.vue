<template>
  <el-dialog
    v-model="visible"
    title="标注辅助 Agent · 标准样本与人工审核"
    width="94%"
    :close-on-click-modal="false"
    :close-on-press-escape="false"
    :before-close="beforeClose"
    @closed="emit('closed')"
  >
    <el-alert
      title="候选标注与正式标注独立保存。请检查漏标、类别及框位置，审核通过后才合并到工作区。审核期间原标注页面暂停编辑。"
      type="info"
      :closable="false"
    />
    <div class="agent-actions"
      ><AgentProviderSettings @saved="loadCapabilities" /><el-button @click="refresh"
        >刷新任务与候选</el-button
      ></div
    >
    <el-tabs v-model="tab">
      <el-tab-pane label="标准样本与生成" name="generate">
        <el-form label-width="140px" style="max-width: 850px" v-loading="busy">
          <el-form-item label="当前图片设为标准"
            ><el-input v-model="standardName" placeholder="标准样本名称" /><el-input
              v-model="instructions"
              type="textarea"
              :rows="3"
              placeholder="写明框选范围、类别识别规则及无法判断时的处理方式"
            /><el-button :disabled="!currentAsset" @click="saveStandard"
              >保存当前图片为标准样本</el-button
            ></el-form-item
          >
          <el-form-item label="默认参考">
            <div class="reference-actions">
              <el-select
                v-model="referenceKey"
                aria-label="默认参考"
                filterable
                placeholder="选择单个标准样本或样本组"
              >
                <el-option-group
                  v-for="section in referenceOptions"
                  :key="section.label"
                  :label="section.label"
                >
                  <el-option
                    v-for="entry in section.entries"
                    :key="entry.key"
                    :value="entry.key"
                    :label="entry.label"
                  />
                </el-option-group>
              </el-select>
              <el-button :disabled="!standards.length" @click="editGroup()">新建样本组</el-button>
              <el-button v-if="defaultReference?.group_id" @click="editGroup(defaultReference)"
                >编辑当前组</el-button
              >
            </div>
          </el-form-item>
          <section v-for="source in usedReferences" :key="source.key" class="standard-check">
            <h4>标准样例核对</h4>
            <p>{{ source.name }} · {{ source.standard_ids.length }} 张参考图</p>
            <el-table :data="source.diagnostics?.class_counts || []" max-height="200" size="small">
              <el-table-column prop="class" label="编号" width="70" /><el-table-column
                prop="name"
                label="类别"
              />
              <el-table-column label="样例数量" width="110"
                ><template #default="{ row }"
                  ><el-tag :type="row.count === 0 ? 'danger' : 'success'">{{
                    row.count
                  }}</el-tag></template
                ></el-table-column
              >
            </el-table>
            <p v-if="source.diagnostics?.missing_classes.length" class="warning-text"
              >未覆盖类别 {{ source.diagnostics.missing_classes.join('、') }}</p
            >
            <p v-if="source.diagnostics?.repeated_classes.length" class="warning-text"
              >同一参考图内有重复标注 {{ source.diagnostics.repeated_classes.join('、') }}</p
            >
            <div class="reference-actions">
              <el-button
                v-for="id in source.standard_ids"
                :key="id"
                size="small"
                @click="viewStandard(id)"
              >
                查看 {{ standardsById.get(id)?.name || id }}
              </el-button>
            </div>
          </section>
          <el-form-item v-if="engine === 'vision' && standardNeedsReview">
            <el-checkbox v-model="standardReviewed">已核对本批参考的类别覆盖和重复标注</el-checkbox>
          </el-form-item>
          <el-form-item label="识别引擎"
            ><el-radio-group v-model="engine"
              ><el-radio value="vision">视觉大模型</el-radio
              ><el-radio value="yolo">本地 YOLO</el-radio></el-radio-group
            ></el-form-item
          >
          <el-form-item v-if="engine === 'vision'" label="识别方式">
            <el-radio-group v-model="detailMode"
              ><el-radio value="tiles">局部高清（推荐）</el-radio
              ><el-radio value="whole">整图缩略（较快）</el-radio></el-radio-group
            >
            <p>高清模式按原图分块，不按标准位置复制框；重叠结果去重，类别冲突交由人工确认。</p>
          </el-form-item>
          <el-form-item v-if="engine === 'yolo'" label="本地模型"
            ><el-select v-model="modelPath" style="width: 100%"
              ><el-option
                v-for="model in models"
                :key="model.path"
                :label="model.name"
                :value="model.path" /></el-select
          ></el-form-item>
          <el-form-item v-if="engine === 'yolo'" label="置信度"
            ><el-slider v-model="confidence" :min="0.05" :max="0.95" :step="0.05" show-input
          /></el-form-item>
          <el-form-item label="待处理图片"
            ><el-select
              v-model="targets"
              multiple
              filterable
              style="width: 100%"
              placeholder="每批最多50张"
              ><el-option
                v-for="image in workspace.images"
                :key="image.asset_id"
                :label="`${image.name}（已有${image.annotations.length}个标注）`"
                :value="image.asset_id" /></el-select
          ></el-form-item>
          <el-form-item v-if="targets.length && references.length" label="按批分配参考">
            <div class="reference-actions">
              <el-select
                v-model="assignmentTargets"
                multiple
                collapse-tags
                filterable
                aria-label="需要单独分配的图片"
                placeholder="选中要分配的图片"
              >
                <el-option v-for="id in targets" :key="id" :value="id" :label="imageName(id)" />
              </el-select>
              <el-select
                v-model="assignmentReference"
                aria-label="分配参考"
                filterable
                placeholder="选择分配给这些图片的参考"
              >
                <el-option label="恢复默认参考" value="default" />
                <el-option-group
                  v-for="section in referenceOptions"
                  :key="section.label"
                  :label="section.label"
                >
                  <el-option
                    v-for="entry in section.entries"
                    :key="entry.key"
                    :value="entry.key"
                    :label="entry.label"
                  />
                </el-option-group>
              </el-select>
              <el-button
                :disabled="!assignmentTargets.length || !assignmentReference"
                @click="assignReference"
                >应用到所选图片</el-button
              >
            </div>
            <ul v-if="Object.keys(targetReferences).length" class="target-assignments">
              <li v-for="id in targets.filter((target) => targetReferences[target])" :key="id">
                {{ imageName(id) }} → {{ referencesByKey.get(targetReferences[id])?.name }}
              </li>
            </ul>
          </el-form-item>
          <el-form-item v-if="engine === 'vision'" label="预计用量">
            <span v-if="estimating">正在检查图片尺寸…</span>
            <span v-else-if="estimate"
              >{{ estimate.image_count }} 张图片，预计
              {{ estimate.request_count }} 次模型请求。高清分块会增加耗时和供应商费用。</span
            >
            <span v-else>选择标准和目标图片后检查用量。</span>
            <ul v-if="estimate?.groups?.length" class="target-assignments">
              <li v-for="group in estimate.groups" :key="group.group_id || group.standard_ids[0]">
                {{ group.name }} · {{ group.image_count }} 张目标图 ·
                {{ group.standard_ids.length }} 张参考图 · {{ group.request_count }} 次请求
              </li>
            </ul>
            <el-button link @click="estimateUsage">重新检查</el-button>
            <p v-if="estimateError" class="warning-text" role="alert">{{ estimateError }}</p>
          </el-form-item>
          <el-form-item v-if="engine === 'vision'" label="当前服务目标"
            >{{ capabilities.endpoint || '尚未配置' }} ·
            {{ capabilities.annotation_model || '尚未指定视觉模型' }}</el-form-item
          >
          <el-form-item v-if="engine === 'vision'" label="图片发送范围"
            ><el-checkbox v-model="allowTransfer"
              >允许将本批目标图片、标准图片及其局部放大图发送至管理员配置的模型服务</el-checkbox
            ></el-form-item
          >
          <el-form-item
            ><el-button
              type="primary"
              :disabled="
                !selectionReady ||
                running ||
                (engine === 'vision' &&
                  (!allowTransfer ||
                    estimating ||
                    !estimate ||
                    estimateSignature !== inputSignature ||
                    (standardNeedsReview && !standardReviewed)))
              "
              @click="submit"
              >生成待审核候选</el-button
            ></el-form-item
          >
        </el-form>
        <p class="result-summary"
          >待审核 {{ pending.length }} 张 · 有候选框
          {{ pending.filter((c) => c.annotations.length).length }} 张 · 无候选框
          {{ pending.filter((c) => !c.annotations.length).length }} 张（不等于无目标）</p
        >
        <el-button v-if="pending.length" @click="tab = 'review'">查看生成结果</el-button>
        <el-table :data="tasks" max-height="260">
          <el-table-column prop="created_at" label="提交时间" /><el-table-column
            prop="status"
            label="状态"
            width="120"
          /><el-table-column prop="message" label="进度 / 原因" />
          <el-table-column label="生成结果" min-width="230"
            ><template #default="{ row }">{{ taskSummary(row) }}</template></el-table-column
          >
          <el-table-column label="操作" width="100"
            ><template #default="{ row }"
              ><el-button
                v-if="['pending', 'running'].includes(row.status)"
                link
                type="danger"
                @click="cancel(row)"
                >取消</el-button
              ></template
            ></el-table-column
          >
        </el-table>
      </el-tab-pane>
      <el-tab-pane :label="`人工审核（${pending.length}）`" name="review">
        <el-select
          v-model="candidateId"
          style="width: 100%"
          placeholder="选择待审核图片"
          @change="selectCandidate"
          ><el-option
            v-for="c in pending"
            :key="c.id"
            :value="c.id"
            :label="`${imageName(c.asset_id)} · ${candidateSummary(c)}`"
        /></el-select>
        <template v-if="candidate">
          <el-alert
            :title="candidateSummary(candidate)"
            :type="candidate.annotations.length ? 'info' : 'warning'"
            :closable="false"
          />
          <p v-if="candidate.reference_name">
            参考 {{ candidate.reference_name }}
            <template v-if="candidate.reference_group_id">
              · {{ candidate.reference_standards?.map((sample) => sample.name).join('、') }}
            </template>
          </p>
          <p class="candidate-note">{{
            candidate.note ||
            (!candidate.annotations.length
              ? '模型未给出可确认的标注框，需人工检查，不能直接当作无目标背景。'
              : '请核对候选位置与类别。')
          }}</p>
          <p v-if="candidate.analysis?.mode === 'tiles'"
            >原图 {{ candidate.analysis.original_size?.join(' × ') }}；高清局部成功
            {{ candidate.analysis.completed_parts }}/{{ candidate.analysis.planned_parts }}，{{
              candidate.analysis.coverage_complete
                ? '已遍历所有分块（不保证检全）'
                : '覆盖不完整，必须人工检查未覆盖范围'
            }}。</p
          >
          <ul v-if="candidate.analysis?.failed_parts?.length"
            ><li v-for="failure in candidate.analysis.failed_parts" :key="failure.part"
              >局部 {{ failure.part }}：{{ failure.reason }}</li
            ></ul
          >
          <div class="review-grid">
            <div
              class="preview"
              @pointermove="move"
              @pointerup="drag = null"
              @pointercancel="drag = null"
            >
              <img :src="imageUrl(candidate.asset_id)" alt="待审核原图" draggable="false" />
              <svg ref="overlay" viewBox="0 0 1000 1000" preserveAspectRatio="none">
                <g v-for="(box, i) in boxes" :key="i">
                  <template v-if="box.type !== 'polygon'">
                    <rect
                      :x="box.x * 1000"
                      :y="box.y * 1000"
                      :width="box.width * 1000"
                      :height="box.height * 1000"
                      fill="transparent"
                      stroke="#1677ff"
                      stroke-width="3"
                      @pointerdown.prevent="begin($event, i, false)"
                    />
                    <rect
                      :x="(box.x + box.width) * 1000 - 8"
                      :y="(box.y + box.height) * 1000 - 8"
                      width="16"
                      height="16"
                      fill="#1677ff"
                      @pointerdown.prevent="begin($event, i, true)"
                    />
                    <text
                      :x="box.x * 1000"
                      :y="Math.max(20, box.y * 1000 - 5)"
                      fill="#1677ff"
                      font-size="20"
                    >
                      {{ i + 1 }} {{ candidate.classes[box.class] }}
                    </text>
                  </template>
                  <polygon
                    v-else
                    :points="box.points.map((p) => `${p.x * 1000},${p.y * 1000}`).join(' ')"
                    fill="none"
                    stroke="#1677ff"
                    stroke-width="3"
                  />
                </g>
                <g v-for="(target, i) in candidate.uncertain_targets || []" :key="'unknown-' + i">
                  <rect
                    :x="target.x * 1000"
                    :y="target.y * 1000"
                    :width="target.width * 1000"
                    :height="target.height * 1000"
                    fill="transparent"
                    stroke="#d97706"
                    stroke-width="3"
                    stroke-dasharray="10 5"
                  />
                  <text
                    :x="target.x * 1000"
                    :y="Math.max(20, target.y * 1000 - 5)"
                    fill="#b45309"
                    font-size="22"
                  >
                    ?{{ i + 1 }}
                  </text>
                </g>
              </svg>
            </div>
            <div>
              <section v-if="candidate.uncertain_targets?.length" class="uncertain-list">
                <h4>待确认目标（橙色虚线，不进入训练标签）</h4>
                <div v-for="(target, i) in candidate.uncertain_targets" :key="i" class="box-editor">
                  <p
                    >?{{ i + 1 }} · {{ target.reason }}
                    {{ target.observed_text ? '实际文字：' + target.observed_text : '' }}</p
                  >
                  <el-select v-model="uncertainClasses[i]" placeholder="人工确认类别" clearable
                    ><el-option
                      v-for="(name, id) in candidate.classes"
                      :key="id"
                      :value="id"
                      :label="name"
                  /></el-select>
                  <el-button
                    :disabled="
                      !Number.isInteger(uncertainClasses[i]) || convertedTargets.includes(i)
                    "
                    @click="convertTarget(i)"
                    >{{
                      convertedTargets.includes(i) ? '已添加，可在下方调整' : '添加为标注框'
                    }}</el-button
                  >
                </div>
              </section>
              <p>拖动框移动位置，拖动右下角方块缩放；也可修改下方归一化坐标。</p>
              <el-button
                @click="
                  boxes.push({ class: 0, type: 'rect', x: 0.1, y: 0.1, width: 0.2, height: 0.1 })
                "
                >补充漏标框</el-button
              >
              <div v-for="(box, i) in boxes" :key="i" class="box-editor">
                <strong>{{ i + 1 }}</strong
                ><el-select v-model="box.class" style="width: 150px"
                  ><el-option
                    v-for="(name, index) in candidate.classes"
                    :key="index"
                    :value="index"
                    :label="name" /></el-select
                ><el-button type="danger" link @click="boxes.splice(i, 1)">删除</el-button>
                <div v-if="box.type !== 'polygon'" class="coordinates"
                  ><label v-for="key in ['x', 'y', 'width', 'height']" :key="key"
                    >{{ key
                    }}<el-input-number
                      v-model="box[key]"
                      :min="0"
                      :max="1"
                      :step="0.001"
                      :precision="4"
                      controls-position="right" /></label
                ></div>
              </div>
              <el-checkbox v-if="!boxes.length" v-model="emptyConfirmed"
                >我已检查整张图片，确认没有需要标注的目标</el-checkbox
              >
              <el-checkbox
                v-if="
                  candidate.uncertain_targets?.length ||
                  candidate.analysis?.coverage_complete === false
                "
                v-model="uncertainConfirmed"
                >已核对全部待确认目标及未完整检查范围，必要的已补框，其余确认忽略</el-checkbox
              >
              <div class="agent-actions"
                ><el-button :disabled="!canReview || busy" type="primary" @click="review('accept')"
                  >审核通过并合并</el-button
                ><el-button :disabled="!canReview || busy" type="danger" @click="review('reject')"
                  >驳回候选</el-button
                ></div
              >
            </div>
          </div>
        </template>
        <el-empty v-else description="暂无选中的待审核候选" />
        <p>已审核记录：关闭窗口后可在原标注画布继续修改正式标注。</p>
        <el-table :data="candidates.filter((c) => c.status !== 'pending')" max-height="200">
          <el-table-column label="图片"
            ><template #default="{ row }">{{ imageName(row.asset_id) }}</template></el-table-column
          >
          <el-table-column prop="status" label="审核结果" />
          <el-table-column prop="reviewed_by" label="审核人" />
          <el-table-column prop="reviewed_at" label="审核时间" />
        </el-table>
      </el-tab-pane>
    </el-tabs>
  </el-dialog>
  <el-dialog
    v-model="showGroupEditor"
    :title="groupForm.id ? '编辑样本组' : '新建样本组'"
    width="min(560px, 94vw)"
    append-to-body
    :close-on-click-modal="false"
  >
    <el-form label-position="top" :disabled="savingGroup">
      <el-form-item label="样本组名称">
        <el-input v-model="groupForm.name" maxlength="100" placeholder="例如 IPM1 端子 · 多角度" />
      </el-form-item>
      <el-form-item label="组内标准样本">
        <el-select
          v-model="groupForm.standard_ids"
          multiple
          filterable
          :multiple-limit="8"
          aria-label="组内标准样本"
          placeholder="选择已保存的参考图"
        >
          <el-option
            v-for="sample in standards"
            :key="sample.id"
            :value="sample.id"
            :label="sample.name"
          />
        </el-select>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button :disabled="savingGroup" @click="showGroupEditor = false">取消</el-button>
      <el-button
        type="primary"
        :loading="savingGroup"
        :disabled="!groupForm.name.trim() || !groupForm.standard_ids.length"
        @click="saveGroup"
        >保存样本组</el-button
      >
    </template>
  </el-dialog>
  <el-dialog
    v-model="showStandard"
    title="标准原图与已保存标注（只读）"
    width="min(950px, 96vw)"
    append-to-body
  >
    <p>{{ selectedStandard?.name }} · 修改原图标注后，可重新保存为标准样本。</p>
    <p>显示比例</p><el-slider v-model="standardZoom" :min="1" :max="4" :step="0.25" show-input />
    <div class="standard-scroll"
      ><div
        v-if="selectedStandard"
        class="preview standard-preview"
        :style="{ width: standardZoom * 100 + '%' }"
      >
        <img :src="imageUrl(selectedStandard.asset_id)" alt="标准原图" />
        <svg viewBox="0 0 1000 1000" preserveAspectRatio="none">
          <g v-for="(box, i) in selectedStandard.annotations" :key="i">
            <rect
              v-if="box.type !== 'polygon'"
              :x="box.x * 1000"
              :y="box.y * 1000"
              :width="box.width * 1000"
              :height="box.height * 1000"
              fill="none"
              stroke="#1677ff"
              stroke-width="2"
            />
            <polygon
              v-else
              :points="box.points.map((p) => p.x * 1000 + ',' + p.y * 1000).join(' ')"
              fill="none"
              stroke="#1677ff"
              stroke-width="2"
            />
            <text
              :x="(box.x ?? box.points?.[0]?.x ?? 0) * 1000"
              :y="Math.max(20, (box.y ?? box.points?.[0]?.y ?? 0) * 1000 - 5)"
              fill="#b45309"
              font-size="20"
            >
              {{ i + 1 }} {{ selectedStandard.classes[box.class] }}
            </text>
          </g>
        </svg>
      </div></div
    >
  </el-dialog>
</template>

<script setup>
  import { computed, ref, watch, onUnmounted } from 'vue'
  import { ElMessage } from 'element-plus'
  import api, { getModels, resourceUrl } from '../../utils/api'
  import { useAccess } from '../../composables/useAccess'
  import AgentProviderSettings from '../AgentProviderSettings.vue'
  const emit = defineEmits(['closed'])
  const { canReview } = useAccess()
  const visible = ref(false),
    busy = ref(false),
    tab = ref('generate'),
    currentAsset = ref('')
  const workspace = ref({ images: [], classes: [], revision: 0 }),
    standards = ref([]),
    standardGroups = ref([]),
    models = ref([]),
    tasks = ref([]),
    candidates = ref([])
  const standardName = ref(''),
    instructions = ref(
      '框住整个目标，类别必须根据可见特征确认；文字不清楚时提交人工复核，不按上下位置猜测。'
    )
  const referenceKey = ref(''),
    engine = ref('vision'),
    modelPath = ref(''),
    confidence = ref(0.35),
    targets = ref([]),
    targetReferences = ref({}),
    assignmentTargets = ref([]),
    assignmentReference = ref(''),
    allowTransfer = ref(false),
    detailMode = ref('tiles'),
    standardReviewed = ref(false),
    showStandard = ref(false),
    previewStandardId = ref(''),
    showGroupEditor = ref(false),
    savingGroup = ref(false),
    groupForm = ref({ id: '', name: '', standard_ids: [] }),
    standardZoom = ref(1),
    estimate = ref(null),
    estimating = ref(false),
    estimateError = ref(''),
    estimateSignature = ref(''),
    uncertainConfirmed = ref(false),
    uncertainClasses = ref({}),
    convertedTargets = ref([])
  const candidateId = ref(''),
    boxes = ref([]),
    emptyConfirmed = ref(false),
    overlay = ref(null),
    drag = ref(null)
  let timer,
    estimateTimer,
    estimateVersion = 0,
    disposed = false
  const pending = computed(() => candidates.value.filter((c) => c.status === 'pending'))
  const candidate = computed(() => pending.value.find((c) => c.id === candidateId.value))
  const running = computed(() =>
    tasks.value.some((t) => ['pending', 'running', 'cancelling'].includes(t.status))
  )
  const standardsById = computed(
    () => new Map(standards.value.map((sample) => [sample.id, sample]))
  )
  const selectedStandard = computed(() => standardsById.value.get(previewStandardId.value))
  const referenceOptions = computed(() =>
    [
      {
        label: '样本组',
        entries: standardGroups.value.map((group) => ({
          ...group,
          group_id: group.id,
          key: 'group:' + group.id,
          label: `${group.name}（${group.standard_ids.length} 张）`
        }))
      },
      {
        label: '单个标准样本',
        entries: standards.value.map((sample) => ({
          key: 'standard:' + sample.id,
          standard_id: sample.id,
          name: sample.name,
          label: sample.name,
          standard_ids: [sample.id],
          diagnostics: sample.diagnostics
        }))
      }
    ].filter((section) => section.entries.length)
  )
  const references = computed(() => referenceOptions.value.flatMap((section) => section.entries))
  const referencesByKey = computed(
    () => new Map(references.value.map((source) => [source.key, source]))
  )
  const defaultReference = computed(() => referencesByKey.value.get(referenceKey.value))
  const assignments = computed(() => {
    const byReference = new Map()
    for (const id of targets.value) {
      const key = targetReferences.value[id] || referenceKey.value
      if (!byReference.has(key)) byReference.set(key, [])
      byReference.get(key).push(id)
    }
    return [...byReference].map(([key, asset_ids]) => ({
      source: referencesByKey.value.get(key),
      asset_ids
    }))
  })
  const usedReferences = computed(() =>
    targets.value.length
      ? assignments.value.map(({ source }) => source).filter(Boolean)
      : defaultReference.value
        ? [defaultReference.value]
        : []
  )
  const selectionReady = computed(
    () =>
      targets.value.length > 0 &&
      targets.value.length <= 50 &&
      assignments.value.every(({ source }) => source)
  )
  const standardNeedsReview = computed(() =>
    usedReferences.value.some(
      ({ diagnostics }) =>
        diagnostics?.missing_classes.length || diagnostics?.repeated_classes.length
    )
  )
  const referenceSignature = computed(() =>
    JSON.stringify(
      usedReferences.value.map((source) => [source.key, source.name, source.standard_ids])
    )
  )
  const inputSignature = computed(() =>
    JSON.stringify([
      referenceSignature.value,
      targets.value,
      targetReferences.value,
      engine.value,
      detailMode.value
    ])
  )
  watch(visible, (open) => {
    if (!open) {
      clearTimeout(estimateTimer)
      estimateVersion++
      estimating.value = false
    }
  })
  watch(referenceSignature, () => {
    standardReviewed.value = false
  })
  watch(targets, (ids) => {
    const kept = new Set(ids)
    targetReferences.value = Object.fromEntries(
      Object.entries(targetReferences.value).filter(([id]) => kept.has(id))
    )
    assignmentTargets.value = assignmentTargets.value.filter((id) => kept.has(id))
  })
  watch(inputSignature, () => {
    estimateVersion++
    estimating.value = false
    estimate.value = null
    estimateSignature.value = ''
    estimateError.value = ''
    clearTimeout(estimateTimer)
    if (visible.value && selectionReady.value && engine.value === 'vision')
      estimateTimer = setTimeout(estimateUsage, 350)
  })
  function taskSummary(task) {
    const summary = task.results?.summary
    if (summary)
      return (
        '有框 ' +
        summary.images_with_boxes +
        ' 张 / 空结果 ' +
        summary.empty_images +
        ' 张 / 待确认 ' +
        summary.uncertain_count +
        ' 个 / 共 ' +
        summary.box_count +
        ' 框' +
        (summary.partial_images ? '（部分范围未完成）' : '')
      )
    const rows = candidates.value.filter((c) => c.task_id === task.task_id)
    return rows.length
      ? '有框 ' +
          rows.filter((c) => c.annotations.length).length +
          ' 张 / 无候选框 ' +
          rows.filter((c) => !c.annotations.length).length +
          ' 张 / 共 ' +
          rows.reduce((n, c) => n + c.annotations.length, 0) +
          ' 框'
      : '尚无候选结果'
  }
  function candidateSummary(value) {
    return (
      value.annotations.length +
      ' 个AI候选框 · ' +
      (value.uncertain_targets?.length || 0) +
      ' 个待确认目标' +
      (value.analysis?.coverage_complete === false
        ? ' · 局部检查不完整'
        : !value.annotations.length
          ? ' · 需要人工检查'
          : '')
    )
  }
  function taskPayload() {
    const batches = assignments.value.map(({ source, asset_ids }) => ({
      ...(source.group_id ? { group_id: source.group_id } : { standard_id: source.standard_id }),
      asset_ids
    }))
    return {
      ...(batches.length === 1 && batches[0].standard_id ? batches[0] : { assignments: batches }),
      engine: engine.value,
      model_path: modelPath.value,
      confidence: confidence.value,
      allow_image_transfer: allowTransfer.value,
      detail_mode: detailMode.value,
      standard_review_confirmed: standardReviewed.value
    }
  }
  async function estimateUsage() {
    if (!selectionReady.value || engine.value !== 'vision') return
    const version = ++estimateVersion,
      signature = inputSignature.value
    estimating.value = true
    estimateError.value = ''
    try {
      const value = await api.post('/agents/annotation/estimate', taskPayload())
      if (!disposed && version === estimateVersion) {
        estimate.value = value
        estimateSignature.value = signature
      }
    } catch (cause) {
      if (version === estimateVersion)
        estimateError.value = cause.response?.data?.detail || '无法预估分块，请重试'
    } finally {
      if (version === estimateVersion) estimating.value = false
    }
  }
  const imageName = (id) => workspace.value.images.find((im) => im.asset_id === id)?.name || id
  const imageUrl = (id) => resourceUrl(`/api/annotation/workspace/images/${id}`)
  const capabilities = ref({})
  async function loadCapabilities() {
    capabilities.value = await api.get('/agents/capabilities')
  }
  function beforeClose(done) {
    if (busy.value) return ElMessage.info('正在提交，请等待完成后关闭')
    done()
  }
  async function open(assetId) {
    busy.value = true
    currentAsset.value = assetId
    visible.value = true
    allowTransfer.value = false
    standardReviewed.value = false
    targetReferences.value = {}
    assignmentTargets.value = []
    assignmentReference.value = ''
    try {
      const [saved, samples, groups, available, capability] = await Promise.all([
        api.get('/annotation/workspace'),
        api.get('/agents/standards'),
        api.get('/agents/standard-groups'),
        getModels(),
        api.get('/agents/capabilities')
      ])
      workspace.value = saved
      capabilities.value = capability
      standards.value = samples
      standardGroups.value = groups
      models.value = available.models || available
      targets.value = saved.images
        .filter((im) => !im.annotations.length)
        .slice(0, 50)
        .map((im) => im.asset_id)
      standardName.value = imageName(assetId)
      if (!referencesByKey.value.has(referenceKey.value))
        referenceKey.value = samples[0] ? 'standard:' + samples[0].id : ''
      await refresh()
    } catch {
      /* 保留窗口，允许用户刷新或关闭；错误由公共拦截器提示。 */
    } finally {
      busy.value = false
    }
  }
  async function refresh() {
    clearTimeout(timer)
    try {
      const [jobs, items] = await Promise.all([
        api.get('/agents/annotation/tasks'),
        api.get('/agents/candidates')
      ])
      if (disposed) return
      tasks.value = jobs
      candidates.value = items
      if (!pending.value.some((c) => c.id === candidateId.value)) {
        candidateId.value = pending.value[0]?.id || ''
        selectCandidate()
      }
      if (visible.value && running.value) timer = setTimeout(refresh, 3000)
    } catch {
      /* 自动刷新失败时停止轮询，用户可以手动重试。 */
    }
  }
  async function saveStandard() {
    busy.value = true
    try {
      const sample = await api.post('/agents/standards', {
        asset_id: currentAsset.value,
        name: standardName.value,
        instructions: instructions.value
      })
      standards.value.unshift(sample)
      referenceKey.value = 'standard:' + sample.id
      ElMessage.success('标准样本已保存')
    } finally {
      busy.value = false
    }
  }
  function viewStandard(id) {
    if (!standardsById.value.has(id)) return
    previewStandardId.value = id
    standardZoom.value = 1
    showStandard.value = true
  }
  function editGroup(group) {
    groupForm.value = group
      ? { id: group.group_id, name: group.name, standard_ids: [...group.standard_ids] }
      : { id: '', name: '', standard_ids: [...(defaultReference.value?.standard_ids || [])] }
    showGroupEditor.value = true
  }
  async function saveGroup() {
    savingGroup.value = true
    try {
      const { id, name, standard_ids } = groupForm.value
      const body = { name: name.trim(), standard_ids }
      const group = id
        ? await api.put('/agents/standard-groups/' + id, body)
        : await api.post('/agents/standard-groups', body)
      standardGroups.value = [group, ...standardGroups.value.filter((item) => item.id !== group.id)]
      referenceKey.value = 'group:' + group.id
      showGroupEditor.value = false
      ElMessage.success('样本组已保存')
    } catch {
      /* 失败原因由接口提示，保留表单供修改。 */
    } finally {
      savingGroup.value = false
    }
  }
  function assignReference() {
    const assigned = { ...targetReferences.value }
    for (const id of assignmentTargets.value) {
      if (assignmentReference.value === 'default') delete assigned[id]
      else assigned[id] = assignmentReference.value
    }
    targetReferences.value = assigned
    assignmentTargets.value = []
  }
  async function submit() {
    if (!selectionReady.value || running.value || busy.value) return
    busy.value = true
    try {
      if (
        engine.value === 'vision' &&
        (estimateSignature.value !== inputSignature.value ||
          !estimate.value ||
          (standardNeedsReview.value && !standardReviewed.value))
      ) {
        ElMessage.warning('请完成标准核对与高清用量检查后再提交')
        return
      }
      await api.post('/agents/annotation', taskPayload())
      await refresh()
      ElMessage.success('已提交，结果生成后请进入人工审核')
    } finally {
      busy.value = false
    }
  }
  async function cancel(task) {
    await api.post(`/stop/${task.task_id}`)
    await refresh()
  }
  function selectCandidate() {
    boxes.value = JSON.parse(JSON.stringify(candidate.value?.annotations || []))
    emptyConfirmed.value = false
    uncertainConfirmed.value = false
    uncertainClasses.value = {}
    convertedTargets.value = []
  }
  function convertTarget(index) {
    if (!Number.isInteger(uncertainClasses.value[index]) || convertedTargets.value.includes(index))
      return
    const target = candidate.value.uncertain_targets[index]
    boxes.value.push({
      class: uncertainClasses.value[index],
      type: 'rect',
      x: target.x,
      y: target.y,
      width: target.width,
      height: target.height
    })
    convertedTargets.value.push(index)
  }
  function begin(event, index, resize) {
    const bounds = overlay.value.getBoundingClientRect()
    event.target.setPointerCapture(event.pointerId)
    drag.value = {
      index,
      resize,
      x: event.clientX,
      y: event.clientY,
      bounds,
      box: { ...boxes.value[index] }
    }
  }
  function move(event) {
    if (!drag.value) return
    const d = drag.value,
      box = boxes.value[d.index]
    const dx = (event.clientX - d.x) / d.bounds.width,
      dy = (event.clientY - d.y) / d.bounds.height
    if (d.resize) {
      box.width = Math.max(0.001, Math.min(1 - box.x, d.box.width + dx))
      box.height = Math.max(0.001, Math.min(1 - box.y, d.box.height + dy))
    } else {
      box.x = Math.max(0, Math.min(1 - box.width, d.box.x + dx))
      box.y = Math.max(0, Math.min(1 - box.height, d.box.y + dy))
    }
  }
  async function review(decision) {
    if (decision === 'accept') {
      if (
        (candidate.value?.uncertain_targets?.length ||
          candidate.value?.analysis?.coverage_complete === false) &&
        !uncertainConfirmed.value
      )
        return ElMessage.warning('请核对全部待确认目标及未完整检查范围，并明确确认')
      const invalid = boxes.value.findIndex(
        (box) =>
          box.type !== 'polygon' &&
          (!['x', 'y', 'width', 'height'].every((key) => Number.isFinite(box[key])) ||
            box.x < 0 ||
            box.y < 0 ||
            box.width <= 0 ||
            box.height <= 0 ||
            box.x + box.width > 1.000001 ||
            box.y + box.height > 1.000001)
      )
      if (invalid >= 0)
        return ElMessage.warning(`第${invalid + 1}个框坐标无效，请确认宽高大于0且框未超出原图`)
      if (!boxes.value.length && !emptyConfirmed.value)
        return ElMessage.warning('请人工确认图片没有目标，或补充漏标框')
    }
    busy.value = true
    try {
      await api.post(`/agents/candidates/${candidateId.value}/review`, {
        decision,
        annotations: boxes.value,
        revision: workspace.value.revision,
        empty_confirmed: emptyConfirmed.value,
        uncertain_confirmed: uncertainConfirmed.value
      })
      workspace.value = await api.get('/annotation/workspace')
      candidateId.value = ''
      boxes.value = []
      await refresh()
      ElMessage.success(decision === 'accept' ? '已审核并保存到正式标注' : '候选已驳回')
    } finally {
      busy.value = false
    }
  }
  onUnmounted(() => {
    disposed = true
    clearTimeout(timer)
    clearTimeout(estimateTimer)
    estimateVersion++
  })
  defineExpose({ open })
</script>

<style scoped>
  .reference-actions {
    display: flex;
    width: 100%;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }
  .reference-actions :deep(.el-select) {
    flex: 1 1 230px;
    min-width: 0;
  }
  .reference-actions :deep(.el-button) {
    margin-left: 0;
  }
  .target-assignments {
    width: 100%;
    max-height: 150px;
    margin: 6px 0 0;
    overflow: auto;
    padding-left: 20px;
    line-height: 1.6;
    overflow-wrap: anywhere;
  }
  .standard-check {
    margin: 12px 0 20px;
    padding: 14px;
    background: var(--el-fill-color-light);
    border-radius: 8px;
  }
  .standard-check p,
  .candidate-note {
    white-space: pre-line;
    overflow-wrap: anywhere;
    line-height: 1.7;
  }
  .warning-text {
    color: #b45309;
  }
  .uncertain-list {
    border: 1px solid #f0b665;
    background: #fffaf0;
    padding: 12px;
    border-radius: 8px;
  }
  .standard-preview {
    max-width: none;
  }
  .standard-scroll {
    max-height: 70vh;
    overflow: auto;
  }
  .result-summary {
    margin: 12px 0;
    line-height: 1.7;
  }

  .agent-actions {
    display: flex;
    gap: 12px;
    margin: 16px 0;
    flex-wrap: wrap;
  }
  .review-grid {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(340px, 1fr);
    gap: 24px;
    margin-top: 16px;
  }
  .preview {
    position: relative;
    align-self: start;
    touch-action: none;
    user-select: none;
  }
  .preview img {
    display: block;
    width: 100%;
  }
  .preview svg {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
  }
  .box-editor {
    border-bottom: 1px solid #dce3ec;
    padding: 12px 0;
  }
  .coordinates {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: 8px;
  }
  .coordinates label {
    display: flex;
    flex-direction: column;
  }
  :deep(.el-checkbox) {
    height: auto;
    align-items: flex-start;
  }
  :deep(.el-checkbox__label) {
    white-space: normal;
    line-height: 1.7;
  }
  @media (width <= 600px) {
    :deep(.el-form-item) {
      display: block;
    }
    :deep(.el-form-item__label) {
      width: auto !important;
      justify-content: flex-start;
    }
    :deep(.el-form-item__content) {
      margin-left: 0 !important;
    }
    :deep(.el-radio-group) {
      flex-wrap: wrap;
    }
  }
  @media (width <= 900px) {
    .review-grid {
      grid-template-columns: 1fr;
    }
  }
</style>
