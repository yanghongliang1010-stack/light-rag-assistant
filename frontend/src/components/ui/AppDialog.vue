<!--
  QA Core 模块说明：frontend/src/components/ui/AppDialog.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 通用对话框：原生 <dialog> 承载焦点管理与 Esc，样式统一。 */
import { onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import AppIcon from "./AppIcon.vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, default: "" },
  eyebrow: { type: String, default: "" },
  description: { type: String, default: "" },
  width: { type: String, default: "440px" },
  dismissible: { type: Boolean, default: true },
  placement: { type: String, default: 'center' },
});
const emit = defineEmits(["close"]);

const dialog = ref(null);
const headingId = useId();
function requestClose() { if (props.dismissible) emit("close"); }
function closeForNavigation() { if (dialog.value?.open) requestClose(); }
function closeForAnotherDialog(event) { if (event.detail !== dialog.value && dialog.value?.open) requestClose(); }
onMounted(() => {
  window.addEventListener("qa-core:workspace-navigation", closeForNavigation);
  window.addEventListener("qa-core:dialog-open", closeForAnotherDialog);
});
onBeforeUnmount(() => {
  window.removeEventListener("qa-core:workspace-navigation", closeForNavigation);
  window.removeEventListener("qa-core:dialog-open", closeForAnotherDialog);
  dialog.value?.close();
});

watch(
  () => [props.open, dialog.value],
  ([isOpen, element]) => {
    if (!element) return;
    if (isOpen && !element.open) {
      window.dispatchEvent(new CustomEvent("qa-core:dialog-open", { detail: element }));
      element.showModal();
    }
    if (!isOpen && element.open) element.close();
  },
  { flush: "post", immediate: true },
);

function handleCancel(event) {
  event.preventDefault();
  requestClose();
}

function handleClick(event) {
  // 点击遮罩（dialog 元素本身）时关闭，点击内容区不关闭。
  if (event.target === dialog.value) requestClose();
}
</script>

<template>
  <dialog
    ref="dialog"
    class="dialog"
    :class="{'dialog--side':placement==='side'}"
    :aria-labelledby="headingId"
    :style="`--dialog-width: ${width}`"
    @cancel="handleCancel"
    @click="handleClick"
  >
    <div class="dialog__panel">
      <header class="dialog__head">
        <div>
          <h2 :id="headingId">{{ title }}</h2>
          <p v-if="description" class="dialog__desc">{{ description }}</p>
        </div>
        <button class="dialog__close" type="button" aria-label="关闭" :disabled="!dismissible" @click="requestClose"><AppIcon name="close" :size="18" /></button>
      </header>
      <div class="dialog__body">
        <slot />
      </div>
      <footer v-if="$slots.footer" class="dialog__footer">
        <slot name="footer" />
      </footer>
    </div>
  </dialog>
</template>

<style scoped>
.dialog--side{position:fixed;inset:24px 24px 24px auto;margin:0;height:calc(100dvh - 48px);max-height:none;overflow:hidden;width:min(var(--dialog-width),calc(100vw - 48px));}
.dialog--side .dialog__panel{display:flex;flex-direction:column;height:100%;padding:22px;gap:18px;}
.dialog--side .dialog__head{flex-shrink:0;padding-bottom:16px;border-bottom:1px solid var(--line-soft);}
.dialog--side .dialog__body{flex:1;overflow:auto;min-height:0;align-content:start;}
.dialog--side .dialog__footer{flex-shrink:0;}
@media(max-width:600px){.dialog--side{inset:12px;width:calc(100vw - 24px);height:calc(100dvh - 24px)}.dialog--side .dialog__panel{padding:18px}}
.dialog {
  width: min(var(--dialog-width), calc(100vw - var(--space-7)));
  max-height: calc(100dvh - 40px);
  overflow: auto;
  overscroll-behavior: contain;
  padding: 0;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-lg);
  background: var(--surface);
  color: var(--ink);
  box-shadow: var(--shadow-pop);
}

/* 浮层：纸页从灯下抬起，背景压暗到可聚焦但不发蓝。 */
.dialog::backdrop {
  background: rgba(27, 26, 23, 0.42);
  backdrop-filter: blur(2px);
}

.dialog[open] {
  animation: dialog-in var(--dur) var(--ease) both;
}

@keyframes dialog-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }

  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.dialog__panel {
  padding: var(--space-5) var(--space-6) var(--space-6);
  display: grid;
  gap: var(--space-4);
}

.dialog__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
}

.dialog__head h2 {
  font-size: var(--text-xl);
  font-weight: 700;
}

.dialog__desc {
  margin: var(--space-2) 0 0;
  color: var(--ink-muted);
  font-size: var(--text-sm);
  line-height: var(--leading-snug);
}

.dialog__close {
  flex: 0 0 auto;
  width: 30px;
  height: 30px;
  display: grid;
  place-items: center;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  color: var(--ink-muted);
  font-size: 19px;
  line-height: 1;
}

.dialog__close:hover {
  background: var(--surface-hover);
  color: var(--ink);
}

.dialog__body {
  display: grid;
  gap: var(--space-4);
}

.dialog__footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--space-2);
  padding-top: var(--space-4);
  border-top: 1px solid var(--line-soft);
}
</style>
