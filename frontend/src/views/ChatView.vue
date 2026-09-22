<!--
  QA Core 模块说明：frontend/src/views/ChatView.vue
  模块职责：承载运营控制台的独立业务页面与用户操作流程。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/**
 * 智能问答工作台：会话内连续追问、流式受控回答、可溯源依据与逐条反馈。
 *
 * 交互约定（与既有前端保持一致）：
 * - Enter 发送，Shift+Enter 换行，Esc 停止当前轮；
 * - 回答必须展示“本次依据”，包含识别结论、实际调用的工具、检索与缓存状态；
 * - 停止与失败都保留可重试入口，不丢失已输入内容。
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { ApiError, api, streamChat } from "../api/client.js";
import { appState, isSignedIn, notify, openLogin } from "../state/app.js";
import {
  ANSWER_MODE_LABELS,
  CACHE_STATUS_LABELS,
  DEGRADATION_LABELS,
  INTENT_LABELS,
  RETRIEVAL_MODE_LABELS,
  intentLabel,
  toolLabel,
} from "../state/labels.js";
import {
  createSessionId,
  formatClock,
  loadSessionId,
  loadTurns,
  persistSessionId,
  persistTurns,
} from "../state/session.js";
import { loadFlag, saveFlag } from "../state/layout.js";
import AppButton from "../components/ui/AppButton.vue";
import AppIcon from "../components/ui/AppIcon.vue";
import AppSplit from "../components/ui/AppSplit.vue";
import AppTag from "../components/ui/AppTag.vue";

const props = defineProps({
  status: { type: Object, default: () => ({ mode: "", date: "", batch: "", degraded: false, reason: "" }) },
});

const SUGGESTIONS = [
  { label: "查询商品价格", question: "P1001 商品多少钱？" },
  { label: "查看库存", question: "今天库存还剩多少？" },
  { label: "运营复盘", question: "直播结束后如何进行运营复盘？" },
  { label: "报销进度", question: "报销单 EXP-10001 的审批进度" },
];

const sessionId = ref(loadSessionId());
const turns = ref(loadTurns());
const draft = ref("");
const streaming = ref(false);
const streamStatus = ref("");
const historyEl = ref(null);
const inputEl = ref(null);

/** 面板折叠状态写入本机偏好：会话列表、数据范围面板各自独立记忆。 */
const sessionsOpen = ref(loadFlag("chat:sessions-open", true));
const contextOpen = ref(loadFlag("chat:scope-open", false));

watch(sessionsOpen, (value) => saveFlag("chat:sessions-open", value));
watch(contextOpen, (value) => saveFlag("chat:scope-open", value));

let activeRequest = null;

const latestContext = computed(() => {
  for (let index = turns.value.length - 1; index >= 0; index -= 1) {
    const turn = turns.value[index];
    if (turn.status === "complete" && turn.sessionContext) return turn.sessionContext;
  }
  return null;
});

const contextSummary = computed(() => {
  const context = latestContext.value;
  if (!context || typeof context !== "object") return "";
  const parts = [];
  if (context.entity_id) parts.push(`当前对象 ${context.entity_id}`);
  if (context.active_intent) parts.push(`当前任务 ${intentLabel(context.active_intent)}`);
  if (Array.isArray(context.tool_names) && context.tool_names.length) {
    parts.push(`最近工具 ${context.tool_names.map((name) => toolLabel(name)).join("、")}`);
  }
  return parts.join(" · ");
});

const recentTurns = computed(() =>
  turns.value
    .filter((turn) => turn.question)
    .slice(-6)
    .reverse(),
);

/** 折叠后仍显示一行摘要，避免面板“消失后找不回来”。 */
const sessionsSummary = computed(() => `${recentTurns.value.length} 条最近提问`);

function persist() {
  persistTurns(turns.value);
}

async function scrollToBottom() {
  await nextTick();
  const element = historyEl.value;
  if (element) element.scrollTop = element.scrollHeight;
}

function scrollToTurn(turnId) {
  const element = historyEl.value?.querySelector(`[data-turn="${turnId}"]`);
  if (element) element.scrollIntoView({ behavior: "smooth", block: "center" });
}

