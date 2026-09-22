<!--
  QA Core 模块说明：frontend/src/components/AppRail.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 左侧导航：分组信息架构，可折叠为图标栏；底部显示本机与会话状态。 */
import { appState, setView, toggleRail } from "../state/app.js";
import { NAV_SECTIONS } from "../state/labels.js";
import AppIcon from "./ui/AppIcon.vue";
</script>

<template>
  <aside class="rail" :class="{ 'is-compact': appState.railCompact }" aria-label="主导航">
    <div class="rail__brand">
      <span class="rail__mark">Q</span>
      <div v-if="!appState.railCompact" class="rail__brand-text">
        <strong>QA Core</strong>
        <span>运营工作台</span>
      </div>
      <button
        class="rail__collapse"
        type="button"
        :aria-label="appState.railCompact ? '展开导航' : '收起导航'"
        :title="appState.railCompact ? '展开导航' : '收起导航'"
        @click="toggleRail"
      >
        <AppIcon :name="appState.railCompact ? 'chevronRight' : 'chevronDown'" :size="15" />
      </button>
    </div>

    <nav class="rail__nav">
      <template v-for="section in NAV_SECTIONS" :key="section.key">
        <p v-if="section.label && !appState.railCompact" class="rail__section">{{ section.label }}</p>
        <hr v-else-if="section.label" class="rail__rule" />
        <button
          v-for="item in section.items"
          :key="item.view"
          class="rail__link"
          :class="{ 'is-active': appState.view === item.view }"
          type="button"
          :title="item.label + ' · ' + item.hint"
          :aria-current="appState.view === item.view ? 'page' : undefined"
          @click="setView(item.view)"
        >
          <AppIcon :name="item.icon" :size="17" />
          <span v-if="!appState.railCompact" class="rail__label">{{ item.label }}</span>
        </button>
      </template>
    </nav>

    <div class="rail__footer">
      <span class="rail__dot" aria-hidden="true"></span>
      <span v-if="!appState.railCompact">本机安全会话</span>
    </div>
    <button
      class="rail__account"
      :class="{ 'is-active': appState.view === 'profile' }"
      type="button"
      title="个人中心 · 查看账号资料、偏好与安全会话"
      :aria-current="appState.view === 'profile' ? 'page' : undefined"
      @click="setView('profile')"
    >
      <span class="rail__account-mark"><AppIcon name="user" :size="17" /></span>
      <span v-if="!appState.railCompact" class="rail__account-copy">
        <strong>个人中心</strong>
        <small>账号与偏好</small>
      </span>
    </button>
  </aside>
</template>

<style scoped>
.rail {
  position: sticky;
  top: 0;
  display: flex;
  flex-direction: column;
  gap: var(--space-5);
  width: var(--rail-width);
  height: 100vh;
  padding: var(--space-5) var(--space-3) var(--space-4);
  border-right: 1px solid var(--line);
  background: linear-gradient(180deg, var(--canvas-deep), var(--canvas) 58%);
  transition: width var(--dur) var(--ease);
}

.rail.is-compact {
  width: var(--rail-width-compact);
  align-items: center;
}

.rail__brand {
  position: relative;
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: 0 var(--space-2);
}

.rail.is-compact .rail__brand {
  flex-direction: column;
  gap: var(--space-2);
}

.rail__mark {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: var(--radius-sm);
  background: var(--clay);
  color: var(--ink-inverse);
  font-family: var(--font-serif);
  font-size: 17px;
  font-weight: 600;
}

.rail__brand-text {
  display: grid;
  line-height: 1.25;
}

.rail__brand-text strong {
  font-family: var(--font-serif);
  font-size: var(--text-md);
  font-weight: 600;
}

.rail__brand-text span {
  color: var(--ink-muted);
  font-size: var(--text-xs);
}

.rail__collapse {
  position: absolute;
  top: 2px;
  right: 0;
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border-radius: var(--radius-sm);
  color: var(--ink-faint);
}

.rail.is-compact .rail__collapse {
  position: static;
}

.rail__collapse:hover {
  background: var(--surface-hover);
  color: var(--ink-soft);
}

.rail__nav {
  display: grid;
  gap: var(--space-1);
  align-content: start;
  flex: 1 1 auto;
  overflow-y: auto;
}

.rail.is-compact .rail__nav {
  justify-items: center;
}

.rail__section {
  margin: var(--space-4) var(--space-2) var(--space-1);
  color: var(--ink-faint);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: var(--tracking-wide);
}

.rail__rule {
  width: 100%;
  margin: var(--space-3) 0 var(--space-1);
  border: 0;
  border-top: 1px solid var(--line);
}

.rail__link {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  width: 100%;
  min-height: 38px;
  padding: 0 var(--space-3);
  border: 1px solid transparent;
  border-radius: var(--radius);
  color: var(--ink-soft);
  font-size: var(--text-base);
  font-weight: 550;
  text-align: left;
  transition: background var(--dur) var(--ease), color var(--dur) var(--ease),
    border-color var(--dur) var(--ease);
}

.rail.is-compact .rail__link {
  justify-content: center;
  width: 40px;
  padding: 0;
}

.rail__link:hover {
  background: var(--surface-hover);
  color: var(--ink);
}

.rail__link.is-active {
  border-color: var(--clay-line);
  background: var(--clay-soft);
  color: var(--clay-deep);
}

.rail__label {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rail__footer {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-2) 0;
  border-top: 1px solid var(--line);
  color: var(--ink-muted);
  font-size: var(--text-xs);
}

.rail__account {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  width: 100%;
  padding: var(--space-2);
  border: 1px solid transparent;
  border-radius: var(--radius);
  color: var(--ink-soft);
  text-align: left;
  transition: background var(--dur) var(--ease), border-color var(--dur) var(--ease),
    color var(--dur) var(--ease);
}

.rail__account:hover {
  background: var(--surface-hover);
  color: var(--ink);
}

.rail__account.is-active {
  border-color: var(--clay-line);
  background: var(--clay-soft);
  color: var(--clay-deep);
}

.rail__account-mark {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 50%;
  background: var(--surface-sunk);
}

.rail__account.is-active .rail__account-mark {
  background: color-mix(in srgb, var(--clay) 16%, var(--surface));
}

.rail__account-copy {
  display: grid;
  min-width: 0;
  line-height: 1.2;
}

.rail__account-copy strong {
  font-size: var(--text-sm);
  font-weight: 600;
}

.rail__account-copy small {
  margin-top: 2px;
  color: var(--ink-muted);
  font-size: var(--text-xs);
}

.rail.is-compact .rail__account {
  justify-content: center;
  width: 40px;
  padding: var(--space-1);
}

.rail.is-compact .rail__footer {
  justify-content: center;
}

.rail__dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--olive);
  box-shadow: 0 0 0 3px rgba(110, 127, 82, 0.16);
}

@media (max-width: 900px) {
  .rail {
    width: var(--rail-width-compact);
    align-items: center;
  }

  .rail__brand-text,
  .rail__label,
  .rail__section,
  .rail__account-copy,
  .rail__footer span:not(.rail__dot) {
    display: none;
  }

  .rail__link {
    justify-content: center;
    width: 40px;
    padding: 0;
  }
}
</style>
