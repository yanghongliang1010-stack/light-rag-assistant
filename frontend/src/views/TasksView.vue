<!--
  QA Core 模块说明：frontend/src/views/TasksView.vue
  模块职责：承载运营控制台的独立业务页面与用户操作流程。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 任务中心：查看本人导入任务的完成步骤、失败环节与可执行操作。 */
import { computed, onMounted, ref } from "vue";

import { api } from "../api/client.js";
import { isSignedIn, notify, openLogin } from "../state/app.js";
import { formatTime } from "../state/session.js";
import AppButton from "../components/ui/AppButton.vue";
import AppCard from "../components/ui/AppCard.vue";
import AppEmpty from "../components/ui/AppEmpty.vue";
import AppFacts from "../components/ui/AppFacts.vue";
import AppTag from "../components/ui/AppTag.vue";

const tasks = ref([]);
const loading = ref(false);
const error = ref("");
const busyTask = ref("");
const readiness = ref({ state: "checking", detail: "" });

const stateTones = {
  pending: "neutral",
  validating: "amber",
  processing: "amber",
  indexing: "amber",
  completed: "olive",
  failed: "brick",
};

const summary = computed(() => {
  if (!isSignedIn.value) return "请先登录管理员账号，再查看任务状态。";
  if (error.value) return error.value;
  if (!tasks.value.length) return "当前没有可显示的导入任务。";
  return `已更新 ${tasks.value.length} 条导入任务。`;
});

async function refresh() {
  if (!isSignedIn.value) {
    openLogin("请先登录管理员账号，再查看任务状态。");
    return;
  }
  loading.value = true;
  error.value = "";
  const [readinessResult, tasksResult] = await Promise.allSettled([api.readiness(), api.importTasks(20)]);
  if (readinessResult.status === "fulfilled") {
    const body = readinessResult.value;
    const isReady = body.status === "ready";
    readiness.value = {
      state: isReady ? "ready" : "warning",
      detail: `${isReady ? "服务已就绪" : "服务尚未就绪"}：${body.components?.[0]?.reason || "未提供原因"}`,
    };
  } else {
    readiness.value = { state: "error", detail: "健康检查暂时不可用。" };
  }
  if (tasksResult.status === "fulfilled") {
    tasks.value = tasksResult.value;
  } else {
    error.value = tasksResult.reason.message;
    tasks.value = [];
  }
  loading.value = false;
}

async function runAction(task, action) {
  busyTask.value = `${task.task_id}:${action}`;
  try {
    await api.importTaskAction(task.task_id, action);
    notify(action === "retry" ? "已重新排队，等待下一次处理。" : "已请求取消该任务。", "success");
    await refresh();
  } catch (failure) {
    notify(failure.message, "error");
  } finally {
    busyTask.value = "";
  }
}

onMounted(() => {
  if (isSignedIn.value) refresh();
});

defineExpose({ refresh });
</script>

<template>
  <div class="view-root">
    <AppCard eyebrow="任务中心" title="导入进度与处理结果" :description="summary">
      <template #actions>
        <AppButton variant="outline" size="sm" :busy="loading" @click="refresh">刷新状态</AppButton>
      </template>

      <div class="tasks__readiness" :class="`is-${readiness.state}`">
        <span class="tasks__dot"></span>
        <span>{{ readiness.detail || "正在检查服务状态…" }}</span>
      </div>
    </AppCard>

    <section v-if="tasks.length" class="tasks__list">
      <article v-for="task in tasks" :key="task.task_id" class="task">
        <header class="task__head">
          <div>
            <h3>{{ task.state_label }}</h3>
            <p class="helper-text mono">{{ task.task_id }}</p>
          </div>
          <div class="task__tags">
            <AppTag :tone="stateTones[task.state] || 'neutral'">第 {{ task.attempt_no }} 次尝试</AppTag>
            <AppTag tone="outline">完成 {{ task.completed_step_count }}/{{ task.total_step_count }}</AppTag>
          </div>
        </header>

        <AppFacts
          :items="[
            { label: '最近完成步骤', value: task.latest_completed_step?.label || '尚未完成步骤' },
            { label: '完成时间', value: formatTime(task.finished_at) },
            { label: '状态更新时间', value: formatTime(task.state_changed_at) },
          ]"
        />

        <div v-if="task.failure_message" class="task__failure">
          <p><strong>失败环节：</strong>{{ task.failed_step || "处理过程" }}</p>
          <p>{{ task.failure_message }}</p>
          <p><strong>建议：</strong>{{ task.recommended_action || "请通过受控流程重新提交。" }}</p>
        </div>

        <div v-if="task.can_retry || task.can_cancel" class="task__actions">
          <AppButton
            v-if="task.can_retry"
            variant="outline"
            size="sm"
            :busy="busyTask === `${task.task_id}:retry`"
            @click="runAction(task, 'retry')"
          >
            重试
          </AppButton>
          <AppButton
            v-if="task.can_cancel"
            variant="danger"
            size="sm"
            :busy="busyTask === `${task.task_id}:cancel`"
            @click="runAction(task, 'cancel')"
          >
            取消
          </AppButton>
        </div>
      </article>
    </section>

    <AppEmpty
      v-else-if="!loading"
      icon="tasks"
      :title="error ? '任务状态暂时不可用' : '暂无导入任务'"
      :tone="error ? 'error' : 'quiet'"
      :description="error || '完成登录后提交一次导入，任务进度会在这里逐条展示。'"
    />
  </div>
</template>

<style scoped>
.tasks__readiness {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-warm);
  color: var(--ink-soft);
  font-size: var(--text-sm);
}

.tasks__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--ink-faint);
}

.tasks__readiness.is-ready {
  border-color: var(--olive-line);
  background: var(--olive-soft);
}

.tasks__readiness.is-ready .tasks__dot {
  background: var(--olive);
}

.tasks__readiness.is-warning {
  border-color: var(--amber-line);
  background: var(--amber-soft);
}

.tasks__readiness.is-warning .tasks__dot {
  background: var(--amber);
}

.tasks__readiness.is-error {
  border-color: var(--brick-line);
  background: var(--brick-soft);
}

.tasks__readiness.is-error .tasks__dot {
  background: var(--brick);
}

.tasks__list {
  display: grid;
  gap: var(--space-4);
}

.task {
  display: grid;
  gap: var(--space-4);
  padding: var(--space-5) var(--space-6);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--surface);
  box-shadow: var(--shadow-hair);
}

.task__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
}

.task__head h3 {
  font-family: var(--font-serif);
  font-size: var(--text-lg);
}

.task__tags {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  justify-content: flex-end;
}

.task__failure {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--brick-line);
  border-radius: var(--radius);
  background: var(--brick-soft);
  color: var(--ink-soft);
  font-size: var(--text-sm);
}

.task__failure p {
  margin: 0;
}

.task__actions {
  display: flex;
  gap: var(--space-2);
}
</style>
