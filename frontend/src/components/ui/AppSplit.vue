<!--
  QA Core 模块说明：frontend/src/components/ui/AppSplit.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/**
 * 可拖动分栏：左右（宽度）或上下（高度）调整，尺寸写入本机偏好。
 *
 * - 指针拖动分隔条调整；双击分隔条恢复默认尺寸；
 * - 分隔条可聚焦，方向键微调、Home/End 直达下限/上限；
 * - 窄屏（stackBelow 以下）自动改为单列堆叠并隐藏分隔条；
 * - 折叠由父级通过 v-if 控制，尺寸仍会记住，展开后回到原大小。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { loadSize, saveSize } from "../../state/layout.js";

const props = defineProps({
  direction: { type: String, default: "horizontal", validator: (v) => ["horizontal", "vertical"].includes(v) },
  storageKey: { type: String, default: "" },
  initial: { type: Number, default: 260 },
  min: { type: Number, default: 180 },
  max: { type: Number, default: 720 },
  /** 哪一侧固定尺寸：first=前一块（默认），second=后一块（如输入区高度）。 */
  sized: { type: String, default: "first", validator: (v) => ["first", "second"].includes(v) },
  stackBelow: { type: Number, default: 1080 },
  /** 折叠固定侧：隐藏该面板与分隔条，展开后回到原尺寸。 */
  collapsed: { type: Boolean, default: false },
});
const emit = defineEmits(["resize"]);

const clamp = (value) => Math.min(props.max, Math.max(props.min, Math.round(value)));
const container = ref(null);
const size = ref(clamp(props.storageKey ? loadSize(props.storageKey, props.initial) : props.initial));
const dragging = ref(false);
const stacked = ref(false);
const step = 16;

const axis = computed(() => (props.direction === "horizontal" ? "x" : "y"));
/** 折叠只作用于固定侧；固定为 second 的面板（如输入区）不允许被折叠隐藏。 */
const isCollapsed = computed(() => props.collapsed && props.sized === "first");
const cursor = computed(() => (props.direction === "horizontal" ? "col-resize" : "row-resize"));

function applySize(next) {
  size.value = clamp(next);
  emit("resize", size.value);
}

function persist() {
  if (props.storageKey) saveSize(props.storageKey, size.value);
}

function onPointerDown(event) {
  if (stacked.value) return;
  dragging.value = true;
  event.target.setPointerCapture?.(event.pointerId);
  window.addEventListener("pointermove", onPointerMove);
  window.addEventListener("pointerup", onPointerUp);
}

function onPointerMove(event) {
  if (!dragging.value || !container.value) return;
  const rect = container.value.getBoundingClientRect();
  if (axis.value === "x") {
    const offset = event.clientX - rect.left;
    applySize(props.sized === "first" ? offset : rect.width - offset);
  } else {
    const offset = event.clientY - rect.top;
    applySize(props.sized === "first" ? offset : rect.height - offset);
  }
}

function onPointerUp() {
  dragging.value = false;
  window.removeEventListener("pointermove", onPointerMove);
  window.removeEventListener("pointerup", onPointerUp);
  persist();
}

function onDividerKeydown(event) {
  const decrease = axis.value === "x" ? "ArrowLeft" : "ArrowUp";
  const increase = axis.value === "x" ? "ArrowRight" : "ArrowDown";
  const direction = props.sized === "first" ? 1 : -1;
  if (event.key === decrease) {
    event.preventDefault();
    applySize(size.value - step * direction);
    persist();
  } else if (event.key === increase) {
    event.preventDefault();
    applySize(size.value + step * direction);
    persist();
  } else if (event.key === "Home") {
    event.preventDefault();
    applySize(props.min);
    persist();
  } else if (event.key === "End") {
    event.preventDefault();
    applySize(props.max);
    persist();
  }
}

function resetSize() {
  applySize(props.initial);
  persist();
}

function measure() {
  stacked.value = window.innerWidth < props.stackBelow;
}

onMounted(() => {
  measure();
  window.addEventListener("resize", measure);
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", measure);
  window.removeEventListener("pointermove", onPointerMove);
  window.removeEventListener("pointerup", onPointerUp);
});

