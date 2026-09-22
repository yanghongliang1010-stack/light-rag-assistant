<!--
  QA Core 模块说明：frontend/src/views/StudioView.vue
  模块职责：承载运营控制台的独立业务页面与用户操作流程。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 智能体中心：平台状态、智能体、工作流、发布治理、运行记录与评测基线。 */
import { computed, onMounted, ref } from "vue";

import { api } from "../api/client.js";
import { notify } from "../state/app.js";
import { domainLabel, studioStateLabel } from "../state/labels.js";
import StudioAgents from "../components/studio/StudioAgents.vue";
import StudioEval from "../components/studio/StudioEval.vue";
import StudioReleases from "../components/studio/StudioReleases.vue";
import StudioRuns from "../components/studio/StudioRuns.vue";
import StudioWorkflows from "../components/studio/StudioWorkflows.vue";
import AppButton from "../components/ui/AppButton.vue";
import AppCard from "../components/ui/AppCard.vue";
import AppMetric from "../components/ui/AppMetric.vue";
import AppSection from "../components/ui/AppSection.vue";
import AppTag from "../components/ui/AppTag.vue";

const loading = ref(false);
const message = ref("");

const platform = ref(null);
const platformError = ref("");
const agents = ref(null);
const agentsError = ref("");
const workflows = ref(null);
const workflowsError = ref("");
const releases = ref(null);
const releasesError = ref("");
const runs = ref(null);
const runsUnavailable = ref(false);
const evalBaseline = ref(null);
const evalError = ref("");
const busyReleaseId = ref("");

const recordingDetail = computed(() => {
  const state = platform.value?.run_recording_state;
  if (state === "mock_ephemeral") return "仅公开合成 Mock；进程重启后清空";
  if (state === "postgresql_persisted") return "白名单元数据持久化，不含问题或答案正文";
  return "尚未启用；请检查记录开关和运行配置";
});

const storeDetail = computed(() =>
  platform.value?.definition_store_state === "postgresql_persisted"
    ? "PostgreSQL 草稿、发布与版本锁"
    : "当前从代码注册表加载；无法在线维护定义",
);

const runsHint = computed(() => {
  const state = platform.value?.run_recording_state;
  if (state === "mock_ephemeral") return "Mock 执行轨迹仅保留在当前进程";
  if (state === "postgresql_persisted") return "只显示白名单元数据与步骤状态";
  return "记录服务未启用";
});

async function load() {
  loading.value = true;
  message.value = "正在刷新智能体中心…";
  const [platformResult, agentsResult, workflowsResult, runsResult, releasesResult, evalResult] =
    await Promise.allSettled([
      api.platform(),
      api.agents(),
      api.workflows(),
      api.agentRuns(),
      api.releases(),
      api.evalBaseline(),
    ]);

  if (platformResult.status === "fulfilled") {
    platform.value = platformResult.value;
    platformError.value = "";
  } else {
    platform.value = null;
    platformError.value = platformResult.reason.message;
  }

  agents.value = agentsResult.status === "fulfilled" ? agentsResult.value : null;
  agentsError.value = agentsResult.status === "fulfilled" ? "" : agentsResult.reason.message;

  workflows.value = workflowsResult.status === "fulfilled" ? workflowsResult.value : null;
  workflowsError.value = workflowsResult.status === "fulfilled" ? "" : workflowsResult.reason.message;

  runs.value = runsResult.status === "fulfilled" ? runsResult.value : null;
  runsUnavailable.value = runsResult.status !== "fulfilled";

  releases.value = releasesResult.status === "fulfilled" ? releasesResult.value : null;
  releasesError.value = releasesResult.status === "fulfilled" ? "" : releasesResult.reason.message;

  evalBaseline.value = evalResult.status === "fulfilled" ? evalResult.value : null;
  evalError.value = evalResult.status === "fulfilled" ? "" : evalResult.reason.message;

  const failed = [
    platformError.value && "平台状态",
    agentsError.value && "智能体目录",
    workflowsError.value && "工作流",
  ].filter(Boolean);
  message.value = failed.length ? `${failed.join("、")}暂时不可用，其余面板已刷新。` : "智能体中心已刷新。";
  loading.value = false;
}

async function runReleaseAction({ releaseId, action, rowVersion, percent }) {
  if (!releaseId || !rowVersion) {
    notify("候选版本锁缺失，请刷新后重试。", "error");
    return;
  }
  busyReleaseId.value = releaseId;
  try {
    const body =
      action === "rollout"
        ? { expected_row_version: rowVersion, percent }
        : { expected_row_version: rowVersion };
    const result = await api.releaseAction(releaseId, action, body);
    notify(`候选已更新：${studioStateLabel(result.state)}`, "success");
    await load();
  } catch (error) {
    notify(error.message, "error");
  } finally {
    busyReleaseId.value = "";
  }
}

