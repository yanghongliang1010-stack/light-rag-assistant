<!--
  QA Core 模块说明：frontend/src/components/ui/AppButton.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 统一按钮：四种语气、两种尺寸，忙碌态自动禁用并保留宽度。 */
defineProps({
  variant: {
    type: String,
    default: "outline",
    validator: (value) => ["primary", "outline", "ghost", "quiet", "danger"].includes(value),
  },
  size: { type: String, default: "md", validator: (value) => ["sm", "md"].includes(value) },
  busy: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  type: { type: String, default: "button" },
  block: { type: Boolean, default: false },
  iconOnly: { type: Boolean, default: false },
});
</script>

<template>
  <button
    class="btn"
    :class="[`btn--${variant}`, `btn--${size}`, { 'is-block': block, 'is-icon': iconOnly, 'is-busy': busy }]"
    :type="type"
    :disabled="disabled || busy"
    :aria-busy="busy ? 'true' : 'false'"
  >
    <span v-if="busy" class="btn__spinner" aria-hidden="true"></span>
    <slot />
  </button>
</template>

<style scoped>
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  min-height: 36px;
  padding: 0 var(--space-4);
  border: 1px solid transparent;
  border-radius: var(--radius);
  font-size: var(--text-base);
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
  transition: background var(--dur) var(--ease), border-color var(--dur) var(--ease),
    color var(--dur) var(--ease);
}

.btn--sm {
  min-height: 30px;
  padding: 0 var(--space-3);
  font-size: var(--text-sm);
}

.btn.is-block {
  width: 100%;
}

.btn.is-icon {
  padding: 0;
  width: 36px;
}

.btn.is-icon.btn--sm {
  width: 30px;
}

.btn--primary {
  background: var(--seal-solid);
  border-color: var(--seal-solid);
  color: var(--seal-ink);
}

.btn--primary:hover:not(:disabled) {
  background: var(--seal-deep);
  border-color: var(--seal-deep);
}

/* 落章：主操作按下时像印章落定——从略微浮起处压下并归于平整。 */
.btn--primary:active:not(:disabled) {
  animation: btn-stamp var(--dur) var(--ease-stamp);
}

@keyframes btn-stamp {
  0% {
    transform: scale(1.045);
  }

  100% {
    transform: scale(1);
  }
}

.btn--outline {
  background: var(--surface);
  border-color: var(--line-strong);
  color: var(--ink-soft);
}

.btn--outline:hover:not(:disabled) {
  border-color: var(--seal-line);
  background: var(--surface-hover);
  color: var(--ink);
}

.btn--ghost {
  background: transparent;
  border-color: transparent;
  color: var(--ink-soft);
}

.btn--ghost:hover:not(:disabled) {
  background: var(--surface-hover);
  color: var(--ink);
}

.btn--quiet {
  background: transparent;
  border-color: transparent;
  color: var(--seal-deep);
  padding-left: var(--space-2);
  padding-right: var(--space-2);
  font-weight: 500;
}

.btn--quiet:hover:not(:disabled) {
  color: var(--seal);
  background: var(--seal-wash);
}

.btn--danger {
  background: var(--surface);
  border-color: var(--brick-line);
  color: var(--brick);
}

.btn--danger:hover:not(:disabled) {
  background: var(--brick-soft);
}

.btn:disabled {
  opacity: 0.55;
}

.btn__spinner {
  width: 11px;
  height: 11px;
  border: 1.6px solid currentColor;
  border-right-color: transparent;
  border-radius: 50%;
  animation: btn-spin 720ms linear infinite;
}

@keyframes btn-spin {
  to {
    transform: rotate(360deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .btn__spinner {
    animation-duration: 1600ms;
  }
}
</style>