function applyComplete(turn, body, question) {
  Object.assign(turn, {
    status: "complete",
    answer: body.answer,
    answerMode: body.answer_mode,
    sources: body.sources || [],
    toolNames: body.tool_names || (body.tool_name ? [body.tool_name] : []),
    routingReason: body.routing_reason || "",
    retrievalMode: body.retrieval_mode || "",
    cacheStatus: body.cache_status || "bypassed",
    degradedReason: body.degraded_reason || "",
    intent: body.intent || "",
    sessionContext: body.session_context || null,
    executionId: body.execution_id || null,
    agentRunId: body.agent_run_id || null,
    contextMerged: Boolean(body.resolved_question && body.resolved_question !== question),
    streamStatus: "",
  });
}

function markCancelled(turn) {
  Object.assign(turn, {
    status: "cancelled",
    answer: "已停止等待本轮结果；未启动的步骤和后续重试已取消。",
    answerMode: "cancelled",
    sources: [],
    routingReason: "本轮由用户停止；固定图会阻止后续节点和重试。",
    retrievalMode: "not_applicable",
    degradedReason: "",
    streamStatus: "",
  });
}

async function ask({ retryQuestion = "" } = {}) {
  const question = (retryQuestion || draft.value).trim();
  if (!question || streaming.value) {
    if (!question) inputEl.value?.focus();
    return;
  }
  if (!isSignedIn.value) {
    openLogin("请先登录管理员账号，再继续问答。");
    return;
  }

  const turn = {
    id: crypto.randomUUID(),
    question,
    time: formatClock(),
    status: "pending",
    answer: "",
    answerMode: "",
    sources: [],
    toolNames: [],
    routingReason: "",
    retrievalMode: "",
    cacheStatus: "bypassed",
    degradedReason: "",
    intent: "",
    sessionContext: null,
    contextMerged: false,
    executionId: null,
    agentRunId: null,
    feedbackSubmitted: false,
    streamStatus: "正在连接受控问答服务…",
  };
  const controller = new AbortController();
  activeRequest = { turnId: turn.id, controller, cancelled: false };

  turns.value = [...turns.value, turn];
  draft.value = "";
  persist();
  streaming.value = true;
  streamStatus.value = turn.streamStatus;
  await scrollToBottom();

  try {
    const terminal = await streamChat({
      question,
      sessionId: sessionId.value,
      clientTurnId: turn.id,
      signal: controller.signal,
      onEvent: (event, payload) => {
        if (event !== "accepted") return;
        turn.streamStatus = payload.message || "正在识别意图并准备受控工具。";
        streamStatus.value = turn.streamStatus;
      },
    });
    if (terminal.cancelled || activeRequest?.cancelled) markCancelled(turn);
    else applyComplete(turn, terminal.completed, question);
  } catch (error) {
    if (activeRequest?.cancelled || error.name === "AbortError") {
      markCancelled(turn);
    } else {
      Object.assign(turn, {
        status: "error",
        answer: error.message,
        answerMode: "error",
        sources: [],
        routingReason: "服务未能提供受控回答，请联系管理员并附上请求编号。",
        retrievalMode: "not_applicable",
        degradedReason: "",
        streamStatus: "",
      });
    }
  } finally {
    if (activeRequest?.turnId === turn.id) activeRequest = null;
    streaming.value = false;
    streamStatus.value = "";
    turns.value = [...turns.value];
    persist();
    await scrollToBottom();
  }
}

async function stopStream() {
  const active = activeRequest;
  if (!active) return;
  active.cancelled = true;
  active.controller.abort();
  try {
    await api.cancelStream(active.turnId);
  } catch {
    // 停止是幂等的：网络断开时浏览器已停止等待，服务端按自身预算收尾。
  }
}

async function startNewSession() {
  if (streaming.value) return;
  try {
    if (isSignedIn.value) {
      await api.clearMemory(sessionId.value);
    }
  } catch (error) {
    notify(error.message, "error");
  }
  sessionId.value = createSessionId();
  persistSessionId(sessionId.value);
  turns.value = [];
  persist();
  notify("已开始新的会话，短期上下文已清空。", "info");
}

