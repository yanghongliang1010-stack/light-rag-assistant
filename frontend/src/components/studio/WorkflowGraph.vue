<!--
  QA Core 模块说明：frontend/src/components/studio/WorkflowGraph.vue
  模块职责：把固定工作流定义中的依赖关系显示为可读流程图。
  主要流程：按依赖拓扑分层、渲染步骤节点并连接前置依赖。
  使用边界：仅显示工作流元数据，不执行步骤或暴露运行内容。
-->
<script setup>
/** 工作流定义图：同层节点可并行，连线来自后端依赖声明。 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";

const props = defineProps({
  steps: { type: Array, default: () => [] },
});

const STEP_LABELS = {
  coordinate: "识别问题并选择路线",
  "fetch-metric": "查询指标证据",
  "fetch-knowledge": "检索授权资料",
  "fetch-expense": "读取报销单快照",
  "fetch-lead": "读取商机快照",
  "fetch-refund": "读取退款进度",
  "fetch-trend": "查询趋势证据",
  "verify-evidence": "检查证据完整性",
  "verify-output": "校验最终答复",
  "compose-explanation": "组织证据说明",
};

const AGENT_LABELS = {
  coordinator: "协调器",
  "metric-evidence": "经营指标证据",
  "knowledge-evidence": "授权知识证据",
  "finance-metric-evidence": "财务指标证据",
  "finance-evidence": "财务快照证据",
  "crm-metric-evidence": "CRM 指标证据",
  "crm-evidence": "CRM 快照证据",
  "refund-evidence": "退款证据",
  "data-analysis-evidence": "趋势分析证据",
  "evidence-guard": "证据守卫",
  "output-guard": "输出守卫",
  "explanation-composer": "说明组织器",
};

const canvas = ref(null);
const svgSize = ref({ width: 1, height: 1});
const edges = ref([]);
const nodeElements = new Map();
const arrowMarkerId = `workflow-arrow-${useId().replaceAll(":", "")}`;
let resizeObserver;
let animationFrame = 0;

const normalizedSteps = computed(() => (Array.isArray(props.steps) ? props.steps : []).map((step, index) => ({
  ...step,
  step_key: typeof step.step_key === "string" && step.step_key ? step.step_key : `step-${index + 1}`,
  agent_key: typeof step.agent_key === "string" ? step.agent_key : "unknown-agent",
  depends_on: Array.isArray(step.depends_on) ? step.depends_on.filter((key) => typeof key === "string") : [],
  originalIndex: index,
})));

/* 旧版：每个拓扑阶段单独占一行。
const rows = computed(() => {
  const remaining = new Set(normalizedSteps.value.map((step) => step.step_key));
  const known = new Set(remaining);
  const placed = new Set();
  const result = [];

  while (remaining.size) {
    const ready = normalizedSteps.value.filter((step) => remaining.has(step.step_key)
      && step.depends_on.filter((key) => known.has(key)).every((key) => placed.has(key)));
    if (!ready.length) {
      const unresolved = normalizedSteps.value.filter((step) => remaining.has(step.step_key));
      result.push(unresolved);
      break;
    }
    result.push(ready);
    for (const step of ready) {
      remaining.delete(step.step_key);
      placed.add(step.step_key);
    }
  }

  return result;
});
*/

// 新版：按 depends_on 计算拓扑阶段；同一阶段的多个节点可并行执行。
const layers = computed(() => {
  const remaining = new Set(normalizedSteps.value.map((step) => step.step_key));
  const known = new Set(remaining);
  const placed = new Set();
  const result = [];

  while (remaining.size) {
    const ready = normalizedSteps.value.filter((step) => remaining.has(step.step_key)
      && step.depends_on.filter((key) => known.has(key)).every((key) => placed.has(key)));
    if (!ready.length) {
      // Invalid cyclic data remains visible as a final layer instead of breaking the page.
      const unresolved = normalizedSteps.value.filter((step) => remaining.has(step.step_key));
      result.push(unresolved);
      break;
    }
    result.push(ready);
    for (const step of ready) {
      remaining.delete(step.step_key);
      placed.add(step.step_key);
    }
  }

  return result;
});

