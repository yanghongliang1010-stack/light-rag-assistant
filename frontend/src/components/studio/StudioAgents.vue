<!--
  QA Core 模块说明：frontend/src/components/studio/StudioAgents.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 智能体目录：左侧按域选择，右侧查看职责规范、工具权限与版本维护。 */
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";

import { api } from "../../api/client.js";
import { appState, notify } from "../../state/app.js";
import { createInteractionGuard, createRequestRevision, prepareDraft, sameDraft } from "../../state/studio-requests.js";
import { AGENT_ROLE_LABELS, DOMAIN_ORDER, domainLabel, studioStateLabel, toolLabel } from "../../state/labels.js";
import AppButton from "../ui/AppButton.vue";
import AppEmpty from "../ui/AppEmpty.vue";
import AppField from "../ui/AppField.vue";
import AppSplit from "../ui/AppSplit.vue";
import AppTag from "../ui/AppTag.vue";

const props = defineProps({
  agents: { type: Array, default: null },
});

const emit = defineEmits(["changed"]);
const selectedKey = ref("");
const filter = ref("");
const history = reactive({ items: [], open: false, loading: false, error: "" });
const draftOpen = ref(false);
const draftForms = reactive({});
const selectionRevision = createRequestRevision();
const draftBusy = ref("");
const versionBusy = ref("");
let historySequence = 0;
const draftResult = reactive({ tone: "", text: "" });
const copiedPath = ref("");
let copiedPathTimer;
const interaction = createInteractionGuard(() => appState.authEpoch);
const candidateForm = ref(null);
const candidateError = ref("");

const list = computed(() => props.agents || []);
const selected = computed(() => list.value.find((agent) => agent.agent_key === selectedKey.value) || list.value[0] || null);
watch(selected, (agent) => {
  if (agent && !draftForms[agent.agent_key]) draftForms[agent.agent_key] = {
    source_version: agent.version, version: "", display_name: agent.display_name, description: agent.description,
  };
}, { immediate: true, flush: "sync" });
const draftForm = computed(() => draftForms[selected.value?.agent_key] || {});
watch(draftForm, () => { draftResult.text = ""; }, { deep: true });
onBeforeUnmount(() => { historySequence += 1; selectionRevision.invalidate(); interaction.dispose(); clearTimeout(copiedPathTimer); });

watch(
  list,
  (agents) => {
    if (!agents.length) return;
    if (!agents.some((agent) => agent.agent_key === selectedKey.value)) {
      selectedKey.value = agents[0].agent_key;
    }
  },
  { immediate: true },
);

watch(() => selected.value ? `${selected.value.agent_key}@${selected.value.version}` : "", () => {
  selectionRevision.invalidate();
  historySequence++;
  history.open = false;
  history.items = [];
  history.error = "";
  history.loading = false;
  draftOpen.value = false;
  draftResult.text = "";
  candidateForm.value = null;
  candidateError.value = "";
}, { immediate: true });

const grouped = computed(() => {
  const keyword = filter.value.trim().toLocaleLowerCase("zh-CN");
  const map = new Map();
  for (const agent of list.value) {
    if (keyword && !`${agent.display_name}${agent.agent_key}`.toLocaleLowerCase("zh-CN").includes(keyword)) {
      continue;
    }
    const key = DOMAIN_ORDER.includes(agent.domain) ? agent.domain : "未归类";
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(agent);
  }
  return [...map.entries()];
});

async function copyPath(path) {
  if (!path) return;
  const stillCurrent = interaction.capture();
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(path);
    } else {
      const temporary = document.createElement("textarea");
      temporary.value = path;
      temporary.setAttribute("readonly", "");
      temporary.style.position = "fixed";
      temporary.style.opacity = "0";
      document.body.appendChild(temporary);
      temporary.select();
      let copied;
      try { copied = document.execCommand("copy"); } finally { temporary.remove(); }
      if (!copied) throw new Error("COPY_FAILED");
    }
    if (!stillCurrent()) return;
    copiedPath.value = path;
    clearTimeout(copiedPathTimer);
    copiedPathTimer = window.setTimeout(() => {
      if (copiedPath.value === path) copiedPath.value = "";
    }, 1400);
  } catch {
    if (stillCurrent()) notify("复制失败，请手动选择路径文本。", "error");
  }
}

