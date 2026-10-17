<!--
  QA Core 模块说明：frontend/src/components/ui/AppFileDrop.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 文件选择区：支持点击与拖放，展示已选文件名与大小，便于核对。 */
import { ref } from "vue";

import AppIcon from "./AppIcon.vue";

const props = defineProps({
  label: { type: String, required: true },
  accept: { type: String, default: "" },
  required: { type: Boolean, default: false },
  file: { type: Object, default: null },
  hint: { type: String, default: "" },
});
const emit = defineEmits(["select"]);

const dragging = ref(false);
const input = ref(null);

function acceptFile(candidate) {
  if (!candidate) return;
  if (props.accept) {
    const suffixes = props.accept.split(",").map((item) => item.trim().toLowerCase());
    const name = candidate.name.toLowerCase();
    const matched = suffixes.some((suffix) => suffix && name.endsWith(suffix.replace("text/", ".")));
    if (!matched) {
      emit("select", null, `文件类型不符合要求：仅接受 ${props.accept}`);
      return;
    }
  }
  emit("select", candidate, "");
}

function onDrop(event) {
  dragging.value = false;
  const candidate = event.dataTransfer?.files?.[0];
  acceptFile(candidate);
}

function formatSize(bytes) {
  if (!Number.isFinite(bytes)) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
</script>

<template>
  <div
    class="filedrop"
    :class="{ 'is-dragging': dragging, 'is-filled': Boolean(file) }"
    @dragover.prevent="dragging = true"
    @dragleave.prevent="dragging = false"
    @drop.prevent="onDrop"
  >
    <div class="filedrop__head">
      <p class="filedrop__label">
        {{ label }}
        <span v-if="required" class="filedrop__required">必填</span>
      </p>
      <button class="filedrop__action" type="button" @click="input.click()">
        <AppIcon name="import" :size="14" />
        {{ file ? "重新选择" : "选择文件" }}
      </button>
    </div>
    <p v-if="file" class="filedrop__file">
      <AppIcon name="check" :size="13" />
      <span class="filedrop__name">{{ file.name }}</span>
      <span class="filedrop__size">{{ formatSize(file.size) }}</span>
    </p>
    <p v-else class="filedrop__hint">{{ hint || "点击选择，或把文件拖到这里。" }}</p>
    <input
      ref="input"
      class="sr-only"
      type="file"
      :accept="accept"
      @change="acceptFile($event.target.files?.[0])"
    />
  </div>
</template>

<style scoped>
.filedrop {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-4);
  border: 1px dashed var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface-warm);
  transition: border-color var(--dur) var(--ease), background var(--dur) var(--ease);
}

.filedrop.is-dragging {
  border-color: var(--seal);
  background: var(--seal-wash);
}

.filedrop.is-filled {
  border-style: solid;
  border-color: var(--olive-line);
  background: var(--olive-soft);
}

.filedrop__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
}

.filedrop__label {
  display: flex;
  align-items: baseline;
  gap: var(--space-2);
  margin: 0;
  color: var(--ink-soft);
  font-size: var(--text-sm);
  font-weight: 600;
}

.filedrop__required {
  color: var(--ink-faint);
  font-size: var(--text-xs);
  font-weight: 500;
}

.filedrop__action {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  min-height: 28px;
  padding: 0 var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--ink-soft);
  font-size: var(--text-sm);
  font-weight: 550;
}

.filedrop__action:hover {
  border-color: var(--seal-line);
  color: var(--ink);
}

.filedrop__file {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
  color: var(--olive);
  font-size: var(--text-sm);
}

.filedrop__name {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--ink);
  font-family: var(--font-mono);
}

.filedrop__size {
  color: var(--ink-muted);
}

.filedrop__hint {
  margin: 0;
  color: var(--ink-muted);
  font-size: var(--text-sm);
}
</style>