/* 本轮替换前：把连续单节点拓扑层合并成一条横向行。
const rows = computed(() => {
  const result = [];
  let sequentialRow = null;
  for (const layer of layers.value) {
    if (layer.length === 1) {
      if (!sequentialRow) {
        sequentialRow = { steps: [], parallel: false };
        result.push(sequentialRow);
      }
      sequentialRow.steps.push(layer[0]);
      continue;
    }
    sequentialRow = null;
    result.push({ steps: layer, parallel: true });
  }
  return result;
});
*/

/* 本次初稿：列信息带有未使用的阶段索引。
const columns = computed(() => layers.value.map((steps, index) => ({
  index,
  steps,
  parallel: steps.length > 1,
})));
*/

// 新版：每个拓扑阶段一列；同阶段节点上下排列，表示并行执行。
const columns = computed(() => layers.value.map((steps) => ({
  steps,
  parallel: steps.length > 1,
})));

function stepLabel(step) {
  return STEP_LABELS[step.step_key] || step.step_key.replaceAll("-", " ");
}

function agentLabel(step) {
  return AGENT_LABELS[step.agent_key] || step.agent_key.replaceAll("-", " ");
}

function durationLabel(milliseconds) {
  const value = Number(milliseconds);
  if (!Number.isFinite(value) || value <= 0) return "未配置超时";
  return value >= 1000 ? `超时 ${Number((value / 1000).toFixed(1))} 秒` : `超时 ${value} 毫秒`;
}

function registerNode(key, element) {
  if (element) {
    nodeElements.set(key, element);
    resizeObserver?.observe(element);
  } else {
    const previous = nodeElements.get(key);
    if (previous) resizeObserver?.unobserve(previous);
    nodeElements.delete(key);
  }
}

/* 旧版：所有依赖连线都从上方节点接到底部节点。
function drawEdges() {
  const root = canvas.value;
  if (!root) return;
  const rootRect = root.getBoundingClientRect();
  const width = Math.max(root.scrollWidth, root.clientWidth, 1);
  const height = Math.max(root.scrollHeight, root.clientHeight, 1);
  svgSize.value = { width, height };

  const nextEdges = [];
  for (const step of normalizedSteps.value) {
    const target = nodeElements.get(step.step_key);
    if (!target) continue;
    const targetRect = target.getBoundingClientRect();
    for (const dependency of step.depends_on) {
      const source = nodeElements.get(dependency);
      if (!source) continue;
      const sourceRect = source.getBoundingClientRect();
      const startX = sourceRect.left + sourceRect.width / 2 - rootRect.left;
      const startY = sourceRect.bottom - rootRect.top;
      const endX = targetRect.left + targetRect.width / 2 - rootRect.left;
      const endY = targetRect.top - rootRect.top;
      if (endY <= startY) continue;
      const bend = startY + (endY - startY) / 2;
      nextEdges.push({
        key: `${dependency}-${step.step_key}`,
        path: `M ${startX} ${startY} C ${startX} ${bend}, ${endX} ${bend}, ${endX} ${endY}`,
      });
    }
  }
  edges.value = nextEdges;
}
*/