async function toggleHistory(refresh = false) {
  const sequence = ++historySequence;
  const agent = selected.value;
  if (!agent) return;
  if (history.open && !refresh) {
    history.open = false;
    history.loading = false;
    return;
  }
  history.open = true;
  history.loading = true;
  history.error = "";
  try {
    const result = await api.agentVersions(agent.agent_key);
    if (!Array.isArray(result)) throw new Error("版本记录格式错误，请重试。");
    if (sequence === historySequence) history.items = result;
  } catch (error) {
    if (sequence === historySequence) { history.error = error.message; history.items = []; }
  } finally {
    if (sequence === historySequence) history.loading = false;
  }
}

async function submitDraft(action) {
  if (draftBusy.value || versionBusy.value || !selected.value) return;
  const agent = selected.value;
  const raw = { ...draftForm.value };
  const snapshot = prepareDraft(raw);
  if (snapshot.error) { draftResult.tone = "error"; draftResult.text = snapshot.error; return; }
  const revision = selectionRevision.next();
  const stillCurrent = interaction.capture();
  const isCurrent = () => stillCurrent() && selectionRevision.current(revision) && sameDraft(raw, draftForm.value);
  draftBusy.value = action;
  draftResult.tone = "";
  draftResult.text = "";
  try {
    const body = await (action === "validate"
      ? api.validateAgentDraft(agent.agent_key, snapshot.body)
      : api.createAgentDraft(agent.agent_key, snapshot.body));
    if (!stillCurrent()) return;
    if (action === "create") {
      if (!isCurrent() || appState.view !== "studio" || appState.studioSection !== "agents") notify(`已创建草稿 ${body.agent_key}@${body.version}。`, "success");
      emit("changed");
    }
    if (!isCurrent()) return;
    draftResult.tone = "ok";
    draftResult.text = action === "validate" ? "校验通过" : `${body.version} 草稿已创建`;
    if (action === "create") await toggleHistory(true);
  } catch (error) {
    if (!isCurrent()) return;
    draftResult.tone = "error";
    draftResult.text = error.message;
  } finally {
    draftBusy.value = "";
  }
}
function validateDraft() { return submitDraft("validate"); }
function createDraft() { return submitDraft("create"); }

async function registerBaseline(version, rowVersion) {
  if (draftBusy.value || versionBusy.value) return;
  const agent = selected.value;
  if (!agent || !rowVersion) {
    notify("智能体版本锁缺失，请刷新后重试。", "error");
    return;
  }
  versionBusy.value = "baseline";
  const stillCurrent = interaction.capture();
  try {
    await api.agentReleaseBaseline(agent.agent_key, {
      agent_version: version,
      expected_agent_row_version: rowVersion,
    });
    if (!stillCurrent()) return;
    notify(`${agent.agent_key}@${version} 已登记为稳定回滚基线。`, "success");
    emit("changed");
  } catch (error) {
    if (stillCurrent()) notify(error.message, "error");
  } finally {
    if (stillCurrent() && selected.value?.agent_key === agent.agent_key && history.open) await toggleHistory(true);
    versionBusy.value = "";
  }
}

function prepareCandidate(version, rowVersion) {
  const planned = new Date(Date.now() + 10 * 60 * 1000);
  const localDate = new Date(planned.getTime() - planned.getTimezoneOffset() * 60 * 1000);
  candidateForm.value = { version, rowVersion, effectiveFrom: localDate.toISOString().slice(0, 16) };
  candidateError.value = "";
}

