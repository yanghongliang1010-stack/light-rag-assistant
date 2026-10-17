<!--
  QA Core 模块说明：frontend/src/components/studio/StudioWorkflows.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 工作流目录：按域分组、查看版本差异、维护草稿并登记发布候选。 */
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";

import { api } from "../../api/client.js";
import { appState, notify } from "../../state/app.js";
import { createInteractionGuard, prepareDraft, sameDraft } from "../../state/studio-requests.js";
import { DOMAIN_ORDER, domainLabel, studioStateLabel } from "../../state/labels.js";
import AppButton from "../ui/AppButton.vue";
import AppEmpty from "../ui/AppEmpty.vue";
import AppField from "../ui/AppField.vue";
import AppTag from "../ui/AppTag.vue";
import WorkflowGraph from "./WorkflowGraph.vue";
import {openWorkflow} from '../../state/creative-workspace.js';

const props = defineProps({
  workflows: { type: Array, default: null },
});

const emit = defineEmits(["changed"]);
const interaction = createInteractionGuard(() => appState.authEpoch);
const openKey = ref("");
let historySequence = 0;
const history = reactive({ items: [], loading: false, error: "", diffs: {}, diffPending: {} });
const draftOpen = ref("");
const draftForms = reactive({});
const draftBusy = ref("");
const versionBusy = ref("");
const draftResult = reactive({});
watch(draftForms, () => {
  for (const key of Object.keys(draftResult)) {
    const result = draftResult[key];
    if (result.snapshot && !sameDraft(result.snapshot, draftForms[key])) delete draftResult[key];
  }
}, { deep: true });
onBeforeUnmount(() => { historySequence += 1; interaction.dispose(); });

const grouped = computed(() => {
  const map = new Map();
  for (const workflow of props.workflows || []) {
    const key = DOMAIN_ORDER.includes(workflow.domain) ? workflow.domain : "未归类";
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(workflow);
  }
  return [...map.entries()];
});

function ensureForm(workflow) {
  if (!draftForms[workflow.workflow_key]) {
    draftForms[workflow.workflow_key] = {
      source_version: workflow.version,
      version: "",
      display_name: workflow.display_name,
      description: workflow.description,
    };
  }
  return draftForms[workflow.workflow_key];
}

async function toggleHistory(workflow, refresh = false) {
  const sequence = ++historySequence;
  const key = workflow.workflow_key;
  if (openKey.value === key && !refresh) {
    openKey.value = "";
    history.loading = false;
    return;
  }
  openKey.value = key;
  history.loading = true;
  history.error = "";
  if (!refresh) history.items = [];
  history.diffs = {};
  history.diffPending = {};
  try {
    const versions = await api.workflowVersions(key);
    if (!Array.isArray(versions)) throw new Error("版本记录格式错误，请重试。");
    if (sequence !== historySequence) return;
    history.items = versions;
  } catch (error) {
    if (sequence === historySequence) history.error = error.message;
  } finally {
    if (sequence === historySequence) history.loading = false;
  }
}

async function loadDiff(workflow, version) {
  const sequence = historySequence;
  const key = workflow.workflow_key;
  const newest = history.items[0]?.version;
  if (!newest || newest === version || history.diffPending[version]) return;
  history.diffPending[version] = true;
  try {
    const result = await api.workflowDiff(key, version, newest);
    if (sequence !== historySequence) return;
    history.diffs[version] = result.changed_fields?.length ? result.changed_fields.join("、") : "定义字段一致";
  } catch (error) {
    if (sequence === historySequence) history.diffs[version] = error.message;
  } finally {
    if (sequence === historySequence) history.diffPending[version] = false;
  }
}

async function submitDraft(workflow, action) {
  if (draftBusy.value || versionBusy.value) return;
  const key = workflow.workflow_key;
  const raw = { ...ensureForm(workflow) };
  const snapshot = prepareDraft(raw);
  if (snapshot.error) { draftResult[key] = { tone: "error", text: snapshot.error, snapshot: raw }; return; }
  const stillCurrent = interaction.capture();
  const isCurrent = () => stillCurrent() && sameDraft(raw, ensureForm(workflow));
  draftBusy.value = `${key}:${action}`;
  draftResult[key] = { tone: "", text: "", snapshot: raw };
  try {
    const body = await (action === "validate"
      ? api.validateWorkflowDraft(key, snapshot.body)
      : api.createWorkflowDraft(key, snapshot.body));
    if (!stillCurrent()) return;
    if (action === "create") {
      if (!isCurrent() || appState.view !== "studio" || appState.studioSection !== "workflows") notify(`已创建草稿 ${body.workflow_key}@${body.version}。`, "success");
      emit("changed");
    }
    if (!isCurrent()) return;
    draftResult[key] = { tone: "ok", text: action === "validate" ? "校验通过" : `${body.version} 草稿已创建`, snapshot: raw };
    if (action === "create" && (!openKey.value || openKey.value === key)) await toggleHistory(workflow, true);
  } catch (error) {
    if (isCurrent()) draftResult[key] = { tone: "error", text: error.message, snapshot: raw };
  } finally {
    draftBusy.value = "";
  }
}
function validateDraft(workflow) { return submitDraft(workflow, "validate"); }
function createDraft(workflow) { return submitDraft(workflow, "create"); }

