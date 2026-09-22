<!--
  QA Core 模块说明：frontend/src/components/ui/AppCard.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 内容卡片：细描边 + 极浅暖阴影，标题区固定结构，正文走默认插槽。 */
defineProps({
  eyebrow: { type: String, default: "" },
  title: { type: String, default: "" },
  description: { type: String, default: "" },
  padding: { type: String, default: "md", validator: (value) => ["sm", "md", "lg"].includes(value) },
  tone: { type: String, default: "surface", validator: (value) => ["surface", "warm", "plain"].includes(value) },
});
</script>

<template>
  <section class="card" :class="[`card--${padding}`, `card--${tone}`]">
    <header v-if="eyebrow || title || description || $slots.actions" class="card__head">
      <div class="card__heading">
        <p v-if="eyebrow" class="eyebrow">{{ eyebrow }}</p>
        <h2 v-if="title">{{ title }}</h2>
        <p v-if="description" class="card__desc">{{ description }}</p>
      </div>
      <div v-if="$slots.actions" class="card__actions">
        <slot name="actions" />
      </div>
    </header>
    <div class="card__body">
      <slot />
    </div>
    <footer v-if="$slots.footer" class="card__footer">
      <slot name="footer" />
    </footer>
  </section>
</template>

<style scoped>
.card {
  display: grid;
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--surface);
  box-shadow: var(--shadow-card);
}

.card--warm {
  background: var(--surface-warm);
}

.card--plain {
  background: transparent;
  box-shadow: none;
}

.card--sm {
  padding: var(--space-4);
}

.card--md {
  padding: var(--space-5) var(--space-6);
}

.card--lg {
  padding: var(--space-6) var(--space-7);
}

.card__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
  margin-bottom: var(--space-4);
}

.card__heading {
  min-width: 0;
}

.card__desc {
  margin: var(--space-2) 0 0;
  max-width: 74ch;
  color: var(--ink-muted);
  font-size: var(--text-base);
  line-height: var(--leading-snug);
}

.card__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  flex: 0 0 auto;
}

.card__body {
  min-width: 0;
}

.card__footer {
  margin-top: var(--space-4);
  padding-top: var(--space-4);
  border-top: 1px solid var(--line-soft);
}
</style>