async function createCandidate() {
  if (draftBusy.value || versionBusy.value) return;
  const { version, rowVersion, effectiveFrom: scheduled } = candidateForm.value || {};
  const agent = selected.value;
  if (!agent || !rowVersion) {
    notify("智能体版本锁缺失，请刷新后重试。", "error");
    return;
  }
  const parsed = new Date(scheduled);
  if (Number.isNaN(parsed.getTime()) || parsed.getTime() <= Date.now()) {
    candidateError.value = "选择晚于当前时间的生效时间。";
    return;
  }
  const effectiveFrom = parsed.toISOString();
  versionBusy.value = "candidate";
  const stillCurrent = interaction.capture();
  try {
    await api.agentReleaseCandidate(agent.agent_key, {
      agent_version: version,
      expected_agent_row_version: rowVersion,
      effective_from: effectiveFrom,
    });
    if (!stillCurrent()) return;
    notify(`${agent.agent_key}@${version} 候选已创建，下一步执行 G1–G4。`, "success");
    emit("changed");
    if (selected.value?.agent_key === agent.agent_key) candidateForm.value = null;
  } catch (error) {
    if (stillCurrent()) notify(error.message, "error");
  } finally {
    if (stillCurrent() && selected.value?.agent_key === agent.agent_key && history.open) {
      await toggleHistory(true);
      const current = history.items.find((item) => item.version === version);
      if (current && candidateForm.value?.version === version) candidateForm.value.rowVersion = current.row_version;
    }
    versionBusy.value = "";
  }
}
</script>

