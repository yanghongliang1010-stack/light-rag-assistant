<script setup>
import { computed } from "vue";
import { navigationForRole } from "../state/account-access.js";
import {
  appState,
  setView,
  openStudioSection,
  toggleRail,
} from "../state/app.js";
import { openCreative } from "../state/creative-workspace.js";
import AppIcon from "./ui/DashboardIcon.vue";
import { WORKSPACE_NAVIGATION } from "../state/labels.js";
const groups = computed(() => navigationForRole(WORKSPACE_NAVIGATION, appState.accountRole));
// 原品牌图片装配：import {dashboardAsset} from '../state/dashboard-assets.js';
// 原导航遍历所有 group.items；二级功能已合并到智能体页签。
// 原分区高亮：仅 section 完全相同时标记选中。
// function isActive(item) { return appState.view === item.view && (!item.section || appState.studioSection === item.section); }
function isActive(item) {
  return (
    appState.view === item.view &&
    (!item.section ||
      item.primaryGroup ||
      appState.studioSection === item.section)
  );
}
</script>
<!-- 旧导航结构，注释保留。
<template>
  <aside class="workspace-rail" :class="{ 'is-compact': appState.railCompact }">
    〈!-- 原品牌入口
<button type="button" class="workspace-rail__brand" aria-label="NES AI 工作空间首页" @click="setView('overview')"><span><img :src="dashboardAsset('reference-mark.png')" alt="" /></span><strong>NES AI</strong></button>
--〉
    <button
      type="button"
      class="workspace-rail__brand"
      aria-label="NES AI 工作空间首页"
      @click="setView('overview')"
    >
      <span><AppIcon name="spark" :size="23" weight="fill" /></span
      ><strong>NES AI<small>电商智能工作台</small></strong>
    </button>
    <nav id="workspace-navigation" class="workspace-nav" aria-label="主导航">
      <section v-for="group in groups" :key="group.label">
        <p>{{ group.label }}</p>
        <button
          v-for="item in group.items.filter((i) => !i.secondary)"
          :key="item.label"
          type="button"
          :aria-label="item.label"
          :title="`${item.label} · ${item.hint}`"
          :aria-current="isActive(item) ? 'page' : undefined"
          :class="{ 'is-active': isActive(item) }"
          @click="
            item.section ? openStudioSection(item.section) : setView(item.view)
          "
        >
          <AppIcon :name="item.icon" :size="18" /><span>{{ item.label }}</span
          ><AppIcon
            v-if="
              item.section ||
              ['overview', 'catalog', 'import', 'tasks', 'profile'].includes(
                item.view,
              )
            "
            name="chevronRight"
            :size="12"
          />
        </button>
      </section>
    </nav>
    <button
      class="workspace-rail__toggle"
      type="button"
      :aria-label="appState.railCompact ? '展开导航' : '收起导航'"
      :title="appState.railCompact ? '展开导航' : '收起导航'"
      :aria-expanded="!appState.railCompact"
      aria-controls="workspace-navigation"
      @click="toggleRail"
    >
      <AppIcon
        :name="appState.railCompact ? 'chevronRight' : 'chevronLeft'"
        :size="18"
      /><span>收起导航</span>
    </button>
  </aside>
</template>
-->
<!-- C工作台修改前模板：
<template>
  <aside class="workspace-rail" :class="{ 'is-compact': appState.railCompact }">
    〈!-- 原品牌入口
<button type="button" class="workspace-rail__brand" aria-label="NES AI 工作空间首页" @click="setView('overview')"><span><img :src="dashboardAsset('reference-mark.png')" alt="" /></span><strong>NES AI</strong></button>
--〉
    <button
      type="button"
      class="workspace-rail__brand"
      aria-label="NES AI 工作空间首页"
      @click="setView('overview')"
    >
      <span><AppIcon name="spark" :size="23" weight="fill" /></span
      ><strong>NES AI<small>商品与内容工作空间</small></strong>
    </button>
    <button class="workspace-rail__create" @click="openCreative()"><AppIcon name="plus" :size="18" /><span>开始创作</span></button>
    <nav id="workspace-navigation" class="workspace-nav" aria-label="主导航">
      <section v-for="group in groups" :key="group.label">
        <p>{{ group.label }}</p>
        <button
          v-for="item in group.items.filter((i) => !i.secondary)"
          :key="item.label"
          type="button"
          :aria-label="item.label"
          :title="`${item.label} · ${item.hint}`"
          :aria-current="isActive(item) ? 'page' : undefined"
          :class="{ 'is-active': isActive(item) }"
          @click="
            item.section ? openStudioSection(item.section) : setView(item.view)
          "
        >
          <AppIcon :name="item.icon" :size="18" /><span>{{ item.label }}</span
          ><i v-if="isActive(item)" aria-hidden="true"></i>
        </button>
      </section>
    </nav>
    <button
      class="workspace-rail__toggle"
      type="button"
      :aria-label="appState.railCompact ? '展开导航' : '收起导航'"
      :title="appState.railCompact ? '展开导航' : '收起导航'"
      :aria-expanded="!appState.railCompact"
      aria-controls="workspace-navigation"
      @click="toggleRail"
    >
      <AppIcon
        :name="appState.railCompact ? 'chevronRight' : 'chevronLeft'"
        :size="18"
      /><span>收起导航</span>
    </button>
  </aside>