async function registerBaseline(workflow, version, rowVersion) {
  if (draftBusy.value || versionBusy.value) return;
  if (!rowVersion) {
    notify("工作流版本锁缺失，请刷新后重试。", "error");
    return;
  }
  versionBusy.value = `${workflow.workflow_key}:baseline`;
  const stillCurrent = interaction.capture();
  try {
    await api.workflowReleaseBaseline(workflow.workflow_key, {
      workflow_version: version,
      expected_workflow_row_version: rowVersion,
    });
    if (!stillCurrent()) return;
    notify(`${workflow.workflow_key}@${version} 已登记为稳定回滚基线。`, "success");
    emit("changed");
  } catch (error) {
    if (stillCurrent()) notify(error.message, "error");
  } finally {
    if (stillCurrent() && openKey.value === workflow.workflow_key) await toggleHistory(workflow, true);
    versionBusy.value = "";
  }
}

async function createCandidate(workflow, version, rowVersion) {
  if (draftBusy.value || versionBusy.value) return;
  if (!rowVersion) {
    notify("工作流版本锁缺失，请刷新后重试。", "error");
    return;
  }
  versionBusy.value = `${workflow.workflow_key}:candidate`;
  const stillCurrent = interaction.capture();
  try {
    await api.workflowReleaseCandidate(workflow.workflow_key, {
      workflow_version: version,
      expected_workflow_row_version: rowVersion,
    });
    if (!stillCurrent()) return;
    notify(`${workflow.workflow_key}@${version} 候选已创建，下一步执行 G1–G4。`, "success");
    emit("changed");
  } catch (error) {
    if (stillCurrent()) notify(error.message, "error");
  } finally {
    if (stillCurrent() && openKey.value === workflow.workflow_key) await toggleHistory(workflow, true);
    versionBusy.value = "";
  }
}

defineExpose({ toggleHistory });
</script>

