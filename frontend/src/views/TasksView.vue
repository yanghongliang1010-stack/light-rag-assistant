<!--
  QA Core 模块说明：frontend/src/views/TasksView.vue
  模块职责：按状态查看本人最近的导入任务，并执行服务允许的取消或重试。
  使用边界：只展示当前账号最近 20 条任务，不代表全部历史任务。
-->
<script setup>
import RunPanel from '../components/creative/RunPanel.vue';
/** 任务列表：请求合并、授权代次隔离和按可见性暂停的轮询。 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { api } from "../api/client.js";
import { appState, isSignedIn, notify, openLogin, setView } from "../state/app.js";
import { formatTime } from "../state/session.js";
import { isReadinessReport, readinessSummary } from "../state/readiness.js";
import * as catalogTasks from "../state/catalog-tasks.js";
import {openCatalogBatch} from '../state/catalog-workspace.js';
import AppButton from "../components/ui/AppButton.vue";
import AppCard from "../components/ui/AppCard.vue";
import AppEmpty from "../components/ui/AppEmpty.vue";
import AppFacts from "../components/ui/AppFacts.vue";
import AppTag from "../components/ui/AppTag.vue";

const tasks = ref([]);
const loading = ref(false);
const loaded = ref(false);
const error = ref("");
const busyTask = ref("");
const taskFilter = ref("all");
const taskPage = ref(0);
const taskHasNext = ref(false);
const taskQuery = ref("");
const appliedTaskQuery = ref("");
const readiness = ref({ state: "checking", detail: "" });
const taskFilters = [
  { value: "all", label: "全部" },
  { value: "active", label: "处理中" },
  { value: "completed", label: "已完成" },
  { value: "failed", label: "失败" },
  { value: "cancelled", label: "取消" },
];
const counts = computed(() => catalogTasks.taskCounts(tasks.value));
const visibleTasks = computed(() => catalogTasks.selectTasks(tasks.value, taskFilter.value));
const summary = computed(() => {
  if (!loaded.value) return "";
  return (error.value ? "上次结果 · " : "") + "第 " + (taskPage.value + 1) + " 页 · " + tasks.value.length + " 条任务（每页最多 20 条）"
    + (counts.value.active ? " · 处理中每 3 秒更新" : "");
});
let refreshPromise = null;
let refreshEpoch = null;
let refreshTimer;
let actionSequence = 0;
let disposed = false;

function scheduleRefresh() {
  clearTimeout(refreshTimer);
  if (disposed || !isSignedIn.value || document.hidden || appState.view !== "tasks" || !counts.value.active) return;
  refreshTimer = setTimeout(() => refresh(), 3000);
}

function refresh({ afterPending = false } = {}) {
  if (disposed) return Promise.resolve();
  const epoch = appState.authEpoch;
  if (refreshPromise && refreshEpoch === epoch) {
    return afterPending ? refreshPromise.then(() => {
      if (!disposed && epoch === appState.authEpoch) return refresh();
    }) : refreshPromise;
  }
  refreshEpoch = epoch;
  const request = loadTasks().finally(() => {
    if (refreshPromise !== request) return;
    refreshPromise = null;
    scheduleRefresh();
  });
  refreshPromise = request;
  return request;
}

const stateTones = {
  pending: "neutral",
  validating: "amber",
  processing: "amber",
  indexing: "amber",
  completed: "olive",
  failed: "brick",
};
function stateTone(task) {
  return catalogTasks.taskGroup(task) === "cancelled" ? "neutral" : stateTones[task.state] || "neutral";
}

async function loadTasks() {
  if (!isSignedIn.value) {
    openLogin("请先登录管理员账号，再查看任务状态。");
    return;
  }
  loading.value = true;
  const epoch = appState.authEpoch;
  error.value = "";
  try {
    const requestedPage = taskPage.value, requestedFilter = taskFilter.value, requestedQuery = appliedTaskQuery.value;
    const [readinessResult, tasksResult] = await Promise.allSettled([api.readiness(), api.importTasks(21, {offset: requestedPage * 20, state: requestedFilter, query: requestedQuery})]);
    if (disposed || epoch !== appState.authEpoch) return;
    if (requestedPage !== taskPage.value || requestedFilter !== taskFilter.value || requestedQuery !== appliedTaskQuery.value) return;
    if (readinessResult.status === "fulfilled" && isReadinessReport(readinessResult.value)) {
      const body = readinessResult.value;
      const isReady = body.status === "ready";
      readiness.value = {
        state: isReady ? "ready" : "warning",
        detail: isReady ? "" : "导入服务未就绪：" + readinessSummary(body),
      };
    } else {
      readiness.value = {
        state: "error",
        detail: readinessResult.status === "rejected"
          ? readinessResult.reason?.message || "服务状态读取失败。请刷新状态。"
          : "服务状态返回格式错误，请刷新状态。",
      };
    }
    if (tasksResult.status === "fulfilled" && Array.isArray(tasksResult.value)
      && tasksResult.value.every(task => task && typeof task.task_id === "string" && typeof task.state === "string" && typeof task.state_label === "string")) {
      taskHasNext.value = tasksResult.value.length > 20;
      tasks.value = tasksResult.value.slice(0, 20);
      loaded.value = true;
    } else {
      error.value = tasksResult.status === "rejected"
        ? tasksResult.reason?.message || "任务读取失败，请刷新状态。"
        : "任务列表返回格式错误，请刷新状态。";
    }
  } finally {
    if (!disposed && epoch === appState.authEpoch) loading.value = false;
  }
}

async function runAction(task, action) {
  if (disposed || busyTask.value) return;
  if (!isSignedIn.value) {
    openLogin("请先登录管理员账号，再处理导入任务。");
    return;
  }
  if ((action !== "retry" && action !== "cancel") || !(action === "retry" ? task.can_retry : task.can_cancel)) return;
  const sequence = ++actionSequence;
  busyTask.value = task.task_id + ":" + action;
  const epoch = appState.authEpoch;
  try {
    await api.importTaskAction(task.task_id, action);
    if (disposed || epoch !== appState.authEpoch || sequence !== actionSequence) return;
    notify(action === "retry" ? "任务已重新排队。" : "已请求取消任务。", "success");
    await refresh({ afterPending: true });
  } catch (failure) {
    if (!disposed && epoch === appState.authEpoch && sequence === actionSequence) {
      notify(failure?.message || "任务操作失败，请刷新状态后重试。", "error");
    }
  } finally {
    if (epoch === appState.authEpoch && sequence === actionSequence) busyTask.value = "";
  }
}

function onVisibilityChange() {
  if (!document.hidden && appState.view === "tasks") refresh();
  else scheduleRefresh();
}

onMounted(() => {
  if (isSignedIn.value) refresh();
  document.addEventListener("visibilitychange", onVisibilityChange);
});

watch(() => taskFilter.value, () => { taskPage.value = 0; refresh({afterPending: true}); });

function changeTaskPage(direction = 0) {
  if (loading.value) return;
  taskPage.value = Math.max(0, taskPage.value + direction);
  refresh();
}

function searchTasks() {
  appliedTaskQuery.value = taskQuery.value.trim();
  taskPage.value = 0;
  refresh({afterPending: true});
}
watch(() => appState.view, (view) => {
  if (view === "tasks") refresh({ afterPending: true });
  else scheduleRefresh();
});
watch(() => appState.authEpoch, () => {
  ++actionSequence;
  clearTimeout(refreshTimer);
  refreshPromise = null;
  tasks.value = [];
  loaded.value = false;
  error.value = "";
  busyTask.value = "";
  loading.value = false;
  taskFilter.value = "all";
  readiness.value = { state: "checking", detail: "" };
  if (isSignedIn.value && appState.view === "tasks") refresh();
});
onBeforeUnmount(() => {
  disposed = true;
  ++actionSequence;
  clearTimeout(refreshTimer);
  document.removeEventListener("visibilitychange", onVisibilityChange);
});
defineExpose({ refresh });
</script>

<template>
  <div class="view-root">
    <section class="creative-section"><RunPanel compact/></section>
    <AppCard title="导入任务" :description="summary">
      <template #actions>
        <AppButton variant="outline" size="sm" :busy="loading" @click="refresh">刷新状态</AppButton>
      </template>

      <div v-if="readiness.detail" class="tasks__readiness" :class="'is-' + readiness.state" role="status">
        <span class="tasks__dot" aria-hidden="true"></span>
        <span>{{ readiness.detail }}</span>
      </div>
      <p v-if="error && loaded" class="tasks__error" role="alert">刷新失败：{{ error }}</p>
      <div v-if="loaded" class="tasks__filters" role="group" aria-label="最近任务状态筛选">
        <button
          v-for="filter in taskFilters"
          :key="filter.value"
          type="button"
          class="tasks__filter"
          :aria-pressed="taskFilter === filter.value"
          @click="taskFilter = filter.value"
        >
          {{ filter.label }}
        </button>
      </div>
      <form class="tasks__search" @submit.prevent="searchTasks"><label for="task-history-query" class="sr-only">查找任务或批次编号</label><input id="task-history-query" v-model="taskQuery" type="search" maxlength="128" placeholder="任务或批次编号" /><AppButton variant="outline" size="sm" :disabled="loading" type="submit">查找任务</AppButton></form>

      <div v-if="loading && !loaded" class="tasks__initial" role="status">
        <p>正在读取导入任务…</p>
        <div class="tasks__skeleton" aria-hidden="true"><span></span><span></span></div>
      </div>

      <section v-else-if="visibleTasks.length" class="tasks__list" aria-label="最近导入任务">
        <article v-for="task in visibleTasks" :key="task.task_id" class="task">
          <header class="task__head">
            <div class="task__identity">
              <h3>{{ task.state_label }}</h3>
              <span class="task__id" :title="task.task_id">{{ catalogTasks.taskIdentifier(task, tasks) }}</span>
            </div>
            <div class="task__tags">
              <AppTag v-if="task.attempt_no > 1" :tone="stateTone(task)">第 {{ task.attempt_no }} 次处理</AppTag>
              <AppTag :tone="stateTone(task)">完成 {{ task.completed_step_count }}/{{ task.total_step_count }}</AppTag>
            </div>
          </header>

          <AppFacts :items="[
            { label: '最近完成步骤', value: task.latest_completed_step?.label || '尚未完成步骤' },
            { label: '状态更新时间', value: formatTime(task.state_changed_at) },
          ]" />

          <div v-if="task.failure_message" class="task__failure" :class="{ 'task__failure--cancelled': catalogTasks.taskGroup(task) === 'cancelled' }">
            <p v-if="catalogTasks.taskGroup(task) !== 'cancelled'"><strong>失败环节：</strong>{{ task.failed_step || "处理过程" }}</p>
            <p>{{ task.failure_message }}</p>
            <p v-if="catalogTasks.taskGroup(task) !== 'cancelled'"><strong>下一步：</strong>{{ task.recommended_action || "在数据导入中检查文件后重新提交。" }}</p>
          </div>

          <div class="task__footer">
            <details class="task__details">
              <summary>任务详情</summary>
              <AppFacts :items="[
                { label: '任务编号', value: task.task_id },
                { label: '批次编号', value: task.batch_id },
                ...(task.finished_at ? [{ label: '完成时间', value: formatTime(task.finished_at) }] : []),
              ]" />
            </details>
            <div v-if="task.can_retry || task.can_cancel || (task.target_module==='catalog'&&task.state==='completed')" class="task__actions">
              <AppButton v-if="task.target_module==='catalog'&&task.state==='completed'" variant="outline" size="sm" @click="openCatalogBatch(task.batch_id)">查看商品</AppButton>
              <AppButton
                v-if="task.can_retry" variant="outline" size="sm" :disabled="Boolean(busyTask)"
                :busy="busyTask === task.task_id + ':retry'" @click="runAction(task, 'retry')"
              >重试</AppButton>
              <AppButton
                v-if="task.can_cancel" variant="danger" size="sm" :disabled="Boolean(busyTask)"
                :busy="busyTask === task.task_id + ':cancel'" @click="runAction(task, 'cancel')"
              >取消</AppButton>
            </div>
          </div>
        </article>
      </section>

      <AppEmpty v-else-if="!loading && error && !loaded" icon="alert" title="任务读取失败" tone="error" :description="error" />
      <AppEmpty v-else-if="loaded && tasks.length && !visibleTasks.length" icon="tasks" title="最近任务中没有该状态的记录">
        <AppButton variant="outline" size="sm" @click="taskFilter = 'all'">查看全部最近任务</AppButton>
      </AppEmpty>
      <AppEmpty v-else-if="loaded && !tasks.length && (taskFilter !== 'all' || appliedTaskQuery)" icon="tasks" title="没有符合筛选的任务">
        <AppButton variant="outline" size="sm" @click="taskQuery = ''; appliedTaskQuery = ''; taskPage = 0; taskFilter = 'all'; refresh({afterPending: true})">查看全部最近任务</AppButton>
      </AppEmpty>
      <AppEmpty v-else-if="loaded && !tasks.length" icon="tasks" title="暂无导入任务" :demo="!error">
        <!-- 原入口：<AppButton @click="setView('import')">导入数据</AppButton> -->
        <AppButton variant="outline" size="sm" @click="setView('catalog')">上传商品资料</AppButton>
      </AppEmpty>
    </AppCard>
    <div class="tasks__paging"><span>第 {{ taskPage + 1 }} 页</span><AppButton variant="outline" size="sm" :disabled="loading || taskPage === 0" @click="changeTaskPage(-1)">上一页</AppButton><AppButton variant="outline" size="sm" :disabled="loading || !taskHasNext" @click="changeTaskPage(1)">下一页</AppButton></div>
  </div>
</template>

<style scoped>
.tasks__search, .tasks__paging { display: flex; gap: 10px; align-items: center; margin: 10px 0; }
.tasks__search input { flex: 1; min-width: 0; }
.tasks__error { margin: 0 0 var(--space-3); color: var(--brick); font-size: var(--text-sm); overflow-wrap: anywhere; }
.tasks__filters { display: flex; flex-wrap: wrap; gap: var(--space-1); margin-bottom: var(--space-3); }
.tasks__filter {
  display: inline-flex; align-items: center; gap: var(--space-2); min-height: 34px; padding: 0 var(--space-3);
  border: 1px solid transparent; border-radius: var(--radius); color: var(--ink-muted); background: transparent; font-size: var(--text-sm);
}
.tasks__filter:hover { color: var(--ink); background: var(--surface-hover); }
.tasks__filter[aria-pressed="true"] { border-color: var(--seal-line); color: var(--seal-deep); background: var(--seal-wash); }
.tasks__filter span { font-variant-numeric: tabular-nums; font-size: var(--text-xs); }
.tasks__initial { color: var(--ink-muted); font-size: var(--text-sm); }
.tasks__skeleton { display: grid; gap: var(--space-2); margin-top: var(--space-3); }
.tasks__skeleton span { height: 80px; border-radius: var(--radius); background: var(--surface-sunk); }
.tasks__readiness {
  display: flex; align-items: center; gap: var(--space-3); margin-bottom: var(--space-3); padding: var(--space-3) var(--space-4);
  border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface-warm); color: var(--ink-soft); font-size: var(--text-sm); overflow-wrap: anywhere;
}
.tasks__dot { flex: 0 0 8px; height: 8px; border-radius: 50%; background: var(--ink-faint); }
.tasks__readiness.is-warning { border-color: var(--amber-line); background: var(--amber-soft); }
.tasks__readiness.is-warning .tasks__dot { background: var(--amber); }
.tasks__readiness.is-error { border-color: var(--brick-line); background: var(--brick-soft); }
.tasks__readiness.is-error .tasks__dot { background: var(--brick); }
.tasks__list { border-top: 1px solid var(--line); }
.task { display: grid; gap: var(--space-4); min-width: 0; padding: var(--space-5) 0; border-bottom: 1px solid var(--line-soft); }
.task:last-child { border-bottom: 0; padding-bottom: 0; }
.task__head { display: flex; align-items: flex-start; justify-content: space-between; flex-wrap: wrap; gap: var(--space-3); }
.task__identity { display: flex; align-items: baseline; flex-wrap: wrap; gap: var(--space-3); min-width: 0; }
.task__head h3 { font-size: var(--text-md); font-weight: 600; }
.task__id { color: var(--ink-muted); font-family: var(--font-mono); font-size: var(--text-xs); overflow-wrap: anywhere; }
.task__tags { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.task__failure { display: grid; gap: var(--space-2); padding: var(--space-3) var(--space-4); border-left: 1px solid var(--brick); background: var(--brick-soft); color: var(--ink-soft); font-size: var(--text-sm); overflow-wrap: anywhere; }
.task__failure--cancelled { border-left-color: var(--line-strong); background: var(--surface-warm); }
.task__failure p { margin: 0; }
.task__footer { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--space-3); }
.task__details { flex: 1; min-width: 0; font-size: var(--text-sm); color: var(--ink-muted); }
.task__details summary { width: fit-content; padding-block: var(--space-1); cursor: pointer; }
.task__details[open] summary { margin-bottom: var(--space-3); }
.task__actions { display: flex; flex-wrap: wrap; gap: var(--space-2); }
</style>
