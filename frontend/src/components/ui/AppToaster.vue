<!--
  QA Core 模块说明：frontend/src/components/ui/AppToaster.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 轻提示：占用独立消息行，自动消失，可手动关闭，不遮挡工作区。 */
import { appState, dismissToast } from "../../state/app.js";
import AppIcon from "./AppIcon.vue";

const ICONS = { info: "info", success: "check", warning: "alert", error: "alert" };
</script>

<template>
  <div class="toaster" :class="{ 'is-visible': appState.toasts.length > 0 }" role="status" aria-live="polite">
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
.toaster { grid-column: 2; grid-row: 2; position: relative; z-index: 10; display: flex; flex-wrap: wrap; gap: 8px; min-height: 0; max-height: 112px; overflow: auto; background: var(--surface); padding: 0 28px; }
.toaster.is-visible { padding-block: 8px; border-bottom: 1px solid var(--line-soft); }
.toast { display: flex; align-items: center; gap: 8px; padding: 7px 10px; border: 1px solid var(--line-soft); border-radius: 5px; background: var(--paper); max-width: 640px; }
.toast__text { flex: 1; margin: 0; color: var(--ink-soft); font-size: 12px; line-height: 1.45; overflow-wrap: anywhere; }
.toast__close { display: grid; place-items: center; flex-shrink: 0; width: 24px; height: 24px; border-radius: 4px; color: var(--ink-muted); }
.toast__close:hover { background: var(--surface-hover); }
.toast--success > svg { color: var(--olive); }.toast--warning > svg { color: var(--amber); }.toast--error > svg,.toast--error .toast__text { color: var(--brick); }
.toast-enter-active,.toast-leave-active { transition: opacity var(--dur); }.toast-enter-from,.toast-leave-to { opacity: 0; }
</style>