watch(
  () => props.initial,
  (value) => {
    if (!props.storageKey) applySize(value);
  },
);

const sizedStyle = computed(() => {
  if (stacked.value) return {};
  const value = `${size.value}px`;
  return props.sized === "first"
    ? { flex: `0 0 ${value}`, maxWidth: props.direction === "horizontal" ? value : undefined, maxHeight: props.direction === "vertical" ? value : undefined }
    : { flex: `0 0 ${value}`, maxWidth: props.direction === "horizontal" ? value : undefined, maxHeight: props.direction === "vertical" ? value : undefined };
});
</script>

<template>
  <div
    ref="container"
    class="split"
    :class="[
      `split--${direction}`,
      { 'is-stacked': stacked, 'is-dragging': dragging, 'is-collapsed': isCollapsed },
    ]"
  >
    <div
      v-show="!isCollapsed"
      class="split__pane"
      :class="{ 'split__pane--sized': sized === 'first' }"
      :style="sized === 'first' ? sizedStyle : undefined"
    >
      <slot name="first" />
    </div>

    <div
      v-if="!stacked && !isCollapsed"
      class="split__divider"
      role="separator"
      tabindex="0"
      :aria-orientation="direction === 'horizontal' ? 'vertical' : 'horizontal'"
      :aria-valuenow="size"
      :aria-valuemin="min"
      :aria-valuemax="max"
      :style="{ cursor }"
      :title="`拖动调整大小；双击恢复默认；方向键微调（当前 ${size}px）`"
      @pointerdown="onPointerDown"
      @dblclick="resetSize"
      @keydown="onDividerKeydown"
    >
      <span class="split__grip" aria-hidden="true"></span>
    </div>

    <div class="split__pane" :class="{ 'split__pane--sized': sized === 'second' }" :style="sized === 'second' ? sizedStyle : undefined">
      <slot name="second" />
    </div>
  </div>
</template>

<style scoped>
.split {
  display: flex;
  min-width: 0;
  min-height: 0;
  width: 100%;
}

.split--horizontal {
  flex-direction: row;
}

.split--vertical {
  flex-direction: column;
}

.split.is-stacked {
  flex-direction: column;
  gap: var(--space-4);
}

.split__pane {
  min-width: 0;
  min-height: 0;
  flex: 1 1 0;
}

/* 未固定尺寸的一侧负责吸收剩余空间 */
.split--horizontal .split__pane:not(.split__pane--sized) {
  overflow: hidden;
}

.split--vertical .split__pane:not(.split__pane--sized) {
  overflow: hidden;
}

/* Stacked panels must occupy their content height. A zero flex basis makes the
   directory overflow into the detail panel and intercept its controls. */
.split.is-stacked > .split__pane {
  flex: 0 0 auto;
  max-width: none;
  max-height: none;
  overflow: visible;
}

.split__divider {
  position: relative;
  flex: 0 0 7px;
  align-self: stretch;
  border: 0;
  background: transparent;
  transition: background var(--dur) var(--ease);
}

.split--vertical .split__divider {
  flex-basis: 7px;
  width: 100%;
  height: 7px;
}

.split__divider::before {
  content: "";
  position: absolute;
  inset: 0;
  margin: auto;
  background: var(--line);
  transition: background var(--dur) var(--ease);
}

.split--horizontal .split__divider::before {
  width: 1px;
  height: 100%;
}

.split--vertical .split__divider::before {
  width: 100%;
  height: 1px;
}

.split__divider:hover::before,
.split__divider:focus-visible::before,
.split.is-dragging .split__divider::before {
  background: var(--seal);
}

.split__grip {
  position: absolute;
  inset: 0;
  margin: auto;
  width: 3px;
  height: 26px;
  border-radius: var(--radius-pill);
  background: var(--line-strong);
  opacity: 0;
  transition: opacity var(--dur) var(--ease);
}

.split--vertical .split__grip {
  width: 26px;
  height: 3px;
}

.split__divider:hover .split__grip,
.split__divider:focus-visible .split__grip,
.split.is-dragging .split__grip {
  opacity: 1;
  background: var(--seal);
}

.split.is-dragging {
  user-select: none;
  cursor: v-bind(cursor);
}
</style>
