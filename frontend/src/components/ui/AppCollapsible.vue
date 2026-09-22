<!--
  QA Core 模块说明：frontend/src/components/ui/AppCollapsible.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/**
 * 可折叠区块：标题栏常驻（显示摘要），展开状态写入本机偏好。
 * 折叠时仍保留标题与操作入口，避免面板“消失后找不回来”。
 */
import { ref, watch } from "vue";

import { loadFlag, saveFlag } from "../../state/layout.js";
import AppIcon from "./AppIcon.vue";

const props = defineProps({
  title: { type: String, required: true },
  storageKey: { type: String, default: "" },
  defaultOpen: { type: Boolean, default: true },
  /** 折叠时显示的一行摘要，例如“3 条记录”。 */
  summary: { type: String, default: "" },
  tone: { type: String, default: "plain", validator: (v) => ["plain", "boxed"].includes(v) },
  as: { type: String, default: "section" },
});

const open = ref(props.storageKey ? loadFlag(props.storageKey, props.defaultOpen) : props.defaultOpen);

watch(open, (value) => {
  if (props.storageKey) saveFlag(props.storageKey, value);
});

function toggle() {
  open.value = !open.value;
}

defineExpose({ open, toggle });
</script>

<template>
  <component :is="as" class="collapsible" :class="[`collapsible--${tone}`, { 'is-open': open }]">
    <header class="collapsible__head">
      <button
        class="collapsible__toggle"
        type="button"
        :aria-expanded="open"
        :title="open ? '收起该面板' : '展开该面板'"
        @click="toggle"
      >
        <AppIcon :name="open ? 'chevronDown' : 'chevronRight'" :size="14" />
        <span class="collapsible__title">{{ title }}</span>
        <span v-if="!open && summary" class="collapsible__summary">{{ summary }}</span>
      </button>
      <div class="collapsible__actions">
        <slot name="actions" />
      </div>
    </header>
    <div v-show="open" class="collapsible__body">
      <slot />
    </div>
  </component>
</template>

<style scoped>
.collapsible {
  display: grid;
  gap: var(--space-3);
  min-width: 0;
}

.collapsible--boxed {
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-warm);
}

.collapsible__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  min-width: 0;
}

.collapsible__toggle {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  min-width: 0;
  min-height: 26px;
  color: var(--ink-muted);
  font-size: var(--text-sm);
  font-weight: 600;
}

.collapsible__toggle:hover {
  color: var(--ink);
}

.collapsible__title {
  white-space: nowrap;
}

.collapsible__summary {
  min-width: 0;
  overflow: hidden;
  color: var(--ink-faint);
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.collapsible__actions {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex: 0 0 auto;
}

.collapsible__body {
  min-width: 0;
}
</style>
