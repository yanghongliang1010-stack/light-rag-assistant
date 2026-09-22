<!--
  QA Core 模块说明：frontend/src/components/ui/AppDialog.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 通用对话框：原生 <dialog> 承载焦点管理与 Esc，样式统一。 */
import { ref, watch } from "vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  title: { type: String, default: "" },
  eyebrow: { type: String, default: "" },
  description: { type: String, default: "" },
  width: { type: String, default: "440px" },
});
const emit = defineEmits(["close"]);

const dialog = ref(null);

watch(
  () => props.open,
  (isOpen) => {
    const element = dialog.value;
    if (!element) return;
    if (isOpen && !element.open) element.showModal();
    if (!isOpen && element.open) element.close();
  },
);

function handleCancel(event) {
  event.preventDefault();
  emit("close");
}

function handleClick(event) {
  // 点击遮罩（dialog 元素本身）时关闭，点击内容区不关闭。
  if (event.target === dialog.value) emit("close");
}
</script>

<template>
  <dialog
    ref="dialog"
    class="dialog"
    :style="`--dialog-width: ${width}`"
    @cancel="handleCancel"
    @click="handleClick"
  >
    <div class="dialog__panel">
      <header class="dialog__head">
        <div>
          <p v-if="eyebrow" class="eyebrow">{{ eyebrow }}</p>
          <h2>{{ title }}</h2>
          <p v-if="description" class="dialog__desc">{{ description }}</p>
        </div>
        <button class="dialog__close" type="button" aria-label="关闭" @click="emit('close')">×</button>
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
.dialog {
  width: min(var(--dialog-width), calc(100vw - var(--space-7)));
  padding: 0;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-lg);
  background: var(--surface);
  color: var(--ink);
  box-shadow: var(--shadow-pop);
}

.dialog::backdrop {
  background: rgba(43, 30, 20, 0.34);
  backdrop-filter: blur(1.5px);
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
  font-family: var(--font-serif);
  font-size: var(--text-xl);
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