async function submitFeedback(turn, kind) {
  if (!turn) return;
  try {
    await api.feedback({
      session_id: sessionId.value,
      feedback_kind: kind,
      category: "answer_quality",
      agent_run_id: turn.agentRunId || undefined,
      execution_id: turn.executionId || undefined,
    });
    turn.feedbackSubmitted = true;
    turns.value = [...turns.value];
    persist();
    notify("反馈已提交并进入处理队列。", "success");
  } catch (error) {
    notify(error.message, "error");
  }
}

function onComposerKeydown(event) {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    ask();
  }
}

function onGlobalKeydown(event) {
  if (event.key === "Escape" && streaming.value) {
    event.preventDefault();
    stopStream();
  }
}

onMounted(() => {
  window.addEventListener("keydown", onGlobalKeydown);
  refreshSystemStatus();
  scrollToBottom();
});

onBeforeUnmount(() => window.removeEventListener("keydown", onGlobalKeydown));

const systemStatus = ref(props.status);

async function refreshSystemStatus() {
  try {
    systemStatus.value = await api.systemStatus();
  } catch {
    systemStatus.value = { ...props.status, mode: "", date: "", batch: "", reason: "系统状态暂时不可用。" };
  }
}

watch(
  () => props.status,
  (value) => {
    systemStatus.value = { ...systemStatus.value, ...value };
  },
);

defineExpose({ ask, startNewSession, refreshSystemStatus });

const scopeFacts = computed(() => [
  { label: "数据模式", value: systemStatus.value?.data_mode_label || systemStatus.value?.data_mode || "读取中" },
  { label: "数据日期", value: systemStatus.value?.data_date || "暂无可用数据日期" },
  { label: "数据批次", value: systemStatus.value?.data_batch || "尚无导入批次" },
  { label: "系统状态", value: systemStatus.value?.degraded ? "已降级" : "正常" },
]);
</script>

