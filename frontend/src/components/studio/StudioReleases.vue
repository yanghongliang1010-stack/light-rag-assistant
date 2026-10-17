<!--
  QA Core 模块说明：frontend/src/components/studio/StudioReleases.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 发布治理：候选的门禁、批准、灰度与回滚；每一步都要求版本锁。 */
import { studioStateLabel } from "../../state/labels.js";
import AppButton from "../ui/AppButton.vue";
import AppEmpty from "../ui/AppEmpty.vue";
import AppTag from "../ui/AppTag.vue";

const props = defineProps({
  candidates: { type: Array, default: null },
  busyReleaseId: { type: String, default: "" },
  busyAction: { type: String, default: "" },
  actionsDisabled: { type: Boolean, default: false },
  unavailable: { type: Boolean, default: false },
});
const emit = defineEmits(["action"]);

function nextRolloutPercent(candidate) {
  if (candidate.state === "approved") return 10;
  return { 10: 25, 25: 50, 50: 100 }[candidate.rollout_percent] || null;
}

function actionFor(candidate) {
  if (candidate.state === "draft") return { action: "evaluate", label: "执行 G1–G4", variant: "outline" };
  if (candidate.state === "regression_checked") {
    return { action: "approval-request", label: "提交人工批准", variant: "outline" };
  }
  if (candidate.state === "awaiting_approval") {
    return { action: "approve", label: "管理员批准", variant: "primary" };
  }
  if (candidate.state === "approved" || candidate.state === "canary") {
    const percent = nextRolloutPercent(candidate);
    if (percent) {
      return { action: "rollout", label: `推进至 ${percent}% 灰度`, variant: "outline", percent };
    }
    if (candidate.rollout_percent === 100) {
      return { action: "promote", label: "推广为稳定版本", variant: "primary" };
    }
  }
  return null;
}

function gateTags(candidate) {
  const gates = candidate.gate_summary || {};
  const labels = { route_accuracy: "路由准确率", tool_success_rate: "工具成功率", evidence_completeness: "证据完整率" };
  return ["route_accuracy", "tool_success_rate", "evidence_completeness"]
    .filter((name) => typeof gates[name] === "number")
    .map((name) => `${labels[name]} ${Math.round(gates[name] * 100)}%`);
}

function subject(candidate) {
  const isAgent = candidate.workflow_key?.startsWith("agent:");
  return {
    label: isAgent ? "智能体" : "工作流",
    key: isAgent ? candidate.workflow_key.slice("agent:".length) : candidate.workflow_key,
  };
}

function run(candidate, action, percent = null) {
  if (props.busyReleaseId || props.actionsDisabled || !candidate.row_version) return;
  emit("action", {
    releaseId: candidate.release_id,
    action,
    rowVersion: candidate.row_version,
    percent,
  });
}
</script>

<template>
  <div class="releases">
    <AppEmpty
      v-if="unavailable"
      icon="alert"
      tone="error"
      title="无法读取发布记录"
      description="点击页面刷新重试。"
    />
    <AppEmpty
      v-else-if="!candidates || !candidates.length"
      icon="shield"
      title="暂无发布候选"
      description="在智能体或工作流的版本记录中登记基线，再为草稿创建候选。"
    />

    <div v-else class="releases__list">
      <article v-for="candidate in candidates" :key="candidate.release_id" class="candidate">
        <header class="candidate__head">
          <div>
            <h3>
              {{ subject(candidate).label }} · {{ subject(candidate).key }}@{{
                candidate.workflow_version
              }}
            </h3>
            <p class="helper-text">
              灰度 {{ candidate.rollout_percent }}% ·
              健康失败 {{ candidate.health_failure_count }}
            </p>
          </div>
          <AppTag :tone="candidate.state === 'rejected' || candidate.state === 'rolled_back' ? 'brick' : candidate.state === 'active' ? 'olive' : 'amber'">
            {{ studioStateLabel(candidate.state) }}
          </AppTag>
        </header>

        <div class="candidate__gates">
          <AppTag v-for="tag in gateTags(candidate)" :key="tag" tone="outline">{{ tag }}</AppTag>
        </div>

        <p v-if="candidate.effective_from" class="helper-text">
          计划生效：{{ new Date(candidate.effective_from).toLocaleString() }}
        </p>
        <p v-if="candidate.rollback_reason" class="candidate__reason">
          回滚/拒绝原因：{{ candidate.rollback_reason }}
        </p>

        <div class="candidate__actions">
          <AppButton
            v-if="actionFor(candidate)"
            :variant="actionFor(candidate).variant"
            size="sm"
            :disabled="Boolean(busyReleaseId) || actionsDisabled || !candidate.row_version"
            :busy="busyReleaseId === candidate.release_id && busyAction === actionFor(candidate).action"
            @click="run(candidate, actionFor(candidate).action, actionFor(candidate).percent)"
          >
            {{ actionFor(candidate).label }}
          </AppButton>
          <AppButton
            v-if="['approved', 'canary', 'active'].includes(candidate.state)"
            variant="danger"
            size="sm"
            :disabled="Boolean(busyReleaseId) || actionsDisabled || !candidate.row_version"
            :busy="busyReleaseId === candidate.release_id && busyAction === 'rollback'"
            @click="run(candidate, 'rollback')"
          >
            回滚到稳定版本
          </AppButton>
        </div>
        <details class="candidate__metadata">
          <summary>版本锁与回滚基线</summary>
          <p class="helper-text">候选锁 {{ candidate.row_version || '未提供' }} · 定义锁 {{ candidate.workflow_row_version }}</p>
          <p class="helper-text">{{ candidate.baseline_ref }}</p>
        </details>
      </article>
    </div>
  </div>
</template>

<style scoped>
.releases {
  display: grid;
  gap: var(--space-4);
}

.releases__list {
  display: grid;
  gap: var(--space-3);
}

.candidate {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
}

.candidate__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
}

.candidate__head h3 {
  font-size: var(--text-md);
  overflow-wrap: anywhere;
}

.candidate__gates {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.candidate__reason {
  margin: 0;
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--brick-line);
  border-radius: var(--radius-sm);
  background: var(--brick-soft);
  color: var(--brick);
  font-size: var(--text-sm);
}

.candidate__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.candidate__head { flex-wrap: wrap; }
.candidate__metadata summary { cursor: pointer; color: var(--ink-soft); font-size: var(--text-sm); }
.candidate__metadata p { margin-top: var(--space-2); overflow-wrap: anywhere; }
</style>
