<script setup>
/** Each Studio route reads only its own activity; forms survive route changes. */
// 原导入含子页面回顶使用的 nextTick。
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";

import { api } from "../api/client.js";
// 原导入：import { appState, notify } from "../state/app.js";
import { appState, notify, openStudioSection as selectStudioSection } from "../state/app.js";
import { domainLabel, studioStateLabel } from "../state/labels.js";
import { createInteractionGuard, createResourceLoader } from "../state/studio-requests.js";
import StudioAgents from "../components/studio/StudioAgents.vue";
import StudioEval from "../components/studio/StudioEval.vue";
import StudioReleases from "../components/studio/StudioReleases.vue";
import StudioRuns from "../components/studio/StudioRuns.vue";
import StudioWorkflows from "../components/studio/StudioWorkflows.vue";
import AppButton from "../components/ui/AppButton.vue";
import AppMetric from "../components/ui/AppMetric.vue";
import AppTag from "../components/ui/AppTag.vue";

const sections = ["agents", "workflows", "runs", "releases", "eval"];
const data = reactive({ platform: null, agents: null, workflows: null, releases: null, runs: null, eval: null });
const errors = reactive({});
const pending = reactive({});
const loaded = reactive({});
const busyReleaseId = ref("");
const busyReleaseAction = ref("");
const interaction = createInteractionGuard(() => appState.authEpoch);
const activeSection = computed(() => sections.includes(appState.studioSection) ? appState.studioSection : "agents");
const currentError = computed(() => errors[activeSection.value] || "");
const initialLoading = computed(() => pending[activeSection.value] && data[activeSection.value] === null);
const loader = createResourceLoader({
  platform: () => api.platform(), agents: () => api.agents(), workflows: () => api.workflows(),
  runs: () => api.agentRuns(), releases: () => api.releases(), eval: () => api.evalBaseline(),
}, {
  result(name, value) {
    const object = value && typeof value === "object" && !Array.isArray(value);
    const valid = name === "platform" ? object : name === "eval" ? object || value === null : Array.isArray(value);
    if (!valid) throw new Error("服务返回格式错误，请重试。");
    data[name] = value; errors[name] = ""; loaded[name] = true;
  },
  error(name, cause) { errors[name] = cause.message; },
  pending(name, value) { pending[name] = value; },
});

async function refresh(section = activeSection.value, options = {}) {
  const selected = sections.includes(section) ? section : activeSection.value;
  const results = await Promise.all([loader.load("platform", options), loader.load(selected, options)]);
  return results.every(Boolean);
}
// Kept for command integrations using the old ref interface.
function load(options = {}) { return refresh(activeSection.value, options); }
async function definitionsChanged(section) {
  await refresh(section, { afterPending: true });
}

async function runReleaseAction({ releaseId, action, rowVersion, percent }) {
  if (busyReleaseId.value) return;
  if (!releaseId || !Number.isInteger(rowVersion) || rowVersion < 1) {
    notify("候选版本锁缺失，请刷新后重试。", "error");
    return;
  }
  busyReleaseId.value = releaseId;
  busyReleaseAction.value = action;
  const stillCurrent = interaction.capture();
  try {
    const body = action === "rollout"
      ? { expected_row_version: rowVersion, percent }
      : { expected_row_version: rowVersion };
    const result = await api.releaseAction(releaseId, action, body);
    if (!stillCurrent()) return;
    notify(`候选已更新：${studioStateLabel(result.state)}`, "success");
  } catch (error) {
    if (stillCurrent()) notify(error.message, "error");
  } finally {
    // Refresh even after a conflict/timeout; a retry must use the server's current lock.
    if (stillCurrent()) await refresh("releases", { afterPending: true });
    busyReleaseId.value = "";
    busyReleaseAction.value = "";
  }
}

const recordingDetail = computed(() => {
  if (data.platform?.run_recording_state === "mock_ephemeral") return "进程内合成记录";
  if (data.platform?.run_recording_state === "postgresql_persisted") return "仅持久化运行元数据";
  return "记录未启用";
});
/* 原子页面重复强制回顶，与 App.vue 按工作区／子栏恢复位置冲突：
function scrollToSection() {
  nextTick(() => document.querySelector(".shell__content")?.scrollTo({ top: 0, behavior: "instant" }));
}
watch([() => appState.view, () => appState.studioSection], ([view]) => {
  if (view === "studio") scrollToSection();
});
onMounted(() => { refresh(); scrollToSection(); });
onBeforeUnmount(() => { loader.dispose(); interaction.dispose(); });
defineExpose({ refresh, load, scrollToSection });
*/
// 滚动位置统一由 App.vue 维护，首次进入从顶部开始，再次进入恢复原位置。
onMounted(() => { refresh(); });
onBeforeUnmount(() => { loader.dispose(); interaction.dispose(); });
defineExpose({ refresh, load });
</script>