<template>
  <div class="chat">
    <AppSplit
      direction="horizontal"
      storage-key="chat:sessions"
      :initial="236"
      :min="176"
      :max="380"
      :collapsed="!sessionsOpen"
      :stack-below="1080"
    >
      <template #first>
        <aside class="chat__sessions" aria-label="本次会话内容">
          <div class="chat__sessions-head">
            <span>本次会话</span>
            <span class="chat__sessions-actions">
              <button
                class="chat__icon-btn"
                type="button"
                title="清除当前会话的短期上下文并开始新对话"
                aria-label="新建会话"
                :disabled="streaming"
                @click="startNewSession"
              >
                <AppIcon name="plus" :size="15" />
              </button>
              <button
                class="chat__icon-btn"
                type="button"
                title="收起会话列表（可在标题栏重新展开）"
                aria-label="收起会话列表"
                @click="sessionsOpen = false"
              >
                <AppIcon name="chevronLeft" :size="15" />
              </button>
            </span>
          </div>
          <div class="chat__session-list">
            <button
              v-for="(turn, index) in recentTurns"
              :key="turn.id"
              class="chat__session-item"
              :class="{ 'is-current': index === 0 }"
              type="button"
              :title="turn.question"
              @click="scrollToTurn(turn.id)"
            >
              {{ turn.question }}
            </button>
            <p v-if="!recentTurns.length" class="helper-text">在这里开始一段新的运营对话。</p>
          </div>
          <p v-if="contextSummary" class="chat__context-note">会话承接：{{ contextSummary }}</p>
        </aside>
      </template>

      <template #second>
        <section class="chat__main" aria-label="运营问答对话">
          <header class="chat__head">
            <div class="chat__identity">
              <span class="chat__avatar">Q</span>
              <div>
                <h2>QA Core</h2>
                <p><span class="chat__dot"></span>受控运营会话 · 只基于已授权的数据与知识回答</p>
              </div>
            </div>
            <div class="chat__head-actions">
              <button
                v-if="!sessionsOpen"
                class="chat__scope-toggle"
                type="button"
                :aria-expanded="sessionsOpen"
                title="展开会话列表"
                @click="sessionsOpen = true"
              >
                <AppIcon name="chevronRight" :size="15" />
                会话列表
                <span class="chat__toggle-summary">{{ sessionsSummary }}</span>
              </button>
              <button
                class="chat__scope-toggle"
                type="button"
                :aria-expanded="contextOpen"
                title="查看本次会话的数据范围、状态与快捷键"
                @click="contextOpen = !contextOpen"
              >
                <AppIcon :name="contextOpen ? 'chevronUp' : 'info'" :size="15" />
                数据范围与状态
              </button>
            </div>
          </header>

          <aside v-show="contextOpen" class="chat__scope" aria-label="当前会话边界">
            <dl class="chat__scope-grid">
              <div v-for="fact in scopeFacts" :key="fact.label">
                <dt>{{ fact.label }}</dt>
                <dd>{{ fact.value }}</dd>
              </div>
            </dl>
            <p class="helper-text">{{ systemStatus?.degradation_reason || "正在获取当前系统边界。" }}</p>
            <p class="helper-text">Enter 发送 · Shift+Enter 换行 · Esc 停止本轮</p>
          </aside>

          <AppSplit
            class="chat__split"
            direction="vertical"
            storage-key="chat:composer"
            :initial="156"
            :min="104"
            :max="420"
            sized="second"
            :stack-below="0"
          >
            <template #first>
              <div
                ref="historyEl"
                class="chat__history"
                aria-live="polite"
                aria-label="完整会话消息，可上下滚动查看"
                tabindex="0"
              >
        <article class="msg msg--assistant msg--welcome">
          <span class="msg__avatar">Q</span>
          <div class="msg__body">
            <p class="msg__meta"><strong>QA Core</strong><span>运营智能助手</span></p>
            <div class="msg__bubble msg__bubble--plain">
              <p>你好。你可以查询已授权的商品、库存、订单聚合指标，以及已发布的运营规则与 SOP。</p>
              <div class="chat__suggestions">
                <button
                  v-for="suggestion in SUGGESTIONS"
                  :key="suggestion.label"
                  type="button"
                  @click="draft = suggestion.question; inputEl?.focus()"
                >
                  {{ suggestion.label }}
                </button>
              </div>
            </div>
          </div>
        </article>

        <template v-for="turn in turns" :key="turn.id">
          <article class="msg msg--user" :data-turn="turn.id">
            <div class="msg__body">
              <p class="msg__meta"><strong>我</strong><span>{{ turn.time }}</span></p>
              <div class="msg__bubble msg__bubble--user">
                <p>{{ turn.question }}</p>
              </div>
            </div>
            <span class="msg__avatar msg__avatar--user">我</span>
          </article>

          <article class="msg msg--assistant" :data-turn="`${turn.id}-answer`">
            <span class="msg__avatar">Q</span>
            <div class="msg__body">
              <p class="msg__meta">
                <strong>QA Core</strong>
                <span>{{ turn.time }}</span>
                <AppTag
                  :tone="turn.status === 'error' ? 'brick' : turn.status === 'cancelled' ? 'amber' : 'clay'"
                >
                  {{
                    turn.status === "pending"
                      ? "处理中"
                      : turn.status === "cancelled"
                        ? "已停止"
                        : turn.status === "error"
                          ? "需要处理"
                          : ANSWER_MODE_LABELS[turn.answerMode] || "系统处理"
                  }}
                </AppTag>
              </p>

              <div class="msg__bubble" :class="{ 'is-error': turn.status === 'error' }">
                <p v-if="turn.status === 'pending'" class="msg__pending">
                  <span class="typing"><i></i><i></i><i></i></span>
                  <span class="helper-text">{{ turn.streamStatus || "正在等待服务确认…" }}</span>
                </p>
                <p v-else class="msg__answer">{{ turn.answer || "暂时没有返回内容。" }}</p>

                <details v-if="turn.status !== 'pending'" class="msg__evidence" open>
                  <summary>查看本次依据</summary>
                  <div class="evidence">
                    <p v-if="turn.intent" class="evidence__line">
                      系统识别：{{ INTENT_LABELS[turn.intent] || "受控处理" }}
                    </p>

                    <ul v-if="turn.sources && turn.sources.length" class="evidence__sources">
                      <li v-for="(source, index) in turn.sources" :key="index">
                        <strong>{{ source.filename }}</strong>
                        <span>{{ source.text }}</span>
                      </li>
                    </ul>
                    <p v-else class="evidence__line">
                      {{
                        turn.routingReason
                          ? `路由说明：${turn.routingReason}`
                          : "本次没有返回可展示的文档来源。"
                      }}
                    </p>

                    <p v-if="turn.toolNames && turn.toolNames.length" class="evidence__line">
                      本轮实际调用：{{ [...new Set(turn.toolNames)].map(toolLabel).join("、") }}
                    </p>
                    <p v-if="turn.contextMerged" class="evidence__line">
                      本次已结合当前会话的实体与任务状态理解续问。
                    </p>
                    <p v-if="contextSummary && turn.status === 'complete'" class="evidence__line">
                      会话承接：{{ contextSummary }}
                    </p>
                    <p v-if="turn.degradedReason" class="evidence__line evidence__line--warn">
                      {{ DEGRADATION_LABELS[turn.degradedReason] || "当前回答使用了受控降级路径。" }}
                    </p>
                    <p class="evidence__line evidence__line--quiet">
                      缓存状态：{{ CACHE_STATUS_LABELS[turn.cacheStatus] || "本轮未返回缓存状态" }}
                    </p>
                    <p class="evidence__line evidence__line--quiet">
                      检索状态：{{ RETRIEVAL_MODE_LABELS[turn.retrievalMode] || "本轮未返回检索状态" }}
                    </p>
                  </div>
                </details>

                <div v-if="turn.status === 'error' || turn.status === 'cancelled'" class="msg__actions">
                  <span class="helper-text">
                    {{ turn.status === "cancelled" ? "可重新发送本条问题。" : "可以重试本条问题。" }}
                  </span>
                  <AppButton variant="outline" size="sm" @click="ask({ retryQuestion: turn.question })">
                    重试
                  </AppButton>
                </div>

                <div v-else-if="turn.status === 'complete'" class="msg__actions">
                  <template v-if="turn.feedbackSubmitted">
                    <span class="helper-text">反馈已提交并进入处理队列。</span>
                  </template>
                  <template v-else>
                    <span class="helper-text">这条回答是否有帮助？</span>
                    <AppButton variant="outline" size="sm" @click="submitFeedback(turn, 'helpful')">
                      有帮助
                    </AppButton>
                    <AppButton variant="outline" size="sm" @click="submitFeedback(turn, 'needs_improvement')">
                      需改进
                    </AppButton>
                  </template>
                </div>
              </div>
            </div>
          </article>
        </template>
              </div>
            </template>

            <template #second>
              <footer class="chat__composer">
        <label class="sr-only" for="question-input">输入你的问题</label>
        <textarea
          id="question-input"
          ref="inputEl"
          v-model="draft"
          maxlength="1000"
          rows="2"
          placeholder="向 QA Core 提问…（Enter 发送，Shift+Enter 换行）"
          :disabled="streaming"
          @keydown="onComposerKeydown"
        ></textarea>
        <div class="chat__composer-bar">
          <AppButton variant="ghost" size="sm" :disabled="streaming" @click="startNewSession">
            新建会话
          </AppButton>
          <span class="helper-text">
            {{ contextSummary ? `会话承接：${contextSummary}` : "短期上下文：当前会话内生效" }}
          </span>
          <span class="helper-text numeral">{{ draft.length }}/1000</span>
          <AppButton v-if="streaming" variant="danger" size="sm" @click="stopStream">
            <AppIcon name="stop" :size="13" />
            停止
          </AppButton>
          <AppButton v-else variant="primary" size="sm" :disabled="!draft.trim()" @click="ask">
            发送
            <AppIcon name="chevronRight" :size="14" />
          </AppButton>
        </div>
        <p v-if="streaming" class="helper-text chat__stream-status">{{ streamStatus }}</p>
              </footer>
            </template>
          </AppSplit>
        </section>
      </template>
    </AppSplit>
  </div>
