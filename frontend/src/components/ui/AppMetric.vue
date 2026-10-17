<!--
  QA Core 模块说明：frontend/src/components/ui/AppMetric.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 指标块：紧凑数字 + 单位/说明分层，数字使用等宽数字对齐。 */
import AppTag from "./AppTag.vue";

defineProps({
  label: { type: String, required: true },
  value: { type: [String, Number], default: "—" },
  unit: { type: String, default: "" },
  detail: { type: String, default: "" },
  tone: {
    type: String,
    default: "ink",
    validator: (value) => ["ink", "olive", "amber", "brick", "seal", "clay"].includes(value),
  },
  tag: { type: String, default: "" },
  tagTone: { type: String, default: "neutral" },
});
</script>

<template>
  <article class="metric">
    <header class="metric__head">
      <p class="metric__label">{{ label }}</p>
      <AppTag v-if="tag" :tone="tagTone">{{ tag }}</AppTag>
    </header>
    <p class="metric__value" :class="`metric__value--${tone}`">
      <span class="metric__number">{{ value }}</span>
      <span v-if="unit" class="metric__unit">{{ unit }}</span>
    </p>
    <p v-if="detail" class="metric__detail">{{ detail }}</p>
  </article>
</template>

<style scoped>
.metric {
  display: grid;
  align-content: start;
  gap: var(--space-2);
  padding: var(--space-4) var(--space-5);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-warm);
  box-shadow: none;
}

.metric__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
}

.metric__label {
  margin: 0;
  color: var(--ink-muted);
  font-size: var(--text-sm);
  font-weight: 600;
}

.metric__value {
  display: flex;
  align-items: baseline;
  gap: var(--space-2);
  margin: 0;
  color: var(--ink);
}

.metric__number {
  font-family: var(--font-display);
  color: var(--ink);
  font-size: var(--text-xl);
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  line-height: 1.05;
  letter-spacing: var(--tracking-tight);
}

.metric__unit {
  color: var(--ink-muted);
  font-size: var(--text-md);
}

.metric__value--olive .metric__number {
  color: var(--olive);
}

.metric__value--amber .metric__number {
  color: var(--amber);
}

.metric__value--brick .metric__number {
  color: var(--brick);
}

.metric__value--seal .metric__number {
  color: var(--seal-deep);
}

.metric__detail {
  margin: 0;
  color: var(--ink-muted);
  font-size: var(--text-sm);
  line-height: var(--leading-snug);
}
</style>
