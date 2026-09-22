<!--
  QA Core 模块说明：frontend/src/components/ui/AppToaster.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 轻提示：右下角堆叠，自动消失，可手动关闭。 */
import { appState, dismissToast } from "../../state/app.js";
import AppIcon from "./AppIcon.vue";

const ICONS = { info: "info", success: "check", warning: "alert", error: "alert" };
</script>

<template>
  <div class="toaster" role="status" aria-live="polite">
    <TransitionGroup name="toast">
      <div v-for="toast in appState.toasts" :key="toast.id" class="toast" :class="`toast--${toast.tone}`">
        <AppIcon :name="ICONS[toast.tone] || 'info'" :size="15" />
        <p class="toast__text">{{ toast.message }}</p>
        <button class="toast__close" type="button" aria-label="关闭提示" @click="dismissToast(toast.id)">
          <AppIcon name="close" :size="13" />
        </button>
      </div>
    </TransitionGroup>
  </div>
</template>

<style scoped>
.toaster {
  position: fixed;
  right: var(--space-5);
  bottom: var(--space-5);
  z-index: 60;
  display: grid;
  gap: var(--space-2);
  max-width: min(420px, calc(100vw - var(--space-7)));
  pointer-events: none;
}

.toast {
  display: flex;
  align-items: flex-start;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-3) var(--space-3) var(--space-4);
  border: 1px solid var(--line-strong);
  border-left-width: 3px;
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-pop);
  pointer-events: auto;
}

.toast__text {
  flex: 1 1 auto;
  margin: 0;
  color: var(--ink-soft);
  font-size: var(--text-sm);
  line-height: var(--leading-snug);
  overflow-wrap: anywhere;
}

.toast__close {
  flex: 0 0 auto;
  display: grid;
  place-items: center;
  width: 22px;
  height: 22px;
  border-radius: var(--radius-sm);
  color: var(--ink-muted);
}

.toast__close:hover {
  background: var(--surface-hover);
  color: var(--ink);
}

.toast--info {
  border-left-color: var(--ink-faint);
}

.toast--success {
  border-left-color: var(--olive);
}

.toast--warning {
  border-left-color: var(--amber);
}

.toast--error {
  border-left-color: var(--brick);
}

.toast--error .toast__text {
  color: var(--brick);
}

.toast-enter-active,
.toast-leave-active {
  transition: opacity var(--dur) var(--ease), transform var(--dur) var(--ease);
}

.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translateY(6px);
}
</style>
