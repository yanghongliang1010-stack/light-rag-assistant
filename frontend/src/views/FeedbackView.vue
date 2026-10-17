<!--
  QA Core 模块说明：frontend/src/views/FeedbackView.vue
  模块职责：承载运营控制台的独立业务页面与用户操作流程。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
import DemoDataPanel from "../components/ui/DemoDataPanel.vue";
/** 反馈与设置：只提交受控分类与当前会话引用，不保存问题、回答或自由文本。 */
import { onBeforeUnmount, onMounted, ref, watch } from "vue";

import { api } from "../api/client.js";
import { appState, isSignedIn, isAdmin, openLogin } from "../state/app.js";
import { FEEDBACK_CATEGORIES } from "../state/labels.js";
import { formatTime, loadSessionId } from "../state/session.js";
import AppButton from "../components/ui/AppButton.vue";
import AppCard from "../components/ui/AppCard.vue";
import AppField from "../components/ui/AppField.vue";

const category = ref("answer_quality");
const busy = ref(false);
const result = ref("");
const error = ref("");
const queue = ref([]);
const queueFilter = ref("open");
const queueBusy = ref(false);
const queueError = ref("");
const processingId = ref("");
const statusLabels = {open: "待处理", in_review: "处理中", resolved: "已解决", dismissed: "已关闭"};
let queueSequence = 0;
let disposed = false;

async function loadQueue() {
  if (!isAdmin.value) { queue.value = []; return; }
  const sequence = ++queueSequence, epoch = appState.authEpoch;
  queueBusy.value = true; queueError.value = "";
  try {
    const body = await api.feedbackQueue(queueFilter.value);
    if (disposed || epoch !== appState.authEpoch || sequence !== queueSequence) return;
    if (!Array.isArray(body)) throw new Error("反馈队列返回格式错误。");
    queue.value = body;
  } catch (failure) {
    if (!disposed && epoch === appState.authEpoch && sequence === queueSequence) queueError.value = failure.message || "反馈队列读取失败。";
  } finally {
    if (!disposed && epoch === appState.authEpoch && sequence === queueSequence) queueBusy.value = false;
  }
}

async function processFeedback(item, status) {
  if (processingId.value) return;
  const epoch = appState.authEpoch;
  processingId.value = item.feedback_id;
  queueError.value = "";
  try {
    await api.updateFeedback(item.feedback_id, {
      status, expected_row_version: item.row_version,
      resolution_code: status === "resolved" ? "verified_fix" : status === "dismissed" ? "not_actionable" : null,
    });
    if (disposed || epoch !== appState.authEpoch) return;
    await loadQueue();
  } catch (failure) {
    if (!disposed && epoch === appState.authEpoch) queueError.value = failure.message || "反馈状态更新失败，请刷新队列。";
  } finally {
    if (!disposed && epoch === appState.authEpoch) processingId.value = "";
  }
}

async function submit() {
  if (busy.value) return;
  error.value = "";
  result.value = "";
  if (!isSignedIn.value) {
    openLogin("请先登录管理员账号，再提交反馈。");
    return;
  }
  busy.value = true;
  const epoch = appState.authEpoch;
  try {
    const body = await api.feedback({
      session_id: loadSessionId(),
      feedback_kind: "needs_improvement",
      category: category.value,
    });
    if (disposed || epoch !== appState.authEpoch) return;
    result.value =
      body.persistence === "postgresql_persisted"
        ? "反馈已提交。"
        : "反馈已登记，服务重启后清空。";
    await loadQueue();
  } catch (failure) {
    if (!disposed && epoch === appState.authEpoch) error.value = failure.message;
  } finally {
    busy.value = false;
  }
}
watch(category, () => { result.value = ""; error.value = ""; });
watch(queueFilter, loadQueue);
onMounted(loadQueue);
onBeforeUnmount(() => { disposed = true; });
</script>

<template>
  <div class="view-root feedback">
    <AppCard
      title="提交反馈"
      description="只记录反馈分类与会话引用，不保存问答正文。"
    >
      <div class="feedback__form">
        <AppField label="问题分类" required>
          <template #default="{ id }">
            <select :id="id" v-model="category" :disabled="busy">
              <option v-for="item in FEEDBACK_CATEGORIES" :key="item.value" :value="item.value">
                {{ item.label }}
              </option>
            </select>
          </template>
        </AppField>

        <div class="feedback__actions">
          <AppButton variant="primary" :busy="busy" @click="submit">提交反馈</AppButton>
          <span v-if="error" class="feedback__note feedback__note--error" role="alert">{{ error }}</span>
          <span v-else-if="result" class="feedback__note feedback__note--ok" role="status">{{ result }}</span>
        </div>
      </div>

    </AppCard>
    <!-- 原反馈处理对全部账号显示。 -->
    <AppCard v-if="isAdmin" title="反馈处理">
      <div class="feedback__queue-toolbar">
        <label for="feedback-status">处理状态</label>
        <select id="feedback-status" v-model="queueFilter"><option value="">全部</option><option v-for="(label, value) in statusLabels" :key="value" :value="value">{{ label }}</option></select>
        <AppButton variant="outline" size="sm" :busy="queueBusy" @click="loadQueue">刷新队列</AppButton>
      </div>
      <p v-if="queueError" role="alert">{{ queueError }}</p>
      <p v-else-if="queueBusy && !queue.length" role="status">正在读取反馈…</p>
      <p v-else-if="!queue.length">该状态下暂无反馈。</p>
      <DemoDataPanel v-if="!queueBusy && !queueError && !queue.length" scope="feedback" />
      <article v-for="item in queue" :key="item.feedback_id" class="feedback__queue-item">
        <div><strong>{{ FEEDBACK_CATEGORIES.find(category => category.value === item.category)?.label || '其他' }}</strong><span>{{ statusLabels[item.status] }} · {{ formatTime(item.created_at) }}</span></div>
        <div class="feedback__queue-actions">
          <AppButton v-if="item.status === 'open'" variant="outline" size="sm" :disabled="Boolean(processingId)" @click="processFeedback(item, 'in_review')">开始处理</AppButton>
          <AppButton v-if="item.status === 'in_review'" variant="outline" size="sm" :disabled="Boolean(processingId)" @click="processFeedback(item, 'resolved')">标记已解决</AppButton>
          <AppButton v-if="['open','in_review'].includes(item.status)" variant="quiet" size="sm" :disabled="Boolean(processingId)" @click="processFeedback(item, 'dismissed')">关闭反馈</AppButton>
        </div>
      </article>
    </AppCard>
  </div>
</template>

<style scoped>
.feedback__queue-toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; margin-bottom: 16px; }
.feedback__queue-item { display: flex; gap: 12px; justify-content: space-between; align-items: center; padding: 14px 0; border-bottom: 1px solid var(--line-soft); }
.feedback__queue-item span { display: block; font-size: var(--text-sm); color: var(--ink-muted); margin-top: 4px; }
.feedback__queue-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.feedback {
  max-width: 760px;
}

.feedback__form {
  display: grid;
  gap: var(--space-4);
}

.feedback__actions {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex-wrap: wrap;
  padding-top: var(--space-3);
  border-top: 1px solid var(--line-soft);
}

.feedback__note {
  flex: 1 1 220px;
  color: var(--ink-muted);
  font-size: var(--text-sm);
}

.feedback__note--ok {
  color: var(--olive);
}

.feedback__note--error {
  color: var(--brick);
}

</style>