<template>
  <div class="agents">
    <AppEmpty
      v-if="!list.length"
      icon="agent"
      title="暂无已登记智能体"
      description="检查智能体定义后刷新。"
    />

    <AppSplit
      v-else
      direction="horizontal"
      storage-key="studio:agents"
      :initial="240"
      :min="184"
      :max="360"
      :stack-below="1080"
    >
      <template #first>
      <aside class="agents__directory">
        <label class="sr-only" for="agent-filter">搜索智能体</label>
        <input id="agent-filter" v-model="filter" type="search" placeholder="搜索智能体…" autocomplete="off" />
        <div class="agents__groups">
          <section v-for="[domain, items] in grouped" :key="domain" class="agents__group">
            <h4>{{ domainLabel(domain) }}</h4>
            <button
              v-for="agent in items"
              :key="agent.agent_key"
              class="agents__item"
              :class="{ 'is-selected': selected && agent.agent_key === selected.agent_key }"
              type="button"
              :aria-pressed="selected && agent.agent_key === selected.agent_key"
              @click="selectedKey = agent.agent_key"
            >
              <strong>{{ agent.display_name }}</strong>
              <span>{{ AGENT_ROLE_LABELS[agent.role] || "受控角色" }}</span>
            </button>
          </section>
          <p v-if="!grouped.length" class="helper-text">没有匹配的智能体。</p>
        </div>
      </aside>
      </template>

      <template #second>
      <article v-if="selected" class="agents__detail">
        <header class="agents__detail-head">
          <div>
            <h3>{{ selected.display_name }}</h3>
            <p class="helper-text">{{ selected.description }}</p>
          </div>
          <AppTag :tone="selected.state === 'registered' ? 'olive' : 'amber'">
            {{ studioStateLabel(selected.state) }}
          </AppTag>
        </header>

        <div class="agents__facts">
          <span>业务域：{{ domainLabel(selected.domain) }}</span>
          <span>职责：{{ AGENT_ROLE_LABELS[selected.role] || "受控角色" }}</span>
          <span>最小权限：只读</span>
          <span v-if="selected.can_delegate">可委派</span>
          <span class="mono">{{ selected.agent_key }}@{{ selected.version }}</span>
        </div>

        <details class="agents__block">
          <summary>工具权限 · {{ (selected.tool_names || []).length }} 项</summary>
          <div class="agents__tags">
            <AppTag v-for="name in selected.tool_names || []" :key="name" tone="outline">
              {{ toolLabel(name) }}
            </AppTag>
            <AppTag v-if="!(selected.tool_names || []).length" tone="neutral">未配置业务工具</AppTag>
          </div>
        </details>

        <details class="agents__block">
          <summary>技能规范 · {{ (selected.skills || []).length }} 项</summary>
          <div v-if="(selected.skills || []).length" class="skills">
            <article v-for="skill in selected.skills" :key="skill.name" class="skill">
              <header>
                <strong>{{ skill.title || skill.name }}</strong>
                <AppTag tone="outline" mono>{{ skill.name }}</AppTag>
              </header>
              <p class="helper-text">{{ skill.description || "未填写说明" }}</p>
              <p class="helper-text">内容版本 {{ skill.revision || "未登记" }}</p>
              <div class="skill__source">
                <code>{{ skill.source_path }}</code>
                <AppButton variant="ghost" size="sm" @click="copyPath(skill.source_path)">
                  {{ copiedPath === skill.source_path ? "已复制" : "复制路径" }}
                </AppButton>
              </div>
            </article>
          </div>
          <AppEmpty v-else icon="book" title="未绑定技能规范" />
        </details>

        <div v-if="selected.row_version" class="agents__actions">
          <AppButton variant="outline" size="sm" @click="toggleHistory()">
            {{ history.open ? "收起版本与发布" : "版本与发布" }}
          </AppButton>
          <AppButton variant="ghost" size="sm" @click="draftOpen = !draftOpen">
            {{ draftOpen ? "收起草稿维护" : "维护草稿" }}
          </AppButton>
        </div>

        <div v-if="history.open" class="agents__history">
          <p v-if="history.loading" class="helper-text">正在读取版本…</p>
          <div v-else-if="history.error" role="alert">
            <p class="helper-text agents__error">{{ history.error }}</p>
            <AppButton variant="outline" size="sm" @click="toggleHistory(true)">重试</AppButton>
          </div>
          <template v-else>
            <p class="helper-text">
              草稿创建候选后，在发布页完成评测与批准。
            </p>
            <ol class="versions">
              <li v-for="item in history.items" :key="item.version" class="version">
                <div class="version__main">
                  <strong>{{ item.version }}</strong>
                  <AppTag :tone="item.state === 'registered' ? 'olive' : 'amber'">
                    {{ studioStateLabel(item.state) }}
                  </AppTag>
                </div>
                <AppButton
                  v-if="item.state === 'registered'"
                  variant="outline"
                  size="sm"
                  :disabled="Boolean(draftBusy || versionBusy)"
                  @click="registerBaseline(item.version, item.row_version)"
                >
                  登记稳定基线
                </AppButton>
                <AppButton
                  v-else-if="item.state === 'draft'"
                  variant="outline"
                  size="sm"
                  :disabled="Boolean(draftBusy || versionBusy)"
                  @click="prepareCandidate(item.version, item.row_version)"
                >
                  创建发布候选
                </AppButton>
              </li>
            </ol>
          </template>
        </div>

        <form v-if="candidateForm" class="agents__candidate-form" @submit.prevent="createCandidate">
          <AppField :label="`${candidateForm.version} 计划生效时间`" :error="candidateError" required>
            <template #default="{ id }">
              <input :id="id" v-model="candidateForm.effectiveFrom" type="datetime-local" required :disabled="Boolean(versionBusy)" @input="candidateError = ''" />
            </template>
          </AppField>
          <div class="agents__actions">
            <AppButton type="submit" variant="primary" size="sm" :busy="versionBusy === 'candidate'" :disabled="Boolean(draftBusy || versionBusy)">确认创建候选</AppButton>
            <AppButton variant="ghost" size="sm" :disabled="Boolean(versionBusy)" @click="candidateForm = null">取消</AppButton>
          </div>
        </form>

        <form v-if="draftOpen && selected.row_version" class="agents__draft" @submit.prevent="createDraft">
          <p class="helper-text">
            仅修改名称与说明，权限与技能继承来源版本。
          </p>
          <div class="agents__draft-grid">
            <AppField label="来源版本">
              <template #default="{ id }">
                <input :id="id" :value="draftForm.source_version" readonly />
              </template>
            </AppField>
            <AppField label="新草稿版本" required hint="例如 v2">
              <template #default="{ id }">
                <input :id="id" v-model="draftForm.version" maxlength="16" placeholder="v2" required pattern="v[1-9][0-9]*" :disabled="Boolean(draftBusy)" />
              </template>
            </AppField>
          </div>
          <AppField label="显示名称" required>
            <template #default="{ id }">
              <input :id="id" v-model="draftForm.display_name" maxlength="128" required :disabled="Boolean(draftBusy)" />
            </template>
          </AppField>
          <AppField label="说明" required>
            <template #default="{ id }">
              <textarea :id="id" v-model="draftForm.description" maxlength="512" rows="3" required :disabled="Boolean(draftBusy)"></textarea>
            </template>
          </AppField>
          <div class="agents__draft-actions">
            <AppButton variant="outline" size="sm" :disabled="Boolean(draftBusy || versionBusy)" :busy="draftBusy === 'validate'" @click="validateDraft">
              校验草稿
            </AppButton>
            <AppButton variant="primary" size="sm" type="submit" :disabled="Boolean(draftBusy || versionBusy)" :busy="draftBusy === 'create'">
              创建草稿
            </AppButton>
            <span
              v-if="draftResult.text"
              class="helper-text" role="status"
              :class="{ 'agents__error': draftResult.tone === 'error' }"
            >
              {{ draftResult.text }}
            </span>
          </div>
        </form>


      </article>
      </template>
    </AppSplit>
  </div>
