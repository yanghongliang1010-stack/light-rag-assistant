<!--
  QA Core 模块说明：frontend/src/components/studio/StudioRuns.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 运行记录：只展示白名单轨迹元数据与步骤状态，可按需展开步骤详情。 */
import { ref } from "vue";

import { api } from "../../api/client.js";
import { studioStateLabel } from "../../state/labels.js";
import AppButton from "../ui/AppButton.vue";
import AppEmpty from "../ui/AppEmpty.vue";
import AppSteps from "../ui/AppSteps.vue";
import AppTag from "../ui/AppTag.vue";

const props = defineProps({
  runs: { type: Array, default: null },
  hint: { type: String, default: "" },
  unavailable: { type: Boolean, default: false },
});

const openRunId = ref("");
const detail = ref(null);
const detailError = ref("");

async function toggle(run) {
  if (openRunId.value === run.run_id) {
    openRunId.value = "";
    detail.value = null;
    return;
  }
  openRunId.value = run.run_id;
  detail.value = null;
  detailError.value = "";
  try {
    detail.value = await api.agentRun(run.run_id);
  } catch (error) {
    detailError.value = error.message;
  }
}

function runTags(run) {
  return [
    run.release_ref ? `发布 ${run.release_ref}` : "",
    run.execution_agent_key ? "已调用受控智能体" : "",
    run.policy_ref ? `策略 ${run.policy_ref}` : "",
    run.skill_revisions?.length ? `规范 ${run.skill_revisions.length} 项` : "",
    `工具 ${run.tool_elapsed_ms || 0}ms`,
    run.retry_count ? `重试 ${run.retry_count}` : "",
    run.model_latency_ms != null ? `模型 ${run.model_latency_ms}ms` : "",
    `用量 ${run.token_status || "未知"}`,
    `成本 ${run.cost_status || "unknown"}`,
    run.degraded_path ? `降级 ${run.degraded_path}` : "",
  ].filter(Boolean);
}

function stepItems(runDetail) {
  return (runDetail?.steps || []).map((step) => ({
    key: `${step.step_key}-${step.elapsed_ms}`,
    label: step.step_key,
    detail: step.agent_key,
    state: step.step_state === "failed" ? "failed" : step.step_state === "ok" ? "done" : "idle",
    tags: [
      `${step.elapsed_ms}ms`,
      step.tool_name || "",
      step.retry_count ? `重试 ${step.retry_count}` : "",
      step.reason_code || "",
    ].filter(Boolean),
  }));
}
</script>

<template>
  <div class="runs">
    <p v-if="hint" class="helper-text">{{ hint }}</p>

    <AppEmpty
      v-if="unavailable"
      icon="alert"
      tone="error"
      title="运行记录当前不可用"
      description="Mock 模式仅保存在当前进程；Pilot 需要记录开关与 PostgreSQL。"
    />
    <AppEmpty
      v-else-if="!props.runs || !props.runs.length"
      icon="tasks"
      title="暂无运行记录"
      description="发布工作流并启用多 Agent 运行时后产生；记录只含白名单元数据。"
    />

    <div v-else class="runs__list">
      <article v-for="run in props.runs" :key="run.run_id" class="run">
        <header class="run__head">
          <div>
            <h3>
              {{ run.workflow_key }}<span class="run__version">@{{ run.workflow_version }}</span>
            </h3>
            <p class="helper-text">
              {{ run.answer_mode }} · 耗时 {{ run.total_elapsed_ms }} ms ·
              {{ run.created_at || "" }}
            </p>
          </div>
          <div class="run__tags">
            <AppTag :tone="run.run_state === 'completed' ? 'olive' : 'amber'">
              {{ studioStateLabel(run.run_state) }}
            </AppTag>
            <AppTag v-if="run.reason_code" tone="outline" mono>{{ run.reason_code }}</AppTag>
            <AppTag :tone="run.model_called ? 'clay' : 'neutral'">
              {{ run.model_called ? "调用模型" : "无模型" }}
            </AppTag>
          </div>
        </header>

        <div class="run__trace">
          <AppTag v-for="tag in runTags(run)" :key="tag" tone="outline">{{ tag }}</AppTag>
        </div>

        <p v-if="run.parent_run_id" class="helper-text">父运行：{{ run.parent_run_id }}</p>
        <p v-if="run.idempotency_ref" class="helper-text">幂等引用：{{ run.idempotency_ref }}</p>

        <AppButton variant="outline" size="sm" @click="toggle(run)">
          {{ openRunId === run.run_id ? "收起步骤详情" : "查看安全步骤详情" }}
        </AppButton>

        <div v-if="openRunId === run.run_id" class="run__detail">
          <p v-if="detailError" class="helper-text run__error">{{ detailError }}</p>
          <AppSteps v-else-if="detail" :steps="stepItems(detail)" dense />
          <p v-else class="helper-text">正在读取安全步骤元数据…</p>
        </div>
      </article>
    </div>
  </div>
</template>

<style scoped>
.runs {
  display: grid;
  gap: var(--space-4);
}

.runs__list {
  display: grid;
  gap: var(--space-3);
}

.run {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
}

.run__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
}

.run__head h3 {
  font-family: var(--font-mono);
  font-size: var(--text-base);
  font-weight: 600;
  overflow-wrap: anywhere;
}

.run__version {
  color: var(--ink-muted);
  font-weight: 500;
}

.run__tags {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  justify-content: flex-end;
}

.run__trace {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}

.run__detail {
  padding-top: var(--space-3);
  border-top: 1px solid var(--line-soft);
}

.run__error {
  color: var(--brick);
}
</style>