<template>
  <div class="workflows">
    <div class="creative-toolbar"><p class="creative-muted">这里保留既有问答执行图。图片、视频和投放流程可自由编排。</p><AppButton variant="outline" size="sm" @click="openWorkflow()">创作与投放流程编排</AppButton></div>
    <AppEmpty
      v-if="!workflows || !workflows.length"
      icon="agent"
      title="暂无已登记工作流"
      description="检查工作流定义后刷新。"
    />

    <section v-for="[domain, items] in grouped" :key="domain" class="domain">
      <header class="domain__head">
        <AppTag tone="slate">{{ domainLabel(domain) }}</AppTag>
        <span class="helper-text">域内工作流 {{ items.length }} 条</span>
      </header>

      <article v-for="workflow in items" :key="workflow.workflow_key" class="workflow">
        <header class="workflow__head">
          <div>
            <h3>
              {{ workflow.display_name }}
              <span class="workflow__key">{{ workflow.workflow_key }}@{{ workflow.version }}</span>
            </h3>
            <p class="helper-text">{{ workflow.description }}</p>
          </div>
          <div class="workflow__tags">
            <AppTag :tone="workflow.state === 'registered' ? 'olive' : 'amber'">
              {{ studioStateLabel(workflow.state) }}
            </AppTag>
            <AppTag tone="outline">{{ workflow.execution_mode }}</AppTag>
          </div>
        </header>

        <WorkflowGraph :steps="workflow.steps" />

        <div class="workflow__route">
          <span class="helper-text">触发意图</span>
          <div class="workflow__route-intents">
            <AppTag v-for="intent in workflow.route_intents" :key="intent" tone="outline" mono>{{ intent }}</AppTag>
          </div>
        </div>

        <div class="workflow__actions">
          <AppButton variant="outline" size="sm" @click="toggleHistory(workflow)">
            {{ openKey === workflow.workflow_key ? "收起版本与差异" : "版本与差异" }}
          </AppButton>
          <AppButton
            v-if="workflow.row_version"
            variant="ghost"
            size="sm"
            @click="draftOpen = draftOpen === workflow.workflow_key ? '' : workflow.workflow_key"
          >
            维护草稿
          </AppButton>
        </div>

        <div v-if="openKey === workflow.workflow_key" class="workflow__history">
          <p v-if="history.loading" class="helper-text">正在读取版本…</p>
          <div v-else-if="history.error" role="alert">
            <p class="helper-text workflow__error">{{ history.error }}</p>
            <AppButton variant="outline" size="sm" @click="toggleHistory(workflow, true)">重试</AppButton>
          </div>
          <template v-else>
            <p class="helper-text">
              已登记版本设为基线，草稿创建候选后进入发布页。
            </p>
            <ol class="versions">
              <li v-for="(item, index) in history.items" :key="item.version" class="version">
                <div class="version__main">
                  <strong>{{ item.version }}</strong>
                  <AppTag :tone="item.state === 'registered' ? 'olive' : 'amber'">
                    {{ studioStateLabel(item.state) }}
                  </AppTag>
                  <span v-if="index === 0" class="helper-text">最新版本</span>
                  <span v-else-if="history.diffs[item.version]" class="helper-text">{{ history.diffs[item.version] }}</span>
                  <AppButton v-if="index > 0" variant="ghost" size="sm" :busy="history.diffPending[item.version]" @click="loadDiff(workflow, item.version)">查看差异</AppButton>
                </div>
                <div class="version__actions">
                  <AppButton
                    v-if="item.state === 'registered'"
                    variant="outline"
                    size="sm"
                    :disabled="Boolean(draftBusy || versionBusy)"
                    @click="registerBaseline(workflow, item.version, item.row_version)"
                  >
                    登记稳定基线
                  </AppButton>
                  <AppButton
                    v-else-if="item.state === 'draft'"
                    variant="outline"
                    size="sm"
                    :disabled="Boolean(draftBusy || versionBusy)"
                    @click="createCandidate(workflow, item.version, item.row_version)"
                  >
                    创建发布候选
                  </AppButton>
                </div>
              </li>
            </ol>
          </template>
        </div>

        <form
          v-if="draftOpen === workflow.workflow_key && workflow.row_version"
          class="workflow__draft"
          @submit.prevent="createDraft(workflow)"
        >
          <p class="helper-text">
            仅修改名称与说明，执行图与权限继承来源版本。
          </p>
          <div class="workflow__draft-grid">
            <AppField label="来源版本">
              <template #default="{ id }">
                <input :id="id" :value="ensureForm(workflow).source_version" readonly />
              </template>
            </AppField>
            <AppField label="新草稿版本" required hint="例如 v2">
              <template #default="{ id }">
                <input :id="id" v-model="ensureForm(workflow).version" maxlength="16" placeholder="v2" required pattern="v[1-9][0-9]*" :disabled="draftBusy.startsWith(`${workflow.workflow_key}:`)" />
              </template>
            </AppField>
          </div>
          <AppField label="显示名称" required>
            <template #default="{ id }">
              <input :id="id" v-model="ensureForm(workflow).display_name" maxlength="128" required :disabled="draftBusy.startsWith(`${workflow.workflow_key}:`)" />
            </template>
          </AppField>
          <AppField label="说明" required>
            <template #default="{ id }">
              <textarea :id="id" v-model="ensureForm(workflow).description" maxlength="512" rows="3" required :disabled="draftBusy.startsWith(`${workflow.workflow_key}:`)"></textarea>
            </template>
          </AppField>
          <div class="workflow__draft-actions">
            <AppButton
              variant="outline"
              size="sm"
              :disabled="Boolean(draftBusy || versionBusy)"
              :busy="draftBusy === `${workflow.workflow_key}:validate`"
              @click="validateDraft(workflow)"
            >
              校验草稿
            </AppButton>
            <AppButton
              variant="primary"
              size="sm"
              type="submit"
              :disabled="Boolean(draftBusy || versionBusy)"
              :busy="draftBusy === `${workflow.workflow_key}:create`"
            >
              创建草稿
            </AppButton>
            <span
              role="status"
              v-if="draftResult[workflow.workflow_key]?.text"
              class="helper-text"
              :class="{ 'workflow__error': draftResult[workflow.workflow_key].tone === 'error' }"
            >
              {{ draftResult[workflow.workflow_key].text }}
            </span>
          </div>
        </form>
      </article>
    </section>
  </div>
</template>

<style scoped>
.workflows {
  display: grid;
  gap: var(--space-5);
}

.domain {
  display: grid;
  gap: var(--space-3);
}

.domain__head {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding-bottom: var(--space-2);
  border-bottom: 1px solid var(--line-soft);
}

.workflow {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--line-soft);
}

.workflow__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
}

.workflow__head h3 {
  font-size: var(--text-md);
}

.workflow__key {
  color: var(--ink-muted);
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  font-weight: 500;
}

.workflow__tags {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  justify-content: flex-end;
}

.workflow__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.workflow__history {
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
  min-width: 0;
}

.version__main .helper-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 草稿区是工作区，不是主操作或当前项：用纸色与发丝线承载。 */
.workflow__draft {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-warm);
}

.workflow__draft-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: var(--space-3);
}

.workflow__draft-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.workflow__error {
  color: var(--brick);
}
.workflow__head, .version, .version__main { flex-wrap: wrap; }
.workflow__route { display: flex; align-items: flex-start; flex-wrap: wrap; gap: var(--space-2) var(--space-3); }
.workflow__route-intents { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.workflow__head > div { min-width: 0; }
.workflow__key { display: block; margin-top: var(--space-1); overflow-wrap: anywhere; }
</style>