</template>

<style scoped>
.chat {
  display: block;
  min-height: 0;
}

.chat__split {
  flex: 1 1 auto;
  min-height: 0;
}

.chat__sessions {
  position: sticky;
  top: calc(var(--topbar-height) + var(--space-5));
  display: grid;
  gap: var(--space-3);
  align-content: start;
  max-height: calc(100vh - var(--topbar-height) - var(--space-8));
  padding: var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--surface-warm);
  overflow: hidden;
}

.chat__sessions-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  color: var(--ink-muted);
  font-size: var(--text-sm);
  font-weight: 600;
}

.chat__icon-btn {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  color: var(--ink-soft);
}

.chat__icon-btn:hover:not(:disabled) {
  border-color: var(--clay-line);
  background: var(--clay-soft);
  color: var(--clay-deep);
}

.chat__session-list {
  display: grid;
  gap: var(--space-1);
  overflow-y: auto;
}

.chat__session-item {
  padding: var(--space-2) var(--space-3);
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  color: var(--ink-soft);
  font-size: var(--text-sm);
  text-align: left;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  transition: background var(--dur) var(--ease), border-color var(--dur) var(--ease);
}

.chat__session-item:hover {
  background: var(--surface-hover);
}

.chat__session-item.is-current {
  border-color: var(--clay-line);
  background: var(--clay-soft);
  color: var(--clay-deep);
  font-weight: 600;
}

