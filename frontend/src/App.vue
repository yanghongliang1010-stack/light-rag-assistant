<script setup>
import { defineAsyncComponent,nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {presentationState,setPresentationEnabled} from "./state/presentation-mode.js";
import {flushAccountHistory} from "./state/account-history-sync.js";
import {bindConversationOwner} from "./state/session.js";
import { api,registerPresentationProvider,advanceAuthenticationRevision } from "./api/client.js";
import AppRail from "./components/AppRail.vue";
import AppTopbar from "./components/AppTopbar.vue";
import CommandPalette from "./components/CommandPalette.vue";
import GlobalAppearance from "./components/GlobalAppearance.vue";
import GlobalBackground from "./components/GlobalBackground.vue";
import AuthPage from "./components/AuthPage.vue";
import DashboardIcon from './components/ui/DashboardIcon.vue';
const OverviewView=defineAsyncComponent(()=>import('./views/OverviewView.vue'));
const CreativeView=defineAsyncComponent(()=>import('./views/CreativeView.vue'));
const AssetLibraryView=defineAsyncComponent(()=>import('./views/AssetLibraryView.vue'));
const CreativeWorkflowView=defineAsyncComponent(()=>import('./views/CreativeWorkflowView.vue'));
const AdsView=defineAsyncComponent(()=>import('./views/AdsView.vue'));
import WorkspaceErrorBoundary from './components/creative/WorkspaceErrorBoundary.vue';
import {disposeCreativeService} from './services/creative/index.js';
import {clearCreativeSelection} from './state/creative-workspace.js';
import AppToaster from "./components/ui/AppToaster.vue";
import { appState, notify, pageTitle, registerAuthHandler, refreshLoginState, setView, syncViewFromHash,toggleRail } from "./state/app.js";
import { applyInterfaceLanguage, restoreThemePreference, disposeThemePreference } from "./state/account-preferences.js";
import { disposeAppearance } from "./state/appearance.js";
import CatalogView from "./views/CatalogView.vue";
import ChatView from "./views/ChatView.vue";
import DashboardView from "./views/DashboardView.vue";
import FeedbackView from "./views/FeedbackView.vue";
import ImportView from "./views/ImportView.vue";
import KnowledgeView from "./views/KnowledgeView.vue";
import AccountsView from "./views/AccountsView.vue";
import ProfileView from "./views/ProfileView.vue";
import StudioView from "./views/StudioView.vue";
import TasksView from "./views/TasksView.vue";
const chatRef = ref(null), workspaceRef = ref(null), tasksRef = ref(null), knowledgeRef = ref(null), dashboardRef = ref(null), studioRef = ref(null), catalogRef = ref(null), profileRef = ref(null), importRef = ref(null);
const overviewRef=ref(null);
const creativeRef=ref(null),assetsRef=ref(null),creativeFlowsRef=ref(null),adsRef=ref(null);
const viewScroll = new Map();
// 画布进入时收起导航，离开恢复；使用同一状态，展开/收起按钮仍正常工作。
let railBeforeCanvas = false;
watch(() => appState.view, (view, previous) => {
  if (view === 'creativeFlows' && previous !== 'creativeFlows') {
    railBeforeCanvas = appState.railCompact;
    appState.railCompact = true;
  } else if (previous === 'creativeFlows') appState.railCompact = railBeforeCanvas;
});
const emptyStatus = () => ({ data_mode: "", data_date: "", data_batch: "", degraded: false, degradation_reason: "" });
const presentationBusy=ref(false);
let platformService,platformOwner,platformPending;
registerPresentationProvider(async(path,options)=>{
 if(!presentationState.enabled||!appState.signedInUserId)return null;
 if(/^\/api\/v1\/auth\/(me|login|logout|accounts|registration)/.test(path))return null;
 const owner=appState.signedInUserId,role=appState.accountRole,epoch=appState.authEpoch;
 if(!platformService||platformOwner!==owner){
  platformPending ||= import('./services/demo/platform-service.js');
  const {createPlatformDemoService}=await platformPending;
  if(owner!==appState.signedInUserId||epoch!==appState.authEpoch||!presentationState.enabled)throw new Error('工作区已切换，请重新操作。');
  if(!platformService||platformOwner!==owner){platformOwner=owner;platformService=createPlatformDemoService({owner,role});}
 }
 return platformService.request(path,options);
},()=>presentationState.enabled&&Boolean(appState.signedInUserId));
async function changePresentation(){
 if(presentationBusy.value)return;presentationBusy.value=true;
 try {await flushAccountHistory();setPresentationEnabled(!presentationState.enabled);bindConversationOwner(appState.signedInUserId);advanceAuthenticationRevision();appState.authEpoch++;}
 catch(error){notify(error.message,'error');}
 finally {presentationBusy.value=false;}
}
watch(()=>appState.signedInUserId,()=>{platformService?.dispose();platformService=null;platformOwner=null;});
const status = ref(emptyStatus());
const refreshes = ref(new Map());
const visited = ref(new Set(["overview"]));
let statusSequence = 0;
let statusRequest = null;
let statusReadAt = 0;
let disposed = false;
function ownsWorkspace(epoch) { return !disposed && appState.signedInUserId && epoch === appState.authEpoch; }
function refreshSystemStatus({ force = false } = {}) {
  const epoch = appState.authEpoch;
  if (!ownsWorkspace(epoch)) return Promise.resolve();
  if (statusRequest?.epoch === epoch) return statusRequest.promise;
  if (!force && Date.now() - statusReadAt < 30000) return Promise.resolve();
  const sequence = ++statusSequence;
  const request = { epoch, promise: null };
  request.promise = (async () => {
    try {
      const result = await api.systemStatus();
      if (!ownsWorkspace(epoch) || sequence !== statusSequence) return;
      status.value = { ...emptyStatus(), ...result };
      statusReadAt = Date.now();
    } catch (error) {
      if (ownsWorkspace(epoch) && sequence === statusSequence) status.value = { ...emptyStatus(), degradation_reason: error.message };
    } finally {
      if (statusRequest === request) statusRequest = null;
    }
  })();
  statusRequest = request;
  return request.promise;
}
async function refreshCurrentView() {
  const view = appState.view;
  const section = appState.studioSection;
  const epoch = appState.authEpoch;
  const key = view === "studio" ? `${view}/${section}` : view;
  if (refreshes.value.has(key) || !ownsWorkspace(epoch)) return;
  const token = Symbol(key);
  refreshes.value.set(key, token);
  const actions = {
    overview:()=>overviewRef.value?.refresh?.(),
    creative:()=>creativeRef.value?.refresh?.(),assets:()=>assetsRef.value?.refresh?.(),
    creativeFlows:()=>creativeFlowsRef.value?.refresh?.(),ads:()=>adsRef.value?.refresh?.(),
    tasks: () => tasksRef.value?.refresh?.(), knowledge: () => knowledgeRef.value?.refreshVersions?.(),
    dashboard: () => dashboardRef.value?.refresh?.(), studio: () => studioRef.value?.refresh?.(section),
    catalog: () => catalogRef.value?.refresh?.(), profile: () => profileRef.value?.refresh?.({ restore: false }),
    import: () => importRef.value?.refresh?.(), question: () => refreshSystemStatus({ force: true }),
  };
  try { await actions[view]?.(); }
  catch (error) { if (ownsWorkspace(epoch)) notify(error.message, "error"); }
  finally { if (refreshes.value.get(key) === token) refreshes.value.delete(key); }
}
watch([() => appState.view, () => appState.studioSection], async ([view, section], [previous, previousSection]) => {
  const epoch = appState.authEpoch;
  const key = view === "studio" ? `${view}/${section}` : view;
  const previousKey = previous === "studio" ? `${previous}/${previousSection}` : previous;
  if (workspaceRef.value) viewScroll.set(previousKey, workspaceRef.value.scrollTop);
  const revisiting = visited.value.has(view);
  visited.value = new Set([...visited.value, view]);
  await nextTick();
  if (!ownsWorkspace(epoch) || appState.view !== view || appState.studioSection !== section) return;
  workspaceRef.value?.scrollTo({ top: viewScroll.get(key) || 0, left: 0, behavior: "instant" });
  if (view === "studio" && revisiting) studioRef.value?.refresh?.(section);
  else if (view === "question") refreshSystemStatus();
  // 原切回刷新仅覆盖既有后台页面。
  // else if (revisiting && ["dashboard", "knowledge", "import"].includes(view)) refreshCurrentView();
  else if (revisiting && ["dashboard", "knowledge", "import", "creative", "assets", "creativeFlows", "ads"].includes(view)) refreshCurrentView();
});
async function onPaletteAction(action) {
  if (action === "refresh") await refreshCurrentView();
  if (action === "new-session") { setView("question"); await nextTick(); chatRef.value?.startNewSession?.(); }
  if (action === "copy-report") {
    const epoch = appState.authEpoch;
    const [result] = await Promise.allSettled([api.readiness(), refreshSystemStatus({ force: true })]);
    if (!ownsWorkspace(epoch)) return;
    const report = [`页面：${pageTitle.value}`, `服务就绪：${result.status === "fulfilled" ? result.value.status : "检查失败"}`, `数据模式：${status.value.data_mode || "未读取"}`, `数据日期：${status.value.data_date || "未提供"}`].join("\n");
    try { await navigator.clipboard.writeText(report); notify("已复制当前页面诊断信息。", "success"); }
    catch { notify("复制失败，请手动记录诊断信息。", "error"); }
  }
}
function focusWorkspace() { document.getElementById("main-workspace")?.focus(); }
function onGlobalKeydown(event) {
  if (!appState.signedInUserId || event.isComposing || appState.loginOpen) return;
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") { event.preventDefault(); appState.paletteOpen = !appState.paletteOpen; }
  if (event.altKey && /^[1-9]$/.test(event.key)) {
    event.preventDefault(); setView(["question", "catalog", "knowledge", "import", "tasks", "studio", "dashboard", "feedback", "profile"][Number(event.key) - 1]);
  }
}
async function restorePreferences() {
  const epoch = appState.authEpoch;
  if (!ownsWorkspace(epoch)) return;
  try { const profile = await api.accountProfile(); if (ownsWorkspace(epoch)) { restoreThemePreference(profile.theme); applyInterfaceLanguage(profile.language); } }
  catch { /* Preferences must not prevent the user from using the workspace. */ }
}
watch(() => appState.authEpoch, async () => {
  disposeCreativeService();clearCreativeSelection();
  const epoch = appState.authEpoch;
  ++statusSequence; statusRequest = null; statusReadAt = 0;
  refreshes.value.clear(); viewScroll.clear(); visited.value = new Set([appState.view]);
  status.value = emptyStatus();
  await nextTick();
  if (ownsWorkspace(epoch)) { if (appState.view === "question") refreshSystemStatus(); restorePreferences(); }
});
async function retryConnection() { await refreshLoginState(); }
onMounted(async () => {
  registerAuthHandler(); syncViewFromHash();
  window.addEventListener("hashchange", syncViewFromHash);
  window.addEventListener("keydown", onGlobalKeydown);
  await retryConnection();
});
onBeforeUnmount(() => {
  disposeCreativeService();
  disposed = true; ++statusSequence;
  window.removeEventListener("hashchange", syncViewFromHash); window.removeEventListener("keydown", onGlobalKeydown);
  disposeAppearance(); disposeThemePreference();
});
</script>

<template>
  <!-- 原应用根容器没有工作台主题边界：<div class="app-root"> -->
  <div class="app-root" :class="{ 'workbench-root': Boolean(appState.signedInUserId) }">
    <GlobalBackground />
    <div v-if="appState.signedInUserId" class="shell" :class="{ 'shell--catalog': appState.view === 'catalog', 'shell--compact': appState.railCompact,'shell--mobile-open':appState.mobileRailOpen, 'shell--creative': ['creative','assets','creativeFlows'].includes(appState.view), 'shell--canvas': appState.view === 'creativeFlows' }">
      <button v-if="appState.mobileRailOpen" class="shell-mobile-backdrop" aria-label="关闭导航" @click="appState.mobileRailOpen=false"></button>
      <a class="skip-link" href="#main-workspace" @click.prevent="focusWorkspace">跳到主要工作区</a>
      <AppRail />
      <header class="shell__header">
        <button class="shell__header-menu" type="button" aria-label="切换导航" :aria-expanded="appState.mobileRailOpen||!appState.railCompact" @click="toggleRail"><DashboardIcon name="menu" :size="23" /></button>
        <div class="shell__header-actions">
          <AppTopbar :key="appState.authEpoch" />
          <button class="presentation-switch" :aria-label="presentationState.enabled?'演示数据 · 切换真实':'平台展示模式'" :title="presentationState.enabled?'点击切回真实工作区':'点击进入完整平台展示'" :aria-pressed="presentationState.enabled" :disabled="presentationBusy" @click="changePresentation"><span class="presentation-label-full">{{presentationState.enabled?'演示数据 · 切换真实':'平台展示模式'}}</span><span class="presentation-label-short" aria-hidden="true">{{presentationState.enabled?'演示数据':'展示'}}</span></button>
        </div>
      </header>
      <div class="shell__main">
        <main id="main-workspace" class="shell__view" :class="{ 'shell__view--chat': appState.view === 'question' }" tabindex="-1">
          <div :key="appState.authEpoch" ref="workspaceRef" class="shell__content" :class="{ 'shell__content--fitted': ['creativeFlows','import','studio'].includes(appState.view) }">
        <WorkspaceErrorBoundary>
        <!-- 原公共页标题：<header v-if="!['overview','question'].includes(appState.view)" class="shell-page-heading"><h1>{{pageTitle}}</h1></header> -->
<!-- 原重复大标题：<header v-if="!['overview','question','creative'].includes(appState.view)" class="shell-page-heading"><h1>{{pageTitle}}</h1></header> -->
        <h1 class="sr-only">{{pageTitle}}</h1>
        <!-- 旧页面直接对组件使用v-show，多根组件不支持该指令。
        <OverviewView v-if="appState.signedInUserId&&visited.has('overview')" v-show="appState.view==='overview'" ref="overviewRef" />
        <CreativeView v-if="appState.signedInUserId&&visited.has('creative')" v-show="appState.view==='creative'" ref="creativeRef" />
        <AssetLibraryView v-if="appState.signedInUserId&&visited.has('assets')" v-show="appState.view==='assets'" ref="assetsRef" />
        <CreativeWorkflowView v-if="appState.signedInUserId&&visited.has('creativeFlows')" v-show="appState.view==='creativeFlows'" ref="creativeFlowsRef" />
        <AdsView v-if="appState.signedInUserId&&visited.has('ads')" v-show="appState.view==='ads'" ref="adsRef" />
        <ChatView
          v-if="appState.signedInUserId && visited.has('question')"
          v-show="appState.view === 'question'"
          ref="chatRef"
          :status="status"
        />
        <CatalogView
          v-if="appState.signedInUserId && visited.has('catalog')"
          v-show="appState.view === 'catalog'"
          ref="catalogRef"
        />
        <KnowledgeView
          v-if="appState.signedInUserId && visited.has('knowledge')"
          v-show="appState.view === 'knowledge'"
          ref="knowledgeRef"
        />
        <ImportView ref="importRef" v-if="appState.signedInUserId && visited.has('import')" v-show="appState.view === 'import'" />
        <TasksView v-if="appState.signedInUserId && visited.has('tasks')" v-show="appState.view === 'tasks'" ref="tasksRef" />
        <StudioView v-if="appState.signedInUserId && visited.has('studio')" v-show="appState.view === 'studio'" ref="studioRef" />
        <DashboardView
          v-if="appState.signedInUserId && visited.has('dashboard')"
          v-show="appState.view === 'dashboard'"
          ref="dashboardRef"
        />
        <FeedbackView v-if="appState.signedInUserId && visited.has('feedback')" v-show="appState.view === 'feedback'" />
        <AccountsView v-if="appState.signedInUserId && appState.accountRole === 'admin' && visited.has('accounts')" v-show="appState.view === 'accounts'" />
        <ProfileView v-if="appState.signedInUserId && visited.has('profile')" v-show="appState.view === 'profile'" ref="profileRef" />

        -->
        <section v-if="appState.signedInUserId&&visited.has('overview')" v-show="appState.view === 'overview'" data-workspace-view="overview" class="workspace-view-panel" :class="{ 'workspace-view-panel--chat': 'overview' === 'question' }">
          <OverviewView ref="overviewRef" />
        </section>
        <section v-if="appState.signedInUserId&&visited.has('creative')" v-show="appState.view === 'creative'" data-workspace-view="creative" class="workspace-view-panel" :class="{ 'workspace-view-panel--chat': 'creative' === 'question' }">
          <CreativeView ref="creativeRef" />
        </section>
        <section v-if="appState.signedInUserId&&visited.has('assets')" v-show="appState.view === 'assets'" data-workspace-view="assets" class="workspace-view-panel" :class="{ 'workspace-view-panel--chat': 'assets' === 'question' }">
          <AssetLibraryView ref="assetsRef" />
        </section>
        <section v-if="appState.signedInUserId&&visited.has('creativeFlows')" v-show="appState.view === 'creativeFlows'" data-workspace-view="creativeFlows" class="workspace-view-panel" :class="{ 'workspace-view-panel--chat': 'creativeFlows' === 'question' }">
          <CreativeWorkflowView ref="creativeFlowsRef" />
        </section>
        <section v-if="appState.signedInUserId&&visited.has('ads')" v-show="appState.view === 'ads'" data-workspace-view="ads" class="workspace-view-panel" :class="{ 'workspace-view-panel--chat': 'ads' === 'question' }">
          <AdsView ref="adsRef" />
        </section>
        <section v-if="appState.signedInUserId && visited.has('question')" v-show="appState.view === 'question'" data-workspace-view="question" class="workspace-view-panel" :class="{ 'workspace-view-panel--chat': 'question' === 'question' }">
          <ChatView
          ref="chatRef"
          :status="status"
        />
        </section>
        <section v-if="appState.signedInUserId && visited.has('catalog')" v-show="appState.view === 'catalog'" data-workspace-view="catalog" class="workspace-view-panel" :class="{ 'workspace-view-panel--chat': 'catalog' === 'question' }">
          <CatalogView
          ref="catalogRef"
        />
        </section>
        <section v-if="appState.signedInUserId && visited.has('knowledge')" v-show="appState.view === 'knowledge'" data-workspace-view="knowledge" class="workspace-view-panel" :class="{ 'workspace-view-panel--chat': 'knowledge' === 'question' }">
          <KnowledgeView
          ref="knowledgeRef"
        />
        </section>
        <section v-if="appState.signedInUserId && visited.has('import')" v-show="appState.view === 'import'" data-workspace-view="import" class="workspace-view-panel" :class="{ 'workspace-view-panel--chat': 'import' === 'question' }">
          <ImportView ref="importRef" />
        </section>
        <section v-if="appState.signedInUserId && visited.has('tasks')" v-show="appState.view === 'tasks'" data-workspace-view="tasks" class="workspace-view-panel" :class="{ 'workspace-view-panel--chat': 'tasks' === 'question' }">
          <TasksView ref="tasksRef" />
        </section>
        <section v-if="appState.signedInUserId && visited.has('studio')" v-show="appState.view === 'studio'" data-workspace-view="studio" class="workspace-view-panel" :class="{ 'workspace-view-panel--chat': 'studio' === 'question' }">
          <StudioView ref="studioRef" />
        </section>
        <section v-if="appState.signedInUserId && visited.has('dashboard')" v-show="appState.view === 'dashboard'" data-workspace-view="dashboard" class="workspace-view-panel" :class="{ 'workspace-view-panel--chat': 'dashboard' === 'question' }">
          <DashboardView
          ref="dashboardRef"
        />
        </section>
        <section v-if="appState.signedInUserId && visited.has('feedback')" v-show="appState.view === 'feedback'" data-workspace-view="feedback" class="workspace-view-panel" :class="{ 'workspace-view-panel--chat': 'feedback' === 'question' }">
          <FeedbackView />
        </section>
        <section v-if="appState.signedInUserId && appState.accountRole === 'admin' && visited.has('accounts')" v-show="appState.view === 'accounts'" data-workspace-view="accounts" class="workspace-view-panel" :class="{ 'workspace-view-panel--chat': 'accounts' === 'question' }">
          <AccountsView />
        </section>
        <section v-if="appState.signedInUserId && visited.has('profile')" v-show="appState.view === 'profile'" data-workspace-view="profile" class="workspace-view-panel" :class="{ 'workspace-view-panel--chat': 'profile' === 'question' }">
          <ProfileView ref="profileRef" />
        </section>
        </WorkspaceErrorBoundary>
          </div>
        </main>
      </div>
      <!-- 原固定版权行占用工作画布：<footer class="shell__footer">© 2026 NES AI. All rights reserved.</footer> -->
    </div>
    <main v-else id="main-workspace" class="auth-stage" tabindex="-1">
      <section v-if="!appState.authResolved || appState.authLoading || appState.authError" class="auth-connection">
        <span class="auth-connection__mark" aria-hidden="true">{{ appState.authError ? "!" : "…" }}</span>
        <p class="auth-connection__eyebrow">QA CORE WORKSPACE</p>
        <h1>{{ appState.authError ? "暂时无法连接" : "正在连接工作台" }}</h1>
        <p>{{ appState.authError || "正在确认登录状态，请稍候。" }}</p>
        <button v-if="appState.authError" type="button" :disabled="appState.authLoading" @click="retryConnection">重新连接</button>
      </section>
      <AuthPage v-else :message="appState.loginMessage" />
    </main>
    <CommandPalette v-if="appState.signedInUserId" @action="onPaletteAction" />
    <GlobalAppearance v-if="appState.signedInUserId" />
    <AppToaster />
  </div>
</template>
<style scoped>
.app-root { position: relative; isolation: isolate; min-height: 100dvh; }
.shell { position: relative; isolation: isolate; display: grid; grid-template-columns: var(--rail-width) minmax(0,1fr); grid-template-rows: var(--topbar-height) auto minmax(0,1fr); height: 100dvh; min-width: 960px; overflow: hidden; }
.shell--compact { grid-template-columns: var(--rail-width-compact) minmax(0,1fr); }
.shell__header { grid-column: 2; position: relative; z-index: 30; display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 0 28px; background: var(--surface); border-bottom: 1px solid var(--line-soft); }
/* 标页：当前页标题左落一道朱砂书签。书签吃进左侧留白（负边距），
   标题本身的左缘仍与下方内容栅格对齐。 */
.shell__heading { display: flex; align-items: center; gap: 13px; min-width: 0; margin-left: -15px; }
.shell__heading::before { content: ""; flex: none; width: 2px; height: 17px; border-radius: 1px; background: var(--seal); }
/* 中文标题不加负字距：全角字在收字距时会挤在一起，重量靠字号而非字重。 */
.shell__heading h1 { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 19px; font-weight: 600; line-height: 1.25; letter-spacing: 0; }
.shell__header-actions { display: flex; align-items: center; gap: 14px; flex-shrink: 0; }
.shell__main { position: relative; z-index: 1; grid-column: 2; grid-row: 3; min-width: 0; min-height: 0; background: color-mix(in srgb,var(--paper) 94%,transparent); }
.shell__view { display: flex; flex-direction: column; height: 100%; min-width: 0; min-height: 0; overflow: hidden; }
.shell__content { flex: 1; min-height: 0; min-width: 0; overflow: auto; overscroll-behavior: contain; scroll-padding: 24px; }
.shell__view--chat .shell__content { overflow: hidden; }
.auth-stage { display: grid; place-items: start center; min-height: 100dvh; padding: clamp(18px,4vw,54px); }
.auth-connection { width: min(440px,100%); padding: 34px; border: 1px solid var(--line-soft); border-radius: 16px; background: var(--surface); text-align: center; }
.auth-connection__mark { display: grid; place-items: center; width: 42px; height: 42px; margin: 0 auto 18px; border-radius: 13px; background: var(--seal-wash); color: var(--seal-deep); font-family: var(--font-mono); font-size: 18px; }
.auth-connection__eyebrow { margin: 0 0 8px !important; color: var(--seal-deep) !important; font-family: var(--font-mono); font-size: 10px !important; letter-spacing: .12em; }
.auth-connection h1 { margin: 0; color: var(--ink); font-size: 22px; }
.auth-connection p { margin: 10px 0 0; color: var(--ink-muted); font-size: 12px; line-height: 1.8; }
.auth-connection button { min-height: 38px; margin-top: 20px; padding: 0 18px; border-radius: 7px; background: var(--seal-solid); color: var(--seal-ink); font-size: 12px; font-weight: 600; }
@media(max-width:1180px) { .shell__header { padding-inline: 22px; } }
@media(max-width:520px) { .auth-stage { padding: 12px; } }
@media(max-height:700px) { .auth-stage { padding-block: 12px; } }
</style>

<style scoped>
.workspace-view-panel {min-width:0;min-height:0;}
.workspace-view-panel--chat {height:100%;}
</style>