/* 本轮替换前：同一行使用横向箭头，不同行之间使用纵向连线。
function drawEdges() {
  const root = canvas.value;
  if (!root) return;
  const rootRect = root.getBoundingClientRect();
  const width = Math.max(root.scrollWidth, root.clientWidth, 1);
  const height = Math.max(root.scrollHeight, root.clientHeight, 1);
  svgSize.value = { width, height };

  const nextEdges = [];
  for (const step of normalizedSteps.value) {
    const target = nodeElements.get(step.step_key);
    if (!target) continue;
    const targetRect = target.getBoundingClientRect();
    for (const dependency of step.depends_on) {
      const source = nodeElements.get(dependency);
      if (!source) continue;
      const sourceRect = source.getBoundingClientRect();
      const scrollX = root.scrollLeft;
      const scrollY = root.scrollTop;
      let startX;
      let startY;
      let endX;
      let endY;
      let path;

      if (Math.abs(sourceRect.top - targetRect.top) < 2 && targetRect.left >= sourceRect.right) {
        startX = sourceRect.right - rootRect.left + scrollX;
        startY = sourceRect.top + sourceRect.height / 2 - rootRect.top + scrollY;
        endX = targetRect.left - rootRect.left + scrollX;
        endY = targetRect.top + targetRect.height / 2 - rootRect.top + scrollY;
        const bend = startX + (endX - startX) / 2;
        path = `M ${startX} ${startY} C ${bend} ${startY}, ${bend} ${endY}, ${endX} ${endY}`;
      } else {
        startX = sourceRect.left + sourceRect.width / 2 - rootRect.left + scrollX;
        startY = sourceRect.bottom - rootRect.top + scrollY;
        endX = targetRect.left + targetRect.width / 2 - rootRect.left + scrollX;
        endY = targetRect.top - rootRect.top + scrollY;
        if (endY <= startY) continue;
        const bend = startY + (endY - startY) / 2;
        path = `M ${startX} ${startY} C ${startX} ${bend}, ${endX} ${bend}, ${endX} ${endY}`;
      }
      nextEdges.push({
        key: `${dependency}-${step.step_key}`,
        path,
      });
    }
  }
  edges.value = nextEdges;
}
*/

// 新版：每条依赖都从来源节点右侧连接到目标节点左侧。
function drawEdges() {
  const root = canvas.value;
  if (!root) return;
  const rootRect = root.getBoundingClientRect();
  // 原尺寸包含上次SVG宽度，会阻止缩窗后的连线画布收缩。
  // const width = Math.max(root.scrollWidth, root.clientWidth, 1);
  // const height = Math.max(root.scrollHeight, root.clientHeight, 1);
  const width = Math.max(root.querySelector('.workflow-flow__columns')?.scrollWidth || 0, root.clientWidth, 1);
  const height = Math.max(root.clientHeight, 1);
  svgSize.value = { width, height };

  const nextEdges = [];
  for (const step of normalizedSteps.value) {
    const target = nodeElements.get(step.step_key);
    if (!target) continue;
    const targetRect = target.getBoundingClientRect();
    for (const dependency of step.depends_on) {
      const source = nodeElements.get(dependency);
      if (!source) continue;
      const sourceRect = source.getBoundingClientRect();
      const scrollX = root.scrollLeft;
      const scrollY = root.scrollTop;
      const startX = sourceRect.right - rootRect.left + scrollX;
      const startY = sourceRect.top + sourceRect.height / 2 - rootRect.top + scrollY;
      const endX = targetRect.left - rootRect.left + scrollX;
      const endY = targetRect.top + targetRect.height / 2 - rootRect.top + scrollY;
      const bendX = startX + (endX - startX) / 2;
      nextEdges.push({
        key: `${dependency}-${step.step_key}`,
        path: `M ${startX} ${startY} C ${bendX} ${startY}, ${bendX} ${endY}, ${endX} ${endY}`,
      });
    }
  }
  edges.value = nextEdges;
}

function scheduleDraw() {
  if (typeof window === "undefined") return;
  if (animationFrame) window.cancelAnimationFrame(animationFrame);
  animationFrame = window.requestAnimationFrame(() => {
    animationFrame = 0;
    drawEdges();
  });
}

async function refreshGeometry() {
  await nextTick();
  if (resizeObserver) {
    resizeObserver.disconnect();
    if (canvas.value) resizeObserver.observe(canvas.value);
    for (const element of nodeElements.values()) resizeObserver.observe(element);
  }
  scheduleDraw();
}

