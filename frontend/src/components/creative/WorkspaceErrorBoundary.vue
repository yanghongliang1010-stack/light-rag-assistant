<script setup>
import { onErrorCaptured, watch } from "vue";
import { appState, setView } from "../../state/app.js";
import {
  frontendFault,
  captureFrontendFault,
  clearFrontendFault,
} from "../../state/frontend-errors.js";
import AppButton from "../ui/AppButton.vue";
onErrorCaptured(() => {
  captureFrontendFault("component");
  return false;
});
watch(() => [appState.view, appState.authEpoch], clearFrontendFault);
function reload() {
  globalThis.location.reload();
}
</script>
<template>
  <div class="workspace-boundary">
    <section
      v-if="frontendFault.active"
      class="workspace-boundary__error"
      role="alert"
    >
      <h2>当前页面暂时无法完成操作</h2>
      <p>请重新载入页面。提交中的任务先查看记录，避免重复提交。</p>
      <small>异常编号：{{ frontendFault.id }}</small>
      <div>
        <AppButton variant="primary" @click="reload">重新载入页面</AppButton
        ><AppButton variant="outline" @click="setView('tasks')"
          >查看任务</AppButton
        >
      </div>
    </section>
    <slot v-else />
  </div>
</template>
<style scoped>
.workspace-boundary {
  display: contents;
}
.workspace-boundary__error {
  margin: 24px;
  padding: 24px;
  border: 1px solid var(--brick-line);
  border-radius: 8px;
  background: var(--surface);
  display: grid;
  gap: 14px;
}
.workspace-boundary__error h2 {
  font-size: 17px;
  margin: 0;
}
.workspace-boundary__error p,
.workspace-boundary__error small {
  font-size: 12px;
  color: var(--ink-muted);
  margin: 0;
}
.workspace-boundary__error > div {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}
</style>
