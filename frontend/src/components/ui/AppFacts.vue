<!--
  QA Core 模块说明：frontend/src/components/ui/AppFacts.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 键值事实列表：用于指标、任务、版本等结构化只读信息。 */
defineProps({
  items: {
    type: Array,
    default: () => [],
    // [{ label, value, mono?, strong?, numeric? }]
  },
  columns: { type: Number, default: 0 }, // >0 时使用固定列数栅格
});
</script>

<template>
  <dl class="facts" :class="{ 'facts--multi': columns > 0 }" :style="columns > 0 ? `--facts-columns: ${columns}` : undefined">
    <div v-for="item in items" :key="item.label" class="facts__row">
      <dt>{{ item.label }}</dt>
      <dd :class="{ mono: item.mono, strong: item.strong, numeric: item.numeric }">{{ item.value }}</dd>
    </div>
  </dl>
</template>

<style scoped>
.facts {
  display: grid;
  gap: 0;
  margin: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  overflow: hidden;
}

.facts__row {
  display: grid;
  grid-template-columns: minmax(96px, auto) minmax(0, 1fr);
  gap: var(--space-4);
  align-items: baseline;
  padding: var(--space-2) var(--space-4);
  border-bottom: 1px solid var(--line-soft);
}

.facts__row:last-child {
  border-bottom: 0;
}

.facts dt {
  color: var(--ink-muted);
  font-size: var(--text-sm);
}

.facts dd {
  margin: 0;
  min-width: 0;
  color: var(--ink-soft);
  font-size: var(--text-base);
  overflow-wrap: anywhere;
}

.facts dd.strong {
  color: var(--ink);
  font-weight: 600;
}

.facts dd.mono {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
}

/* 账本数字：右对齐、宋体、等宽，便于纵向比对大小。 */
.facts dd.numeric {
  text-align: right;
  font-family: var(--font-display);
  font-variant-numeric: tabular-nums;
  letter-spacing: var(--tracking-tight);
}

/* 多列模式：每格自成一格，用统一细线分隔，适合概览型信息 */
.facts--multi {
  grid-template-columns: repeat(var(--facts-columns), minmax(0, 1fr));
}

.facts--multi .facts__row {
  grid-template-columns: minmax(72px, auto) minmax(0, 1fr);
  border-right: 1px solid var(--line-soft);
}

.facts--multi .facts__row:last-child {
  border-right: 0;
}

@media (max-width: 900px) {
  .facts--multi {
    grid-template-columns: minmax(0, 1fr);
  }

  .facts--multi .facts__row {
    border-right: 0;
    border-bottom: 1px solid var(--line-soft);
  }
}
</style>
