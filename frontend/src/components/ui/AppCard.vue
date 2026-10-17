<!--
  QA Core 模块说明：frontend/src/components/ui/AppCard.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 内容面板：以边界和信息层级区分内容，阴影只用于需要抬升的主面板。 */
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
/* 一页纸：结构与层次由发丝线承担，纸面本身不用阴影。 */
.card {
  display: grid;
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--surface);
}

.card--warm {
  background: var(--surface-warm);
}

.card--plain {
  background: transparent;
}

.card + .card {
  margin-top: 0;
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

/* 页眉：用一条发丝线把标题区与内容分开，读起来像一份文档的头。 */
.card__head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: var(--space-4);
  margin-bottom: var(--space-4);
  padding-bottom: var(--space-3);
  border-bottom: 1px solid var(--line-soft);
}

.card__heading {
  min-width: 0;
  flex: 1 1 180px;
}

.card__desc {
  margin: var(--space-2) 0 0;
  max-width: 70ch;
  color: var(--ink-muted);
  font-size: var(--text-base);
  line-height: var(--leading-snug);
}

.card__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  flex: 0 1 auto;
  min-width: 0;
  max-width: 100%;
}

.card__body {
  min-width: 0;
}

.card__footer {
  margin-top: var(--space-4);
  padding-top: var(--space-4);
  border-top: 1px solid var(--line-soft);
}

@media (max-width: 720px) {
  .card--md,
  .card--lg {
    padding: var(--space-4);
  }

  .card__head {
    display: grid;
    gap: var(--space-3);
  }

  .card__desc {
    font-size: var(--text-sm);
  }

  .card__actions {
    justify-content: flex-start;
  }
}
</style>