.chat__context-note {
  margin: 0;
  padding-top: var(--space-3);
  border-top: 1px solid var(--line);
  color: var(--ink-muted);
  font-size: var(--text-xs);
  line-height: var(--leading-snug);
}

.chat__main {
  display: flex;
  flex-direction: column;
  height: calc(100vh - var(--topbar-height) - var(--space-7));
  min-height: 420px;
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--surface);
  box-shadow: var(--shadow-card);
  overflow: hidden;
}

.chat__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4);
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--line);
}

.chat__identity {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}

.chat__avatar {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: var(--radius-sm);
  background: var(--clay);
  color: var(--ink-inverse);
  font-family: var(--font-serif);
  font-size: 17px;
}

.chat__identity h2 {
  font-size: var(--text-md);
}

.chat__identity p {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
  color: var(--ink-muted);
  font-size: var(--text-sm);
}

.chat__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--olive);
}

.chat__head-actions {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex: 0 0 auto;
}

.chat__scope-toggle {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  min-height: 30px;
  padding: 0 var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
  color: var(--ink-soft);
  font-size: var(--text-sm);
}

.chat__scope-toggle:hover {
  border-color: var(--clay-line);
  color: var(--ink);
}

.chat__toggle-summary {
  color: var(--ink-faint);
  font-size: var(--text-xs);
}

.chat__sessions-actions {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
}

.chat__scope {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--line);
  background: var(--surface-warm);
}

.chat__scope-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: var(--space-3);
  margin: 0;
}

.chat__scope-grid dt {
  color: var(--ink-faint);
  font-size: var(--text-xs);
}

.chat__scope-grid dd {
  margin: 2px 0 0;
  color: var(--ink-soft);
  font-size: var(--text-sm);
  font-weight: 600;
}

.chat__history {
  height: 100%;
  min-height: 0;
  box-sizing: border-box;
  overflow-y: scroll;
  overscroll-behavior: contain;
  scrollbar-color: var(--line-strong) transparent;
  scrollbar-gutter: stable;
  scrollbar-width: thin;
  padding: var(--space-6) clamp(var(--space-4), 3vw, var(--space-8));
  background: linear-gradient(180deg, var(--surface), var(--surface-warm) 90%);
}

.chat__history::-webkit-scrollbar {
  width: 12px;
}

.chat__history::-webkit-scrollbar-thumb {
  min-height: 48px;
  border: 4px solid transparent;
  border-radius: var(--radius-pill);
  background-clip: padding-box;
  background-color: var(--line-strong);
}

.chat__history::-webkit-scrollbar-thumb:hover {
  background-color: var(--clay);
}

.msg {
  display: flex;
  align-items: flex-start;
  gap: var(--space-3);
  max-width: 820px;
  margin: 0 auto var(--space-6);
}

.msg--user {
  justify-content: flex-end;
}

.msg__avatar {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  flex: 0 0 auto;
  border-radius: var(--radius-sm);
  background: var(--clay);
  color: var(--ink-inverse);
  font-family: var(--font-serif);
  font-size: 14px;
}