watch(() => props.steps, refreshGeometry, { deep: true, flush: "post", immediate: true });
onMounted(() => {
  if (typeof ResizeObserver !== "undefined") {
    resizeObserver = new ResizeObserver(scheduleDraw);
    refreshGeometry();
  }
});
onBeforeUnmount(() => {
  resizeObserver?.disconnect();
  if (animationFrame && typeof window !== "undefined") window.cancelAnimationFrame(animationFrame);
  nodeElements.clear();
});
</script>

<template>
  <section class="workflow-flow" aria-label="工作流依赖图">
    <header class="workflow-flow__head">
      <div>
        <p class="eyebrow">执行结构</p>
        <h4>固定工作流</h4>
      </div>
      <!-- 旧显示：按渲染行数统计阶段。
      <span class="workflow-flow__count">{{ normalizedSteps.length }} 个节点 · {{ rows.length }} 个阶段</span>
      -->
      <span class="workflow-flow__count">{{ normalizedSteps.length }} 个节点 · {{ layers.length }} 个阶段</span>
    </header>
    <p class="workflow-flow__hint">箭头表示前置依赖；同一阶段的节点可以并行处理。</p>

    <div v-if="normalizedSteps.length" ref="canvas" class="workflow-flow__canvas">
      <svg
        class="workflow-flow__edges"
        :viewBox="`0 0 ${svgSize.width} ${svgSize.height}`"
        :width="svgSize.width"
        :height="svgSize.height"
        aria-hidden="true"
      >
        <defs>
          <marker :id="arrowMarkerId" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto" markerUnits="strokeWidth">
            <path d="M 0 0 L 8 4 L 0 8 z" />
          </marker>
        </defs>
        <path
          v-for="edge in edges"
          :key="edge.key"
          class="workflow-flow__edge"
          :d="edge.path"
          :marker-end="`url(#${arrowMarkerId})`"
        />
      </svg>

      <!-- 本轮替换前：顺序行中包含多个节点，并行节点也横向并排。
      <div class="workflow-flow__rows">
        <div
          v-for="(row, rowIndex) in rows"
          :key="rowIndex"
          class="workflow-flow__row"
          :class="{ 'workflow-flow__row--parallel': row.parallel }"
          :style="{ '--node-count': row.steps.length }"
          role="group"
          :aria-label="row.parallel ? `第 ${rowIndex + 1} 行，并行节点 ${row.steps.length} 个` : `顺序步骤：${row.steps.map(stepLabel).join('、')}`"
        >
          <article
            v-for="step in row.steps"
            :key="step.step_key"
            :ref="(element) => registerNode(step.step_key, element)"
            class="workflow-flow__node"
            :class="{ 'workflow-flow__node--optional': step.required === false }"
            :aria-label="`${stepLabel(step)}，${agentLabel(step)}`"
          >
            <div class="workflow-flow__node-top">
              <span class="workflow-flow__index">{{ String(step.originalIndex + 1).padStart(2, "0") }}</span>
              <span class="workflow-flow__agent">{{ agentLabel(step) }}</span>
            </div>
            <h5>{{ stepLabel(step) }}</h5>
            <p class="workflow-flow__key">{{ step.step_key }}</p>
            <div class="workflow-flow__meta">
              <span>{{ step.required === false ? "可选" : "必需" }}</span>
              <span>{{ durationLabel(step.timeout_ms) }}</span>
              <span>最多尝试 {{ Number(step.max_attempts) || 1 }} 次</span>
            </div>
          </article>
        </div>
      </div>
      -->
      <div class="workflow-flow__columns" :style="{ '--column-count': columns.length }">
        <div
          v-for="(column, columnIndex) in columns"
          :key="columnIndex"
          class="workflow-flow__column"
          :class="{ 'workflow-flow__column--parallel': column.parallel }"
          role="group"
          :aria-label="column.parallel ? `第 ${columnIndex + 1} 阶段，并行节点 ${column.steps.length} 个` : `第 ${columnIndex + 1} 阶段：${stepLabel(column.steps[0])}`"
        >
          <article
            v-for="step in column.steps"
            :key="step.step_key"
            :ref="(element) => registerNode(step.step_key, element)"
            class="workflow-flow__node"
            :class="{ 'workflow-flow__node--optional': step.required === false }"
            :aria-label="`${stepLabel(step)}，${agentLabel(step)}`"
          >
            <div class="workflow-flow__node-top">
              <span class="workflow-flow__index">{{ String(step.originalIndex + 1).padStart(2, "0") }}</span>
              <span class="workflow-flow__agent">{{ agentLabel(step) }}</span>
            </div>
            <h5>{{ stepLabel(step) }}</h5>
            <p class="workflow-flow__key">{{ step.step_key }}</p>
            <div class="workflow-flow__meta">
              <span>{{ step.required === false ? "可选" : "必需" }}</span>
              <span>{{ durationLabel(step.timeout_ms) }}</span>
              <span>最多尝试 {{ Number(step.max_attempts) || 1 }} 次</span>
            </div>
          </article>
        </div>
      </div>
    </div>
    <p v-else class="workflow-flow__empty">此工作流尚未定义步骤。</p>
  </section>
