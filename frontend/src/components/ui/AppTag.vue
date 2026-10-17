<!--
  QA Core 模块说明：frontend/src/components/ui/AppTag.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 状态标签：低饱和描边 + 淡底，用于枚举值而非装饰。 */
defineProps({
  tone: {
    type: String,
    default: "neutral",
    validator: (value) =>
      ["neutral", "seal", "clay", "olive", "amber", "brick", "slate", "outline"].includes(value),
  },
  mono: { type: Boolean, default: false },
});
</script>

<template>
  <span class="tag" :class="[`tag--${tone}`, { 'tag--mono': mono }]">
    <slot />
  </span>
</template>

<style scoped>
.tag {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  max-width: 100%;
  min-height: 21px;
  padding: 1px var(--space-2);
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-warm);
  color: var(--ink-soft);
  font-size: var(--text-xs);
  font-weight: 550;
  line-height: 1.5;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.tag--mono {
  font-family: var(--font-mono);
  font-weight: 500;
}

.tag--outline {
  background: transparent;
  border-color: var(--line-strong);
  color: var(--ink-muted);
}

.tag--seal {
  background: var(--seal-wash);
  border-color: var(--seal-line);
  color: var(--seal-deep);
}

.tag--olive {
  background: var(--olive-soft);
  border-color: var(--olive-line);
  color: var(--olive);
}

.tag--amber {
  background: var(--amber-soft);
  border-color: var(--amber-line);
  color: var(--amber);
}

.tag--brick {
  background: var(--brick-soft);
  border-color: var(--brick-line);
  color: var(--brick);
}

.tag--slate {
  background: var(--slate-soft);
  border-color: var(--line);
  color: var(--slate);
}
</style>