</template>

<style scoped>
.agents__directory {
  position: sticky;
  top: 16px;
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--surface-warm);
}

.agents__directory input {
  width: 100%;
  min-height: 34px;
  padding: 6px var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface);
}

.agents__groups {
  display: grid;
  gap: var(--space-3);
  max-height: 58vh;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.agents__group {
  display: grid;
  gap: var(--space-1);
}

.agents__group h4 {
  margin: var(--space-2) 0 var(--space-1);
  color: var(--ink-faint);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: var(--tracking-wide);
}

.agents__item {
  display: grid;
  gap: 2px;
  padding: var(--space-2) var(--space-3);
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  text-align: left;
  color: var(--ink-soft);
}

.agents__item strong {
  font-size: var(--text-sm);
  font-weight: 600;
}

.agents__item span {
  color: var(--ink-muted);
  font-size: var(--text-xs);
}

.agents__item:hover {
  background: var(--surface-hover);
}

/* 选中项沿用全局的朱砂书签语言。 */
.agents__item.is-selected {
  border-color: var(--seal-line);
  background: var(--seal-wash);

  color: var(--seal-deep);
}

.agents__detail {
  display: grid;
  gap: var(--space-4);
  padding: var(--space-5) var(--space-6);
  background: var(--surface);
}

.agents__detail-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
}

.agents__detail-head h3 {
  font-family: var(--font-sans);
  font-size: var(--text-lg);
}

.agents__facts {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-4);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-warm);
  color: var(--ink-soft);
  font-size: var(--text-sm);
}

.agents__block {
  display: block;
}
.agents__block summary { cursor: pointer; font-size: var(--text-sm); color: var(--ink-soft); }
.agents__block[open] summary { margin-bottom: var(--space-3); }

.agents__tags {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.skills {
  display: grid;
  gap: var(--space-3);
}

.skill {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-warm);
}

.skill header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
}

.skill__source {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  padding-top: var(--space-2);
  border-top: 1px solid var(--line-soft);
}

.skill__source code {
  min-width: 0;
  color: var(--ink-muted);
  overflow-wrap: anywhere;
}

.agents__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.agents__history {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-warm);
}

.versions {
  display: grid;
  gap: var(--space-2);
}

.version {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface);
}

.version__main {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}

/* 草稿区是工作区，不是主操作或当前项：用纸色与发丝线承载。 */
.agents__draft {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-warm);
}

.agents__draft-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: var(--space-3);
}

.agents__draft-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.agents__error {
  color: var(--brick);
}

.agents__detail-head { flex-wrap: wrap; }
.agents__detail { min-width: 0; }
.agents__detail p { overflow-wrap: anywhere; }
.agents__facts { padding: var(--space-2) 0; border: 0; background: transparent; gap: var(--space-3); }
.agents__candidate-form { display: grid; gap: var(--space-3); padding: var(--space-3) 0; border-top: 1px solid var(--line-soft); }
@media (max-width: 1080px) { .agents__groups { max-height: 210px; } .agents__directory { position: static; } .agents__detail { padding: var(--space-4); } }
</style>