</template>

<style scoped>
.workflow-flow {
  display: grid;
  gap: var(--space-2);
  min-width: 0;
  padding: var(--space-3);
  border: 1px solid var(--line-soft);
  border-radius: var(--radius);
  background: var(--surface-warm);
}

.workflow-flow__head,
.workflow-flow__node-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}

.workflow-flow__head h4 {
  font-size: var(--text-base);
}

.workflow-flow__head .eyebrow {
  margin-bottom: 2px;
}

.workflow-flow__count {
  color: var(--ink-muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.workflow-flow__hint,
.workflow-flow__empty {
  margin: 0;
  color: var(--ink-muted);
  font-size: var(--text-xs);
}

.workflow-flow__canvas {
  position: relative;
  min-width: 0;
  padding: var(--space-2) 0;
  overflow-x: auto;
}

.workflow-flow__edges {
  position: absolute;
  z-index: 0;
  inset: 0;
  overflow: visible;
  pointer-events: none;
}

.workflow-flow__edges marker path {
  fill: var(--seal);
}

.workflow-flow__edge {
  fill: none;
  stroke: var(--seal-line);
  stroke-width: 1.7;
  vector-effect: non-scaling-stroke;
}

/* 旧版布局：每个阶段纵向排列，单节点通过缩放缩小。
.workflow-flow__rows {
  position: relative;
  z-index: 1;
  display: grid;
  gap: 34px;
}

.workflow-flow__row {
  display: grid;
  grid-template-columns: repeat(var(--node-count), minmax(0, 1fr));
  align-items: center;
  gap: var(--space-3);
  min-width: 0;
}

.workflow-flow__row:not(.workflow-flow__row--parallel) .workflow-flow__node {
  justify-self: start;
  transform: scale(0.85);
  transform-origin: left center;
}

.workflow-flow__node {
  display: grid;
  align-content: start;
  gap: 4px;
  min-width: 0;
  padding: var(--space-2);
  border: 1px solid var(--line);
  border-top: 2px solid var(--seal);
  border-radius: var(--radius);
  background: var(--surface);
}

.workflow-flow__node h5 {
  font-size: var(--text-sm);
  overflow-wrap: anywhere;
}

.workflow-flow__key {
  margin: 0;
  color: var(--ink-muted);
  font-family: var(--font-mono);
  font-size: 11px;
  overflow-wrap: anywhere;
}

.workflow-flow__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  padding-top: 5px;
  border-top: 1px solid var(--line-soft);
  color: var(--ink-muted);
  font-size: 11px;
}

@media (max-width: 720px) {
  .workflow-flow__row--parallel {
    grid-template-columns: repeat(var(--node-count), minmax(148px, 1fr));
    overflow: visible;
  }
  .workflow-flow__canvas { overflow-x: auto; }
  .workflow-flow__rows { min-width: 0; }
  .workflow-flow__row--parallel { min-width: 0; }
}
*/

/* 本轮替换前：串行步骤分组横排，节点宽 168px。
.workflow-flow__rows {
  position: relative;
  z-index: 1;
  display: grid;
  gap: var(--space-3);
  width: max-content;
  min-width: 100%;
}

.workflow-flow__row {
  display: flex;
  align-items: stretch;
  gap: var(--space-2);
  width: max-content;
}

.workflow-flow__row--parallel {
  display: grid;
  grid-template-columns: repeat(var(--node-count), 168px);
  align-items: stretch;
}

.workflow-flow__node {
  display: grid;
  align-content: start;
  gap: 3px;
  box-sizing: border-box;
  width: 168px;
  min-width: 168px;
  padding: 9px;
  border: 1px solid var(--line);
  border-top: 2px solid var(--seal);
  border-radius: var(--radius);
  background: var(--surface);
}

.workflow-flow__node--optional {
  border-top-color: var(--amber);
}

.workflow-flow__index {
  color: var(--seal);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  font-weight: 700;
}

.workflow-flow__agent {
  overflow-wrap: anywhere;
  color: var(--ink-muted);
  font-size: var(--text-xs);
  text-align: right;
}

.workflow-flow__node h5 {
  font-size: var(--text-sm);
  line-height: 1.3;
  margin: 0;
  overflow-wrap: anywhere;
}

.workflow-flow__key {
  margin: 0;
  color: var(--ink-muted);
  font-family: var(--font-mono);
  font-size: 10px;
  overflow-wrap: anywhere;
}

.workflow-flow__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 3px 8px;
  padding-top: 4px;
  border-top: 1px solid var(--line-soft);
  color: var(--ink-muted);
  font-size: 10px;
}
*/

/* 新版布局：拓扑阶段横向排列，并行节点在本列上下显示。 */
.workflow-flow__columns {
  position: relative;
  z-index: 1;
  display: grid;
  /* 原固定列宽：grid-template-columns: repeat(var(--column-count), 140px); */
  grid-template-columns: repeat(var(--column-count), minmax(116px, 140px));
  align-items: start;
  gap: var(--space-3);
  /* 原宽度：width: max-content; */
  width: 100%;
  min-width: 100%;
}

.workflow-flow__column {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  /* 原宽度：width: 140px; */
  width: 100%;
  min-width: 0;
}

.workflow-flow__column--parallel {
  align-self: start;
}

.workflow-flow__node {
  display: grid;
  align-content: start;
  gap: 2px;
  box-sizing: border-box;
  /* 原宽度：width: 140px; */
  width: 100%;
  min-width: 0;
  padding: 7px;
  border: 1px solid var(--line);
  border-top: 2px solid var(--seal);
  border-radius: var(--radius);
  background: var(--surface);
}

.workflow-flow__node--optional {
  border-top-color: var(--amber);
}

.workflow-flow__index {
  color: var(--seal);
  font-family: var(--font-mono);
  font-size: 10px;
  font-weight: 700;
}

.workflow-flow__agent {
  overflow-wrap: anywhere;
  color: var(--ink-muted);
  font-size: 10px;
  text-align: right;
}

.workflow-flow__node h5 {
  margin: 0;
  font-size: var(--text-xs);
  line-height: 1.25;
  overflow-wrap: anywhere;
}

.workflow-flow__key {
  margin: 0;
  color: var(--ink-muted);
  font-family: var(--font-mono);
  font-size: 9px;
  line-height: 1.2;
  overflow-wrap: anywhere;
}

.workflow-flow__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 6px;
  padding-top: 4px;
  border-top: 1px solid var(--line-soft);
  color: var(--ink-muted);
  font-size: 9px;
  line-height: 1.2;
}

@media (max-width: 1100px) {
  .workflow-flow__columns {
    /* 原固定列宽：grid-template-columns: repeat(var(--column-count), 132px); */
    grid-template-columns: repeat(var(--column-count), minmax(116px, 132px));
  }

  .workflow-flow__column,
  .workflow-flow__node {
    /* 原宽度：width: 132px; */
    width: 100%;
  }
}
</style>
