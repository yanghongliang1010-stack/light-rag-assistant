<!--
  QA Core 模块说明：frontend/src/components/ui/AppField.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 表单字段：标签常驻可见（不以占位符替代标签），支持提示与错误行。 */
import { useId } from "vue";

defineProps({
  label: { type: String, required: true },
  hint: { type: String, default: "" },
  error: { type: String, default: "" },
  required: { type: Boolean, default: false },
  inline: { type: Boolean, default: false },
});

const id = useId();
</script>

<template>
  <div class="field" :class="{ 'field--inline': inline, 'is-invalid': Boolean(error) }">
    <label class="field__label" :for="id">
      {{ label }}
      <span v-if="required" class="field__required" aria-hidden="true">必填</span>
    </label>
    <div class="field__control">
      <slot :id="id" :invalid="Boolean(error)" :described-by="hint || error ? `${id}-note` : undefined" />
    </div>
    <p v-if="error" :id="`${id}-note`" class="field__note field__note--error" role="alert">{{ error }}</p>
    <p v-else-if="hint" :id="`${id}-note`" class="field__note">{{ hint }}</p>
  </div>
</template>

<style scoped>
.field {
  display: grid;
  align-content: start;
  gap: var(--space-2);
  min-width: 0;
}

.field--inline {
  grid-template-columns: minmax(96px, auto) minmax(0, 1fr);
  align-items: center;
}

.field__label {
  display: flex;
  align-items: baseline;
  gap: var(--space-2);
  color: var(--ink-soft);
  font-size: var(--text-sm);
  font-weight: 600;
}

.field__required {
  color: var(--ink-faint);
  font-size: var(--text-xs);
  font-weight: 500;
}

.field__note {
  margin: 0;
  color: var(--ink-muted);
  font-size: var(--text-sm);
  line-height: var(--leading-snug);
}

.field__note--error {
  color: var(--brick);
}

.field :deep(input),
.field :deep(select),
.field :deep(textarea) {
  width: 100%;
  min-height: 40px;
  padding: 9px var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface);
  color: var(--ink);
  transition: border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease);
}

.field :deep(textarea) {
  min-height: 96px;
  line-height: var(--leading-snug);
  resize: vertical;
}

.field :deep(input:focus),
.field :deep(select:focus),
.field :deep(textarea:focus) {
  outline: none;
  border-color: var(--seal);
  box-shadow: var(--focus-ring);
}

.field :deep(input:disabled),
.field :deep(select:disabled),
.field :deep(textarea:disabled) {
  background: var(--surface-sunk);
  color: var(--ink-muted);
}

.field.is-invalid :deep(input),
.field.is-invalid :deep(select),
.field.is-invalid :deep(textarea) {
  border-color: var(--brick-line);
}
</style>
