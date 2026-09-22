<!--
  QA Core 模块说明：frontend/src/components/studio/StudioWorkflows.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 工作流目录：按域分组、查看版本差异、维护草稿并登记发布候选。 */
import { computed, reactive, ref } from "vue";

import { api } from "../../api/client.js";
import { notify } from "../../state/app.js";
import { DOMAIN_ORDER, domainLabel, studioStateLabel } from "../../state/labels.js";
import AppButton from "../ui/AppButton.vue";
import AppEmpty from "../ui/AppEmpty.vue";
import AppField from "../ui/AppField.vue";
import AppSteps from "../ui/AppSteps.vue";
import AppTag from "../ui/AppTag.vue";

const props = defineProps({
  workflows: { type: Array, default: null },
});

const openKey = ref("");
const history = reactive({ items: [], loading: false, error: "", diffs: {} });
const draftOpen = ref("");
const draftForms = reactive({});
const draftBusy = ref("");
const draftResult = reactive({});

const grouped = computed(() => {
  const map = new Map();
  for (const workflow of props.workflows || []) {
    const key = DOMAIN_ORDER.includes(workflow.domain) ? workflow.domain : "未归类";
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(workflow);
  }
  return [...map.entries()];
});

function stepsOf(workflow) {
  return (workflow.steps || []).map((step) => ({
    key: step.step_key,
    label: `${step.step_key} → ${step.agent_key}`,
    detail: `超时 ${step.timeout_ms}ms · 最多 ${step.max_attempts ?? 1} 次尝试`,
    state: "idle",
  }));
}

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

async function toggleHistory(workflow) {
  const key = workflow.workflow_key;
  if (openKey.value === key) {
    openKey.value = "";
    return;
  }
  openKey.value = key;
  history.loading = true;
  history.error = "";
  history.items = [];
  history.diffs = {};
  try {
    const versions = await api.workflowVersions(key);
    history.items = versions;
    if (versions.length > 1) {
      const newest = versions[0];
      const pairs = await Promise.allSettled(
        versions.slice(1).map((item) => api.workflowDiff(key, item.version, newest.version)),
      );
      versions.slice(1).forEach((item, index) => {
        const result = pairs[index];
        history.diffs[item.version] =
          result.status === "fulfilled"
            ? result.value.changed_fields?.length
              ? result.value.changed_fields.join("、")
              : "无定义字段差异"
            : "差异暂时不可用";
      });
    }
  } catch (error) {
    history.error = error.message;
  } finally {
    history.loading = false;
  }
}

async function validateDraft(workflow) {
  draftBusy.value = `${workflow.workflow_key}:validate`;
  draftResult[workflow.workflow_key] = { tone: "", text: "正在校验…" };
  try {
    const body = await api.validateWorkflowDraft(workflow.workflow_key, ensureForm(workflow));
    draftResult[workflow.workflow_key] = {
      tone: "ok",
      text: `校验通过：${(body.checks || []).join("、")}`,
    };
  } catch (error) {
    draftResult[workflow.workflow_key] = { tone: "error", text: error.message };
  } finally {
    draftBusy.value = "";
  }
}

async function createDraft(workflow) {
  draftBusy.value = `${workflow.workflow_key}:create`;
  draftResult[workflow.workflow_key] = { tone: "", text: "正在创建草稿…" };
  try {
    const body = await api.createWorkflowDraft(workflow.workflow_key, ensureForm(workflow));
    draftResult[workflow.workflow_key] = {
      tone: "ok",
      text: `${body.workflow_key}@${body.version} 草稿已创建`,
    };
    notify(`已创建草稿 ${body.workflow_key}@${body.version}。`, "success");
    await toggleHistory(workflow);
  } catch (error) {
    draftResult[workflow.workflow_key] = { tone: "error", text: error.message };
  } finally {
    draftBusy.value = "";
  }
}

async function registerBaseline(workflow, version, rowVersion) {
  if (!rowVersion) {
    notify("工作流版本锁缺失，请刷新后重试。", "error");
    return;
  }
  try {
    await api.workflowReleaseBaseline(workflow.workflow_key, {
      workflow_version: version,
      expected_workflow_row_version: rowVersion,
    });
    notify(`${workflow.workflow_key}@${version} 已登记为稳定回滚基线。`, "success");
    await toggleHistory(workflow);
  } catch (error) {
    notify(error.message, "error");
  }
}

