<!--
  QA Core 模块说明：frontend/src/components/studio/StudioAgents.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 智能体目录：左侧按域选择，右侧查看职责规范、工具权限与版本维护。 */
import { computed, reactive, ref, watch } from "vue";

import { api } from "../../api/client.js";
import { notify } from "../../state/app.js";
import { AGENT_ROLE_LABELS, DOMAIN_ORDER, domainLabel, studioStateLabel, toolLabel } from "../../state/labels.js";
import AppButton from "../ui/AppButton.vue";
import AppEmpty from "../ui/AppEmpty.vue";
import AppField from "../ui/AppField.vue";
import AppSplit from "../ui/AppSplit.vue";
import AppTag from "../ui/AppTag.vue";

const props = defineProps({
  agents: { type: Array, default: null },
  definitionStoreState: { type: String, default: "" },
});

const selectedKey = ref("");
const filter = ref("");
const history = reactive({ items: [], open: false, loading: false, error: "" });
const draftOpen = ref(false);
const draftForm = reactive({ source_version: "", version: "", display_name: "", description: "" });
const draftBusy = ref("");
const draftResult = reactive({ tone: "", text: "" });
const copiedPath = ref("");

const list = computed(() => props.agents || []);
const selected = computed(() => list.value.find((agent) => agent.agent_key === selectedKey.value) || list.value[0] || null);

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

watch(selected, (agent) => {
  history.open = false;
  history.items = [];
  history.error = "";
  draftOpen.value = false;
  draftResult.text = "";
  if (agent) {
    draftForm.source_version = agent.version;
    draftForm.version = "";
    draftForm.display_name = agent.display_name;
    draftForm.description = agent.description;
  }
});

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
      document.execCommand("copy");
      temporary.remove();
    }
    copiedPath.value = path;
    window.setTimeout(() => {
      if (copiedPath.value === path) copiedPath.value = "";
    }, 1400);
  } catch {
    notify("复制失败，请手动选择路径文本。", "error");
  }
}

async function toggleHistory() {
  const agent = selected.value;
  if (!agent) return;
  if (history.open) {
    history.open = false;
    return;
  }
  history.open = true;
  history.loading = true;
  history.error = "";
  try {
    history.items = await api.agentVersions(agent.agent_key);
  } catch (error) {
    history.error = error.message;
    history.items = [];
  } finally {
    history.loading = false;
  }
}

async function validateDraft() {
  const agent = selected.value;
  if (!agent) return;
  draftBusy.value = "validate";
  draftResult.tone = "";
  draftResult.text = "正在校验…";
  try {
    const body = await api.validateAgentDraft(agent.agent_key, { ...draftForm });
    draftResult.tone = "ok";
    draftResult.text = `校验通过：${(body.checks || []).join("、")}`;
  } catch (error) {
    draftResult.tone = "error";
    draftResult.text = error.message;
  } finally {
    draftBusy.value = "";
  }
}

async function createDraft() {
  const agent = selected.value;
  if (!agent) return;
  draftBusy.value = "create";
  draftResult.tone = "";
  draftResult.text = "正在创建草稿…";
  try {
    const body = await api.createAgentDraft(agent.agent_key, { ...draftForm });
    draftResult.tone = "ok";
    draftResult.text = `${body.agent_key}@${body.version} 草稿已创建`;
    notify(`已创建草稿 ${body.agent_key}@${body.version}。`, "success");
    history.open = false;
    await toggleHistory();
  } catch (error) {
    draftResult.tone = "error";
    draftResult.text = error.message;
  } finally {
    draftBusy.value = "";
  }
}

async function registerBaseline(version, rowVersion) {
  const agent = selected.value;
  if (!agent || !rowVersion) {
    notify("Agent 版本锁缺失，请刷新后重试。", "error");
    return;
  }
  try {
    await api.agentReleaseBaseline(agent.agent_key, {
      agent_version: version,
      expected_agent_row_version: rowVersion,
    });
    notify(`${agent.agent_key}@${version} 已登记为稳定回滚基线。`, "success");
    await toggleHistory();
  } catch (error) {
    notify(error.message, "error");
  }
}

async function createCandidate(version, rowVersion) {
  const agent = selected.value;
  if (!agent || !rowVersion) {
    notify("Agent 版本锁缺失，请刷新后重试。", "error");
    return;
  }
  const value = window.prompt("请输入生效时间（本机时区，留空表示 10 分钟后）：", "");
  if (value === null) return;
  let effectiveFrom;
  if (!value.trim()) {
    effectiveFrom = new Date(Date.now() + 10 * 60 * 1000).toISOString();
  } else {
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) {
      notify("生效时间格式无效。", "error");
      return;
    }
    effectiveFrom = parsed.toISOString();
  }
  try {
    await api.agentReleaseCandidate(agent.agent_key, {
      agent_version: version,
      expected_agent_row_version: rowVersion,
      effective_from: effectiveFrom,
    });
    notify(`${agent.agent_key}@${version} 候选已创建，下一步执行 G1–G4。`, "success");
    await toggleHistory();
  } catch (error) {
    notify(error.message, "error");
  }
}
</script>

