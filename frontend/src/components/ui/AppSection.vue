<!--
  QA Core 模块说明：frontend/src/components/ui/AppSection.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 区块：页面内的次级标题层，带可选右侧状态与操作。 */
import AppTag from "./AppTag.vue";

defineProps({
  eyebrow: { type: String, default: "" },
  title: { type: String, required: true },
  status: { type: String, default: "" },
  statusTone: { type: String, default: "neutral" },
  hint: { type: String, default: "" },
});
</script>

<template>
  <section class="section">
    <header class="section__head">
      <div class="section__heading">
        <h2>{{ title }}</h2>
        <p v-if="hint" class="section__hint">{{ hint }}</p>
      </div>
      <div class="section__aside">
        <AppTag v-if="status" :tone="statusTone">{{ status }}</AppTag>
        <slot name="actions" />
      </div>
    </header>
    <div class="section__body">
      <slot />
    </div>
  </section>
</template>

<style scoped>
.section {
  display: grid;
  gap: var(--space-4);
}

.section__head {
  display: flex;
  align-items: flex-end;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: var(--space-4);
  padding-bottom: var(--space-3);
  border-bottom: 1px solid var(--line);
}

.section__heading {
  min-width: 0;
}

.section__heading h2 {
  font-size: var(--text-xl);
  font-weight: 700;
}

.section__hint {
  margin: var(--space-2) 0 0;
  color: var(--ink-muted);
  font-size: var(--text-sm);
}

.section__aside {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex: 0 0 auto;
}

.section__body {
  min-width: 0;
}

@media (max-width: 640px) {
  .section__head {
    align-items: flex-start;
  }

  .section__heading h2 {
    font-size: var(--text-lg);
  }

  .section__aside {
    align-self: flex-start;
  }
}
</style>