async function createCandidate(workflow, version, rowVersion) {
  if (!rowVersion) {
    notify("工作流版本锁缺失，请刷新后重试。", "error");
    return;
  }
  try {
    await api.workflowReleaseCandidate(workflow.workflow_key, {
      workflow_version: version,
      expected_workflow_row_version: rowVersion,
    });
    notify(`${workflow.workflow_key}@${version} 候选已创建，下一步执行 G1–G4。`, "success");
    await toggleHistory(workflow);
  } catch (error) {
    notify(error.message, "error");
  }
}

defineExpose({ toggleHistory });
</script>

<template>
  <div class="workflows">
    <AppEmpty
      v-if="!workflows || !workflows.length"
      icon="agent"
      title="暂无已登记工作流"
      description="控制面为空时不会展示任何执行图；请检查定义存储与迁移状态。"
    />

    <section v-for="[domain, items] in grouped" :key="domain" class="domain">
      <header class="domain__head">
        <AppTag tone="clay">{{ domainLabel(domain) }}</AppTag>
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
            <AppTag v-if="workflow.row_version" tone="outline" mono>锁 {{ workflow.row_version }}</AppTag>
          </div>
        </header>

        <div class="workflow__intents">
          <AppTag v-for="intent in workflow.route_intents" :key="intent" tone="outline" mono>
            {{ intent }}
          </AppTag>
        </div>

        <details class="workflow__steps">
          <summary>执行图（{{ workflow.steps.length }} 步）</summary>
          <AppSteps :steps="stepsOf(workflow)" dense />
        </details>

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
          <p v-else-if="history.error" class="helper-text workflow__error">{{ history.error }}</p>
          <template v-else>
            <p class="helper-text">
              共保留 {{ history.items.length }} 个版本。已发布版本先登记稳定基线；草稿版本创建候选后才能进入评测与发布。
            </p>
            <ol class="versions">
              <li v-for="item in history.items" :key="item.version" class="version">
                <div class="version__main">
                  <strong>{{ item.version }}</strong>
                  <AppTag :tone="item.state === 'registered' ? 'olive' : 'amber'">
                    {{ studioStateLabel(item.state) }}
                  </AppTag>
                  <span class="helper-text">{{
                    history.diffs[item.version] || "当前最新版本"
                  }}</span>
                </div>
                <div class="version__actions">
                  <AppButton
                    v-if="item.state === 'registered'"
                    variant="outline"
                    size="sm"
                    @click="registerBaseline(workflow, item.version, item.row_version)"
                  >
                    登记稳定基线
                  </AppButton>
                  <AppButton
                    v-else-if="item.state === 'draft'"
                    variant="outline"
                    size="sm"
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
            在线维护仅可复制现有版本并修改名称与说明；执行图、Agent 权限、工具与超时保持继承，创建后需在版本历史中登记候选并完成 G1–G7。
          </p>
          <div class="workflow__draft-grid">
            <AppField label="来源版本">
              <template #default="{ id }">
                <input :id="id" :value="workflow.version" readonly />
              </template>
            </AppField>
            <AppField label="新草稿版本" required hint="例如 v2">
              <template #default="{ id }">
                <input :id="id" v-model="ensureForm(workflow).version" maxlength="16" placeholder="v2" />
              </template>
            </AppField>
          </div>
          <AppField label="显示名称" required>
            <template #default="{ id }">
              <input :id="id" v-model="ensureForm(workflow).display_name" maxlength="128" />
            </template>
          </AppField>
          <AppField label="说明" required>
            <template #default="{ id }">
              <textarea :id="id" v-model="ensureForm(workflow).description" maxlength="512" rows="3"></textarea>
            </template>
          </AppField>
          <div class="workflow__draft-actions">
            <AppButton
              variant="outline"
              size="sm"
              :busy="draftBusy === `${workflow.workflow_key}:validate`"
              @click="validateDraft(workflow)"
            >
              校验草稿
            </AppButton>
            <AppButton
              variant="primary"
              size="sm"
              type="submit"
              :busy="draftBusy === `${workflow.workflow_key}:create`"
            >
              创建草稿
            </AppButton>
            <span
              v-if="draftResult[workflow.workflow_key]"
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
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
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

.workflow__intents {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}

.workflow__steps summary {
  color: var(--clay-deep);
  font-size: var(--text-sm);
  font-weight: 600;
  cursor: pointer;
  margin-bottom: var(--space-3);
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

.workflow__draft {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--clay-line);
  border-radius: var(--radius);
  background: var(--clay-soft);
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
</style>