</template>
-->
<template>
  <aside class="workspace-rail" :class="{ 'is-compact': appState.railCompact }">
    <!-- 原品牌入口
<button type="button" class="workspace-rail__brand" aria-label="优点智能工作空间首页" @click="setView('overview')"><span><img :src="dashboardAsset('reference-mark.png')" alt="" /></span><strong>NES AI</strong></button>
-->
    <button
      type="button"
      class="workspace-rail__brand"
      aria-label="优点智能工作空间首页"
      @click="setView('overview')"
    >
      <!-- 原装饰性星形品牌图标保留在上方模板。 -->
      <span class="workspace-rail__monogram" aria-hidden="true">优</span><strong>优点智能<small>QA Core · 商品与内容</small></strong>
    </button>
    <button class="workspace-rail__create" @click="openCreative()"><AppIcon name="plus" :size="18" /><span>开始创作</span></button>
    <nav id="workspace-navigation" class="workspace-nav" aria-label="主导航">
      <section v-for="group in groups" :key="group.label">
        <p>{{ group.label }}</p>
        <button
          v-for="item in group.items.filter((i) => !i.secondary)"
          :key="item.label"
          type="button"
          :aria-label="item.label"
          v-explain="appState.railCompact ? `${item.label}：${item.hint}` : ''"
          :aria-current="isActive(item) ? 'page' : undefined"
          :class="{ 'is-active': isActive(item) }"
          @click="
            item.section ? openStudioSection(item.section) : setView(item.view)
          "
        >
          <AppIcon :name="item.icon" :size="18" /><span>{{ item.label }}</span
          ><i v-if="isActive(item)" aria-hidden="true"></i>
        </button>
      </section>
    </nav>
    <button
      class="workspace-rail__toggle"
      type="button"
      :aria-label="appState.railCompact ? '展开导航' : '收起导航'"
      :title="appState.railCompact ? '展开导航' : '收起导航'"
      :aria-expanded="!appState.railCompact"
      aria-controls="workspace-navigation"
      @click="toggleRail"
    >
      <AppIcon
        :name="appState.railCompact ? 'chevronRight' : 'chevronLeft'"
        :size="18"
      /><span>收起导航</span>
    </button>
  </aside>
</template>
<style scoped>
.workspace-rail {
  grid-column: 1;
  grid-row: 1 / -1;
  position: relative;
  z-index: 20;
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: var(--surface);
  border-right: 1px solid var(--line-soft);
}
.workspace-rail__brand {
  display: flex;
  gap: 11px;
  align-items: center;
  text-align: left;
  padding: 16px 20px;
  min-height: var(--topbar-height);
  flex-shrink: 0;
}
.workspace-rail__brand > span {
  display: grid;
  place-items: center;
  width: 34px;
  height: 36px;
  flex-shrink: 0;
  border-radius: 9px;
  color: var(--seal-ink);
  background: var(--seal-solid);
}
.workspace-rail__brand strong {
  display: block;
  font-size: 18px;
  letter-spacing: -0.035em;
  white-space: nowrap;
}
.workspace-nav {
  flex: 1;
  overflow: auto;
  min-height: 0;
  padding: 0 14px 18px;
}
.workspace-nav section + section {
  margin-top: 17px;
}
.workspace-nav section > p {
  margin: 8px 10px;
  font-size: 12px;
  font-weight: 500;
  color: var(--ink-muted);
}
.workspace-nav button {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 38px;
  padding: 8px 12px;
  margin: 3px 0;
  border-radius: 8px;
  text-align: left;
  font-size: 14px;
  color: var(--ink-soft);
}
.workspace-nav button:hover {
  background: var(--surface-hover);
  color: var(--ink);
}
.workspace-nav button.is-active {
  background: var(--seal-wash);
  color: var(--seal-deep);
  font-weight: 650;
}
.workspace-nav button i {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--seal);
  margin-left: auto;
}
.workspace-rail__toggle {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 44px;
  padding: 12px 26px;
  border-top: 1px solid var(--line-soft);
  font-size: 13px;
  color: var(--ink-muted);
  flex-shrink: 0;
}
.workspace-rail__toggle:hover {
  background: var(--surface-hover);
  color: var(--ink);
}
.is-compact .workspace-rail__brand {
  justify-content: center;
  padding-inline: 0;
}
.is-compact .workspace-nav {
  padding-inline: 10px;
}
.is-compact .workspace-nav section + section {
  padding-top: 10px;
  margin-top: 10px;
  border-top: 1px solid var(--line-soft);
}
.is-compact .workspace-nav button {
  justify-content: center;
  padding-inline: 0;
  position: relative;
}
.is-compact .workspace-nav button i {
  position: absolute;
  right: 3px;
  top: 7px;
}
.is-compact .workspace-rail__brand strong,
.is-compact .workspace-nav button span,
.is-compact .workspace-nav section > p,
.is-compact .workspace-rail__toggle span {
  display: none;
}
.is-compact .workspace-rail__toggle {
  justify-content: center;
  padding-inline: 0;
}
@media (max-height: 700px) {
  .workspace-rail__brand {
    padding-block: 16px;
  }
  .workspace-nav section + section {
    margin-top: 12px;
  }
  .workspace-nav button {
    min-height: 34px;
    padding-block: 6px;
  }
}
</style>