.msg__avatar--user {
  border-radius: 50%;
  background: var(--surface-sunk);
  color: var(--ink-soft);
  font-family: var(--font-sans);
  font-size: var(--text-xs);
}

.msg__body {
  min-width: 0;
  max-width: min(680px, 100%);
}

.msg__meta {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin: 0 0 var(--space-2);
}

.msg__meta strong {
  font-size: var(--text-sm);
}

.msg__meta span {
  color: var(--ink-faint);
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
}

.msg__bubble {
  padding: var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--surface);
}

.msg__bubble--plain {
  border: 0;
  padding: 0;
  background: transparent;
}

.msg__bubble--user {
  border-color: var(--line-strong);
  background: var(--surface-sunk);
}

.msg__bubble.is-error {
  border-color: var(--brick-line);
  background: var(--brick-soft);
}

.msg__answer {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-md);
  line-height: var(--leading-relaxed);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.msg__pending {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  margin: 0;
}

.typing {
  display: inline-flex;
  gap: 4px;
}

.typing i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--clay);
  animation: typing 1s ease-in-out infinite;
}

.typing i:nth-child(2) {
  animation-delay: 0.12s;
}

.typing i:nth-child(3) {
  animation-delay: 0.24s;
}

@keyframes typing {
  0%,
  100% {
    opacity: 0.35;
    transform: translateY(0);
  }
  50% {
    opacity: 1;
    transform: translateY(-2px);
  }
}

.msg__evidence {
  margin-top: var(--space-4);
  border-top: 1px solid var(--line-soft);
  padding-top: var(--space-3);
}

.msg__evidence summary {
  color: var(--clay-deep);
  font-size: var(--text-sm);
  font-weight: 600;
  cursor: pointer;
}

.evidence {
  display: grid;
  gap: var(--space-2);
  margin-top: var(--space-3);
  padding: var(--space-3) var(--space-4);
  border-left: 2px solid var(--clay-line);
  border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  background: var(--surface-warm);
}

.evidence__line {
  margin: 0;
  color: var(--ink-soft);
  font-size: var(--text-sm);
  line-height: var(--leading-snug);
}

.evidence__line--quiet {
  color: var(--ink-muted);
}

.evidence__line--warn {
  color: var(--amber);
}

.evidence__sources {
  display: grid;
  gap: var(--space-3);
}

.evidence__sources li strong {
  display: block;
  font-size: var(--text-sm);
}

.evidence__sources li span {
  display: block;
  margin-top: 2px;
  color: var(--ink-muted);
  font-size: var(--text-sm);
  line-height: var(--leading-snug);
}

.msg__actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-top: var(--space-4);
  padding-top: var(--space-3);
  border-top: 1px solid var(--line-soft);
}

.msg__actions .helper-text {
  margin-right: auto;
}

.chat__suggestions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-top: var(--space-4);
}

.chat__suggestions button {
  min-height: 30px;
  padding: 0 var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-pill);
  background: var(--surface);
  color: var(--ink-soft);
  font-size: var(--text-sm);
  transition: border-color var(--dur) var(--ease), background var(--dur) var(--ease);
}

.chat__suggestions button:hover {
  border-color: var(--clay-line);
  background: var(--clay-soft);
  color: var(--clay-deep);
}

.chat__composer {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-4) var(--space-5) var(--space-5);
  border-top: 1px solid var(--line);
  background: var(--surface);
}

.chat__composer textarea {
  width: 100%;
  min-height: 60px;
  max-height: 180px;
  padding: var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface);
  color: var(--ink);
  line-height: var(--leading-snug);
  resize: vertical;
}

.chat__composer textarea:focus {
  outline: none;
  border-color: var(--clay);
  box-shadow: var(--focus-ring);
}

.chat__composer-bar {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex-wrap: wrap;
}

.chat__composer-bar .helper-text:nth-of-type(1) {
  margin-right: auto;
}

.chat__stream-status {
  margin: 0;
  color: var(--clay-deep);
}

@media (max-width: 1080px) {
  .chat {
    grid-template-columns: minmax(0, 1fr);
  }

  .chat__sessions {
    position: static;
    max-height: none;
  }
}
</style>
