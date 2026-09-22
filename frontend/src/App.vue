<!--
  QA Core 模块说明：frontend/src/App.vue
  模块职责：承载运营控制台的应用装配、状态或样式逻辑。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 应用外壳：装配导航、顶栏、视图与全局快捷键。 */
import { onBeforeUnmount, onMounted, ref, watch } from "vue";

import { api } from "./api/client.js";
import AppRail from "./components/AppRail.vue";
import AppTopbar from "./components/AppTopbar.vue";
import CommandPalette from "./components/CommandPalette.vue";
import LoginDialog from "./components/LoginDialog.vue";
import AppToaster from "./components/ui/AppToaster.vue";
import {
  appState,
  notify,
  registerAuthHandler,
  refreshLoginState,
  setView,
  syncViewFromHash,
} from "./state/app.js";
import { applyThemePreference } from "./state/account-preferences.js";
import { loadSessionId } from "./state/session.js";
import CatalogView from "./views/CatalogView.vue";
import ChatView from "./views/ChatView.vue";
import DashboardView from "./views/DashboardView.vue";
import FeedbackView from "./views/FeedbackView.vue";
import ImportView from "./views/ImportView.vue";
import KnowledgeView from "./views/KnowledgeView.vue";
import ProfileView from "./views/ProfileView.vue";
import StudioView from "./views/StudioView.vue";
import TasksView from "./views/TasksView.vue";

const chatRef = ref(null);
const tasksRef = ref(null);
const knowledgeRef = ref(null);
const dashboardRef = ref(null);
const studioRef = ref(null);
const catalogRef = ref(null);
const profileRef = ref(null);

const status = ref({ mode: "", date: "", batch: "", degraded: false, reason: "" });
const ready = ref("checking");

async function refreshSystemStatus() {
  try {
    const body = await api.systemStatus();
    status.value = body;
  } catch {
    status.value = { mode: "", date: "", batch: "", degraded: false, reason: "系统状态暂时不可用。" };
  }
  try {
    const body = await api.readiness();
    ready.value = body.status === "ready" ? "ready" : "down";
  } catch {
    ready.value = "down";
  }
}

/** 切换视图时按需刷新该视图的数据，避免无谓请求。 */
watch(
  () => appState.view,
  (view) => {
    if (view === "tasks") tasksRef.value?.refresh?.();
    if (view === "knowledge") knowledgeRef.value?.refreshVersions?.();
    if (view === "dashboard") dashboardRef.value?.refresh?.();
    if (view === "studio") studioRef.value?.load?.();
    if (view === "catalog") catalogRef.value?.search?.();
    if (view === "profile") profileRef.value?.refresh?.();
    if (view === "question") {
      refreshSystemStatus();
      chatRef.value?.refreshSystemStatus?.();
    }
  },
);

function onPaletteAction(action) {
  if (action === "refresh") {
    const view = appState.view;
    if (view === "tasks") tasksRef.value?.refresh?.();
    else if (view === "knowledge") knowledgeRef.value?.refreshVersions?.();
    else if (view === "dashboard") dashboardRef.value?.refresh?.();
    else if (view === "studio") studioRef.value?.load?.();
    else if (view === "catalog") catalogRef.value?.search?.();
    else if (view === "profile") profileRef.value?.refresh?.();
    else refreshSystemStatus();
    notify("已刷新当前视图。", "info");
  }
  if (action === "new-session") chatRef.value?.startNewSession?.();
  if (action === "copy-report") {
    const report = [
      `视图：${appState.view}`,
      `数据模式：${status.value.mode || "未知"}`,
      `数据日期：${status.value.date || "无"}`,
      `数据批次：${status.value.batch || "无"}`,
      `服务就绪：${ready.value}`,
      `会话：${loadSessionId()}`,
    ].join("\n");
    navigator.clipboard?.writeText(report).catch(() => {
      notify("复制失败，请手动记录诊断信息。", "error");
    });
  }
}

function onGlobalKeydown(event) {
  const isPaletteKey = (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k";
  if (isPaletteKey) {
    event.preventDefault();
    appState.paletteOpen = !appState.paletteOpen;
    return;
  }
  if (event.altKey && /^[1-9]$/.test(event.key)) {
    const order = ["question", "catalog", "knowledge", "import", "tasks", "studio", "dashboard", "feedback", "profile"];
    const target = order[Number(event.key) - 1];
    if (target) {
      event.preventDefault();
      setView(target);
    }
  }
}

/** 惰性挂载 + 常驻：首次访问才创建，之后切换保留页面状态。 */
const visited = ref(new Set(["question"]));
watch(
  () => appState.view,
  (view) => {
    if (!visited.value.has(view)) visited.value = new Set([...visited.value, view]);
  },
);

onMounted(() => {
  registerAuthHandler();
  syncViewFromHash();
  window.addEventListener("hashchange", syncViewFromHash);
  window.addEventListener("keydown", onGlobalKeydown);
  window.addEventListener("qa-core:signed-in", () => {
    refreshSystemStatus();
    tasksRef.value?.refresh?.();
    knowledgeRef.value?.refreshVersions?.();
    profileRef.value?.refresh?.();
  });
  refreshLoginState().then(async () => {
    if (!appState.signedInUserId) return;
    try {
      const profile = await api.accountProfile();
      applyThemePreference(profile.theme);
    } catch {
      // 个人中心单独显示读取错误；不能因偏好读取失败影响主工作台。
    }
  });
  refreshSystemStatus();
});

onBeforeUnmount(() => {
  window.removeEventListener("hashchange", syncViewFromHash);
  window.removeEventListener("keydown", onGlobalKeydown);
});
</script>

<template>
  <div class="shell">
    <AppRail />
    <div class="shell__main">
      <AppTopbar :status="status" :ready="ready" />
      <main class="shell__view">
        <ChatView
          v-if="visited.has('question')"
          v-show="appState.view === 'question'"
          ref="chatRef"
          :status="status"
        />
        <CatalogView
          v-if="visited.has('catalog')"
          v-show="appState.view === 'catalog'"
          ref="catalogRef"
        />
        <KnowledgeView
          v-if="visited.has('knowledge')"
          v-show="appState.view === 'knowledge'"
          ref="knowledgeRef"
        />
        <ImportView v-if="visited.has('import')" v-show="appState.view === 'import'" />
        <TasksView v-if="visited.has('tasks')" v-show="appState.view === 'tasks'" ref="tasksRef" />
        <StudioView v-if="visited.has('studio')" v-show="appState.view === 'studio'" ref="studioRef" />
        <DashboardView
          v-if="visited.has('dashboard')"
          v-show="appState.view === 'dashboard'"
          ref="dashboardRef"
        />
        <FeedbackView v-if="visited.has('feedback')" v-show="appState.view === 'feedback'" />
        <ProfileView v-if="visited.has('profile')" v-show="appState.view === 'profile'" ref="profileRef" />
      </main>
    </div>
    <LoginDialog />
    <CommandPalette @action="onPaletteAction" />
    <AppToaster />
  </div>
</template>

<style scoped>
.shell {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  min-height: 100vh;
}

.shell__main {
  min-width: 0;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
}

.shell__view {
  min-width: 0;
}
</style>