onMounted(load);

defineExpose({ load });
</script>

<template>
  <div class="view-root">
    <div class="studio__head">
      <p class="helper-text" role="status">{{ message || "尚未刷新。" }}</p>
      <AppButton variant="outline" size="sm" :busy="loading" @click="load">刷新智能体中心</AppButton>
    </div>

    <AppCard tone="plain" padding="sm">
      <AppSection
        eyebrow="平台状态"
        title="运行模式与治理范围"
        :status="platformError ? '暂时不可用' : '已读取'"
        :status-tone="platformError ? 'brick' : 'olive'"
      >
        <div class="studio__metrics">
          <AppMetric
            label="平台状态"
            :value="platformError ? '暂时不可用' : studioStateLabel(platform?.control_plane_state)"
            detail="控制面是否可读取"
          />
          <AppMetric
            label="执行引擎"
            :value="platformError ? '暂时不可用' : studioStateLabel(platform?.workflow_execution_state)"
            detail="固定图是否可构建"
          />
          <AppMetric
            label="问答引擎"
            :value="platformError ? '暂时不可用' : studioStateLabel(platform?.active_runtime)"
            :detail="platform?.active_runtime_ref || '未提供运行时引用'"
          />
          <AppMetric
            label="执行轨迹"
            :value="platformError ? '暂时不可用' : studioStateLabel(platform?.run_recording_state)"
            :detail="platformError ? '平台状态不可用' : recordingDetail"
          />
          <AppMetric
            label="已登记智能体"
            :value="platform?.registered_agent_count ?? '—'"
            detail="受版本控制的最小权限角色"
          />
          <AppMetric
            label="已登记工作流"
            :value="platform?.registered_workflow_count ?? '—'"
            :detail="platformError ? '平台状态不可用' : storeDetail"
          />
          <AppMetric
            label="已编译技能规范"
            :value="platform?.registered_skill_count ?? '—'"
            detail="实际运行的职责规则"
          />
          <AppMetric
            label="只读业务工具"
            :value="platform?.registered_tool_count ?? '—'"
            detail="执行前按策略白名单校验"
          />
        </div>

        <div v-if="platform?.domains?.length" class="studio__domains">
          <span class="helper-text">业务域</span>
          <div class="studio__domain-tags">
            <AppTag v-for="domain in platform.domains" :key="domain.domain" tone="outline">
              {{ domainLabel(domain.domain) }} {{ domain.registered_agent_count }}/{{
                domain.workflow_count
              }}
            </AppTag>
          </div>
        </div>
      </AppSection>
    </AppCard>

    <AppCard tone="plain" padding="sm">
      <AppSection eyebrow="智能体目录" title="职责规范与工具权限">
        <StudioAgents
          v-if="agents"
          :agents="agents"
          :definition-store-state="platform?.definition_store_state || ''"
        />
        <p v-else class="helper-text">{{ agentsError || "智能体目录暂时不可用。" }}</p>
      </AppSection>
    </AppCard>

    <AppCard tone="plain" padding="sm">
      <AppSection eyebrow="固定工作流" title="执行图与版本维护">
        <StudioWorkflows v-if="workflows" :workflows="workflows" />
        <p v-else class="helper-text">{{ workflowsError || "工作流定义暂时不可用。" }}</p>
      </AppSection>
    </AppCard>

    <AppCard tone="plain" padding="sm">
      <AppSection
        eyebrow="发布治理"
        title="门禁、批准、灰度与回滚"
        hint="发布必须依次通过：静态检查、能力评测、权限检查、安全测试、回归比较、人工批准、灰度运行和自动回滚。"
      >
        <StudioReleases
          :candidates="releases"
          :busy-release-id="busyReleaseId"
          :unavailable="Boolean(releasesError)"
          @action="runReleaseAction"
        />
      </AppSection>
    </AppCard>

    <AppCard tone="plain" padding="sm">
      <AppSection eyebrow="运行记录" title="执行轨迹" :hint="runsHint">
        <StudioRuns :runs="runs" :unavailable="runsUnavailable" :hint="''" />
      </AppSection>
    </AppCard>

    <AppCard tone="plain" padding="sm">
      <AppSection eyebrow="评测基线" title="合成评测与质量基线">
        <StudioEval :baseline="evalBaseline" :error="evalError" />
      </AppSection>
    </AppCard>
  </div>
</template>

<style scoped>
.studio__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4);
}

.studio__metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: var(--space-4);
}

.studio__domains {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex-wrap: wrap;
  margin-top: var(--space-4);
  padding-top: var(--space-4);
  border-top: 1px solid var(--line-soft);
}

.studio__domain-tags {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}
</style>