<template>
  <div class="view-root studio">
    <nav class="studio__section-tabs creative-tabs" aria-label="智能体功能">
      <button v-for="item in [{id:'agents',label:'智能体'},{id:'workflows',label:'工作流'},{id:'runs',label:'运行'},{id:'releases',label:'发布'},{id:'eval',label:'评测'}]" :key="item.id" type="button" :aria-current="activeSection===item.id?'page':undefined" :aria-selected="activeSection===item.id" @click="selectStudioSection(item.id)">{{item.label}}</button>
    </nav>
    <div v-if="!currentError" class="studio__toolbar">
      <AppButton variant="outline" size="sm" :busy="Boolean(pending[activeSection])" @click="refresh()">刷新</AppButton>
    </div>
    <div v-if="currentError" class="studio__error" role="alert">
      <span>{{ currentError }}</span>
      <AppButton variant="outline" size="sm" :busy="Boolean(pending[activeSection])" @click="refresh()">重试</AppButton>
    </div>
    <p v-if="initialLoading" class="helper-text" role="status">正在读取…</p>

    <section v-show="activeSection === 'agents'" id="studio-agents" :aria-busy="Boolean(pending.agents)">
      <StudioAgents v-if="data.agents" :agents="data.agents" @changed="definitionsChanged('agents')" />
    </section>
    <section v-show="activeSection === 'workflows'" id="studio-workflows" :aria-busy="Boolean(pending.workflows)">
      <StudioWorkflows v-if="data.workflows" :workflows="data.workflows" @changed="definitionsChanged('workflows')" />
    </section>
    <section v-show="activeSection === 'runs'" id="studio-runs" :aria-busy="Boolean(pending.runs)">
      <StudioRuns v-if="data.runs" :runs="data.runs" />
    </section>
    <section v-show="activeSection === 'releases'" id="studio-releases" :aria-busy="Boolean(pending.releases)">
      <StudioReleases v-if="data.releases" :candidates="data.releases" :busy-release-id="busyReleaseId" :busy-action="busyReleaseAction" :actions-disabled="Boolean(errors.releases)" @action="runReleaseAction" />
    </section>
    <section v-show="activeSection === 'eval'" id="studio-eval" :aria-busy="Boolean(pending.eval)">
      <StudioEval v-if="loaded.eval" :baseline="data.eval" />
    </section>

    <details class="studio__overview">
      <summary>运行配置</summary>
      <p v-if="errors.platform" class="helper-text studio__platform-error">{{ errors.platform }}</p>
      <div v-else-if="data.platform" class="studio__configuration">
        <div class="studio__metrics">
          <AppMetric label="执行模式" :value="studioStateLabel(data.platform.workflow_execution_state)" />
          <AppMetric label="问答引擎" :value="studioStateLabel(data.platform.active_runtime)" :detail="data.platform.active_runtime_ref || ''" />
          <AppMetric label="运行记录" :value="studioStateLabel(data.platform.run_recording_state)" :detail="recordingDetail" />
          <AppMetric label="定义存储" :value="data.platform.definition_store_state === 'postgresql_persisted' ? '版本存储' : '代码注册表'" />
        </div>
        <div v-if="data.platform.domains?.length" class="studio__domains">
          <AppTag v-for="domain in data.platform.domains" :key="domain.domain" tone="outline">{{ domainLabel(domain.domain) }}</AppTag>
        </div>
      </div>
      <p v-else class="helper-text">正在读取配置…</p>
    </details>
  </div>
</template>

<style scoped>
.studio { min-width: 0; padding-top: var(--space-4); row-gap: var(--space-4); }
.studio > section { min-width: 0; }
/* 分区动作条：只承载当前分区的操作，压到内容上缘，别在页标题下留一条空带。 */
.studio__toolbar { display: flex; align-items: center; justify-content: flex-end; margin-bottom: calc(var(--space-2) * -1); }
.studio__error { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); padding: var(--space-3); border: 1px solid var(--brick-line); border-radius: var(--radius); background: var(--brick-soft); color: var(--brick); overflow-wrap: anywhere; }
.studio__overview { margin-top: var(--space-3); border-top: 1px solid var(--line-soft); }
.studio__overview summary { padding: var(--space-3) 0; color: var(--ink-soft); font-size: var(--text-sm); cursor: pointer; }
.studio__configuration { display: grid; gap: var(--space-3); padding: var(--space-3) 0; }
.studio__metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: var(--space-3); }
.studio__domains { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.studio__platform-error { color: var(--brick); }
</style>
