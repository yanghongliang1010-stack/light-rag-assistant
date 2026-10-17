<!--
  QA Core 模块说明：frontend/src/components/ui/AppSteps.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 步骤链：展示工作流步骤或发布门禁的完成顺序与失败点。 */
import AppTag from "./AppTag.vue";

defineProps({
  steps: {
    type: Array,
    default: () => [],
    // [{ key, label, detail?, state?: 'done' | 'active' | 'failed' | 'idle' , tags?: string[] }]
  },
  dense: { type: Boolean, default: false },
});
</script>

<template>
  <ol class="steps" :class="{ 'steps--dense': dense }">
    <li v-for="step in steps" :key="step.key" class="step" :class="`step--${step.state || 'idle'}`">
      <span class="step__marker" aria-hidden="true"></span>
      <div class="step__body">
        <p class="step__label">{{ step.label }}</p>
        <p v-if="step.detail" class="step__detail">{{ step.detail }}</p>
        <div v-if="step.tags && step.tags.length" class="step__tags">
          <AppTag v-for="tag in step.tags" :key="tag" tone="outline" mono>{{ tag }}</AppTag>
        </div>
      </div>
    </li>
  </ol>
</template>

<style scoped>
.steps {
  display: grid;
  gap: var(--space-2);
}

.step {
  display: grid;
  grid-template-columns: 18px minmax(0, 1fr);
  gap: var(--space-3);
  align-items: start;
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
}

.steps--dense .step {
  padding: var(--space-1) var(--space-3);
}

/* 卷宗式节点标记：方形，与整体直角语言一致。 */
.step__marker {
  width: 10px;
  height: 10px;
  margin-top: 5px;
  border: 1.5px solid var(--line-strong);
  border-radius: var(--radius-sm);
  background: var(--surface-warm);
}

.step__label {
  margin: 0;
  color: var(--ink-soft);
  font-size: var(--text-base);
  font-weight: 600;
}

.step__detail {
  margin: var(--space-1) 0 0;
  color: var(--ink-muted);
  font-size: var(--text-sm);
  line-height: var(--leading-snug);
}

.step__tags {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
  margin-top: var(--space-2);
}

.step--done .step__marker {
  border-color: var(--olive);
  background: var(--olive);
}

.step--active {
  border-color: var(--seal-line);
  background: var(--seal-wash);
}

.step--active .step__marker {
  border-color: var(--seal-solid);
  background: var(--seal-solid);
  box-shadow: 0 0 0 3px var(--seal-wash);
}

.step--failed {
  border-color: var(--brick-line);
  background: var(--brick-soft);
}

.step--failed .step__marker {
  border-color: var(--brick);
  background: var(--brick);
}
</style>
