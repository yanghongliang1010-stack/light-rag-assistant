<!--
  QA Core 模块说明：frontend/src/components/ui/AppEmpty.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 空态：说明“为什么没有”以及“下一步做什么”，不使用插画噪声。 */
import AppIcon from "./AppIcon.vue";

defineProps({
  title: { type: String, default: "暂无内容" },
  description: { type: String, default: "" },
  icon: { type: String, default: "info" },
  tone: { type: String, default: "quiet", validator: (value) => ["quiet", "warning", "error"].includes(value) },
});
</script>

<template>
  <div class="empty" :class="`empty--${tone}`">
    <span class="empty__icon"><AppIcon :name="icon" :size="17" /></span>
    <div class="empty__body">
      <p class="empty__title">{{ title }}</p>
      <p v-if="description" class="empty__desc">{{ description }}</p>
      <slot />
    </div>
  </div>
</template>

<style scoped>
.empty {
  display: flex;
  align-items: flex-start;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-4);
  border: 1px dashed var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface-warm);
}

.empty__icon {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  border-radius: var(--radius-sm);
  background: var(--surface-sunk);
  color: var(--ink-muted);
}

.empty__body {
  min-width: 0;
}

.empty__title {
  margin: 0;
  color: var(--ink-soft);
  font-size: var(--text-base);
  font-weight: 600;
}

.empty__desc {
  margin: var(--space-1) 0 0;
  color: var(--ink-muted);
  font-size: var(--text-sm);
  line-height: var(--leading-snug);
}

.empty--warning {
  border-color: var(--amber-line);
  background: var(--amber-soft);
}

.empty--warning .empty__icon {
  background: rgba(169, 122, 36, 0.12);
  color: var(--amber);
}

.empty--error {
  border-color: var(--brick-line);
  background: var(--brick-soft);
}

.empty--error .empty__icon {
  background: rgba(168, 68, 47, 0.12);
  color: var(--brick);
}
</style>
