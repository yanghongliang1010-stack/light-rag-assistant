<!--
  QA Core 模块说明：frontend/src/components/AppTopbar.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 顶栏：页面标题 + 数据范围状态 + 命令面板入口 + 登录状态。 */
import { computed } from "vue";

import {
  appState,
  authLabel,
  isMockExperience,
  isSignedIn,
  openLogin,
  pageTitle,
  performLogout,
  notify,
} from "../state/app.js";
import { VIEW_EYEBROWS, DATA_MODE_LABELS } from "../state/labels.js";
import AppButton from "./ui/AppButton.vue";
import AppIcon from "./ui/AppIcon.vue";
import AppTag from "./ui/AppTag.vue";

const props = defineProps({
  status: { type: Object, default: () => ({ mode: "", date: "", batch: "", degraded: false }) },
  ready: { type: String, default: "checking" },
});

const eyebrow = computed(() => VIEW_EYEBROWS[appState.view] || "");
const dataMode = computed(() => DATA_MODE_LABELS[props.status.mode] || props.status.mode || "状态读取中");

const readiness = computed(() => {
  if (props.ready === "ready") return { label: "服务已就绪", tone: "olive" };
  if (props.ready === "down") return { label: "服务未就绪", tone: "amber" };
  return { label: "正在检查服务", tone: "neutral" };
});

async function handleAuth() {
  if (isMockExperience.value) return;
  if (!isSignedIn.value) {
    openLogin();
    return;
  }
  try {
    await performLogout();
    notify("已退出登录。", "info");
  } catch (error) {
    notify(error.message, "error");
  }
}
</script>

<template>
  <header class="topbar">
    <div class="topbar__title">
      <p class="eyebrow">{{ eyebrow }}</p>
      <h1>{{ pageTitle }}</h1>
    </div>

    <div class="topbar__meta">
      <AppTag :tone="readiness.tone">{{ readiness.label }}</AppTag>
      <span class="topbar__scope" :title="`数据模式：${dataMode}；数据日期：${status.date || '暂无'}；批次：${status.batch || '暂无'}`">
        <span class="topbar__scope-label">数据范围</span>
        <span class="topbar__scope-value">{{ dataMode }}</span>
        <span v-if="status.date" class="topbar__scope-date">{{ status.date }}</span>
      </span>

      <button class="topbar__palette" type="button" title="快捷键 ⌘K / Ctrl+K" @click="appState.paletteOpen = true">
        <AppIcon name="command" :size="14" />
        <span>命令</span>
        <kbd>⌘K</kbd>
      </button>

      <AppButton
        variant="outline"
        size="sm"
        :disabled="isMockExperience"
        :title="isMockExperience ? '当前为本地 Mock 体验模式，无需登录' : authLabel"
        @click="handleAuth"
      >
        <AppIcon name="lock" :size="14" />
        {{ authLabel }}
      </AppButton>
    </div>
  </header>
</template>

<style scoped>
.topbar {
  position: sticky;
  top: 0;
  z-index: 30;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-5);
  min-height: var(--topbar-height);
  padding: var(--space-3) clamp(var(--space-4), 2.4vw, var(--space-8));
  border-bottom: 1px solid var(--line);
  background: color-mix(in srgb, var(--canvas) 88%, white);
  backdrop-filter: blur(6px);
}

.topbar__title h1 {
  font-size: var(--text-xl);
}

.topbar__meta {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex-wrap: wrap;
  justify-content: flex-end;
}

.topbar__scope {
  display: inline-flex;
  align-items: baseline;
  gap: var(--space-2);
  padding: 4px var(--space-3);
  border: 1px solid var(--line);
  border-radius: var(--radius-pill);
  background: var(--surface-warm);
  font-size: var(--text-sm);
  color: var(--ink-soft);
}

.topbar__scope-label {
  color: var(--ink-faint);
  font-size: var(--text-xs);
}

.topbar__scope-value {
  font-weight: 600;
}

.topbar__scope-date {
  color: var(--ink-muted);
  font-variant-numeric: tabular-nums;
}

.topbar__palette {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  min-height: 30px;
  padding: 0 var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface);
  color: var(--ink-muted);
  font-size: var(--text-sm);
}

.topbar__palette:hover {
  border-color: var(--clay-line);
  color: var(--ink);
}

.topbar__palette kbd {
  padding: 1px 5px;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--surface-sunk);
  color: var(--ink-muted);
  font-size: var(--text-xs);
}

@media (max-width: 1100px) {
  .topbar__scope {
    display: none;
  }
}
</style>
