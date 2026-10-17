<!--
  QA Core 模块说明：frontend/src/components/studio/StudioEval.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 评测基线：只展示聚合指标，不展示问题、答案或业务值。 */
import { computed } from "vue";

import AppEmpty from "../ui/AppEmpty.vue";
import AppMetric from "../ui/AppMetric.vue";
import AppTag from "../ui/AppTag.vue";

const props = defineProps({
  baseline: { type: Object, default: null },
  error: { type: String, default: "" },
});

function pct(value) {
  return typeof value === "number" && Number.isFinite(value) ? `${Math.round(value * 100)}%` : "未记录";
}

const degraded = computed(() => Boolean(props.baseline?.failed_shapes?.length));
</script>

<template>
  <div class="eval">
    <AppEmpty
      v-if="error"
      icon="info"
      :title="error"
      description="点击页面刷新重试。"
    />
    <template v-else-if="baseline">
      <div class="eval__grid">
        <AppMetric
          label="路由准确率"
          :value="pct(baseline.route_accuracy)"
          :tone="baseline.route_accuracy >= 1 ? 'olive' : 'amber'"
          :detail="`共 ${baseline.case_count} 题；总耗时 ${baseline.total_elapsed_ms} ms`"
        />
        <AppMetric label="工具成功率" :value="pct(baseline.tool_success_rate)" :tone="baseline.tool_success_rate >= 1 ? 'olive' : 'amber'" />
        <AppMetric
          label="证据完整率"
          :value="pct(baseline.evidence_completeness)"
        />
        <AppMetric
          label="模型与成本"
          :value="baseline.model_called ? '调用模型' : '无模型'"
          :detail="baseline.estimated_cost_usd == null ? '成本未记录' : `估算成本 ${baseline.estimated_cost_usd} USD`"
        />
      </div>

      <div class="eval__meta">
        <AppTag tone="outline" mono>{{ baseline.contract_version }}</AppTag>
        <AppTag tone="outline">生成于 {{ baseline.generated_at }}</AppTag>
        <AppTag v-if="degraded" tone="amber">存在未达标形态</AppTag>
        <AppTag v-else tone="olive">全部形态达标</AppTag>
      </div>

      <div v-if="degraded" class="eval__failed">
        <p class="helper-text">未达标形态</p>
        <div class="eval__failed-tags">
          <AppTag v-for="shape in baseline.failed_shapes" :key="shape" tone="amber" mono>{{ shape }}</AppTag>
        </div>
      </div>
    </template>
    <AppEmpty v-else icon="gauge" title="暂无评测结果" description="运行评测后查看质量指标。" />
  </div>
</template>

<style scoped>
.eval {
  display: grid;
  gap: var(--space-4);
}

.eval__grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: var(--space-4);
}

.eval__meta {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.eval__failed {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--amber-line);
  border-radius: var(--radius);
  background: var(--amber-soft);
}

.eval__failed-tags {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}
</style>