<template>
  <div class="agents">
    <AppEmpty
      v-if="!list.length"
      icon="agent"
      title="暂无已登记智能体"
      description="控制面为空时不会展示任何角色；请检查定义存储与迁移状态。"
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
            <p class="eyebrow">当前智能体</p>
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

        <section class="agents__block">
          <header class="agents__block-head">
            <h4>工具权限</h4>
            <span class="helper-text">执行前再次校验</span>
          </header>
          <div class="agents__tags">
            <AppTag v-for="name in selected.tool_names || []" :key="name" tone="outline">
              {{ toolLabel(name) }}
            </AppTag>
            <AppTag v-if="!(selected.tool_names || []).length" tone="neutral">未配置业务工具</AppTag>
          </div>
        </section>

        <section class="agents__block">
          <header class="agents__block-head">
            <h4>技能规范</h4>
            <span class="helper-text">{{ (selected.skills || []).length }} 项</span>
          </header>
          <div v-if="(selected.skills || []).length" class="skills">
            <article v-for="skill in selected.skills" :key="skill.name" class="skill">
              <header>
                <strong>{{ skill.title || skill.name }}</strong>
                <AppTag tone="outline" mono>{{ skill.name }}</AppTag>
              </header>
              <p class="helper-text">{{ skill.description || "尚未登记职责摘要。" }}</p>
              <p class="helper-text">内容版本 {{ skill.revision || "未登记" }}</p>
              <div class="skill__source">
                <code>{{ skill.source_path }}</code>
                <AppButton variant="ghost" size="sm" @click="copyPath(skill.source_path)">
                  {{ copiedPath === skill.source_path ? "已复制" : "复制路径" }}
                </AppButton>
              </div>
            </article>
          </div>
          <AppEmpty v-else icon="book" title="尚未绑定技能规范" description="技能规范细化职责与拒答口径，不会放宽执行约束。" />
        </section>

        <div v-if="selected.row_version" class="agents__actions">
          <AppButton variant="outline" size="sm" @click="toggleHistory">
            {{ history.open ? "收起版本与发布" : "版本与发布" }}
          </AppButton>
          <AppButton variant="ghost" size="sm" @click="draftOpen = !draftOpen">
            {{ draftOpen ? "收起草稿维护" : "维护草稿" }}
          </AppButton>
        </div>

        <div v-if="history.open" class="agents__history">
          <p v-if="history.loading" class="helper-text">正在读取版本…</p>
          <p v-else-if="history.error" class="helper-text agents__error">{{ history.error }}</p>
          <template v-else>
            <p class="helper-text">
              共保留 {{ history.items.length }} 个版本。草稿只允许名称与说明变更，Skill 与权限继承；发布需经 G1–G7、人工批准、灰度与自动回滚。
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
                  @click="registerBaseline(item.version, item.row_version)"
                >
                  登记稳定基线
                </AppButton>
                <AppButton
                  v-else-if="item.state === 'draft'"
                  variant="outline"
                  size="sm"
                  @click="createCandidate(item.version, item.row_version)"
                >
                  创建发布候选
                </AppButton>
              </li>
            </ol>
          </template>
        </div>

        <form v-if="draftOpen && selected.row_version" class="agents__draft" @submit.prevent="createDraft">
          <p class="helper-text">
            在线维护只能复制当前版本并调整名称与说明；职责、技能规范、工具权限和只读边界必须继承。
          </p>
          <div class="agents__draft-grid">
            <AppField label="来源版本">
              <template #default="{ id }">
                <input :id="id" :value="draftForm.source_version" readonly />
              </template>
            </AppField>
            <AppField label="新草稿版本" required hint="例如 v2">
              <template #default="{ id }">
                <input :id="id" v-model="draftForm.version" maxlength="16" placeholder="v2" />
              </template>
            </AppField>
          </div>
          <AppField label="显示名称" required>
            <template #default="{ id }">
              <input :id="id" v-model="draftForm.display_name" maxlength="128" />
            </template>
          </AppField>
          <AppField label="说明" required>
            <template #default="{ id }">
              <textarea :id="id" v-model="draftForm.description" maxlength="512" rows="3"></textarea>
            </template>
          </AppField>
          <div class="agents__draft-actions">
            <AppButton variant="outline" size="sm" :busy="draftBusy === 'validate'" @click="validateDraft">
              校验草稿
            </AppButton>
            <AppButton variant="primary" size="sm" type="submit" :busy="draftBusy === 'create'">
              创建草稿
            </AppButton>
            <span
              v-if="draftResult.text"
              class="helper-text"
              :class="{ 'agents__error': draftResult.tone === 'error' }"
            >
              {{ draftResult.text }}
            </span>
          </div>
        </form>

        <p v-else-if="selected.row_version" class="helper-text">
          {{
            definitionStoreState === "postgresql_persisted"
              ? "该智能体支持在线维护草稿与发布治理。"
              : "当前从代码注册表加载，暂不支持在线维护定义。"
          }}
        </p>
      </article>
      </template>
    </AppSplit>
  </div>
</template>

<style scoped>
.agents__directory {
  position: sticky;
  top: calc(var(--topbar-height) + var(--space-5));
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

.agents__item.is-selected {
  border-color: var(--clay-line);
  background: var(--clay-soft);
  color: var(--clay-deep);
}

.agents__detail {
  display: grid;
  gap: var(--space-4);
  padding: var(--space-5) var(--space-6);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--surface);
  box-shadow: var(--shadow-hair);
}

.agents__detail-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
}

.agents__detail-head h3 {
  font-family: var(--font-serif);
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
  display: grid;
  gap: var(--space-3);
}

.agents__block-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--space-3);
}

.agents__block-head h4 {
  font-size: var(--text-base);
  font-weight: 600;
}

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

.agents__draft {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--clay-line);
  border-radius: var(--radius);
  background: var(--clay-soft);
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

</style>
