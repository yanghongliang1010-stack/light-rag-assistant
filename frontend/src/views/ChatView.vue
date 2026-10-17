<script setup>
import {presentationState} from "../state/presentation-mode.js";
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { api, streamChat } from "../api/client.js";
import { appState, isSignedIn, notify, openLogin } from "../state/app.js";
import { ANSWER_MODE_LABELS, CACHE_STATUS_LABELS, DATA_MODE_LABELS, DEGRADATION_LABELS, INTENT_LABELS, RETRIEVAL_MODE_LABELS, intentLabel, toolLabel } from "../state/labels.js";
import { conversationTitle, createConversation, formatClock, formatConversationTime, loadConversationWorkspace, didLastConversationPersistenceSucceed, persistConversationWorkspace, MAX_SAVED_SESSIONS, MAX_SAVED_TURNS } from "../state/session.js";
import { groupConversations } from "../state/conversation-history.js";
import { exportConversationArchive, importConversationArchive } from "../state/conversation-archive.js";
import { saveOfficeBlob } from "../state/office-documents.js";
import { createAccountHistorySync, restoreLocalDrafts } from "../state/account-history-sync.js";
import { createConversationRequests, isAtConversationBottom, shouldSendQuestion } from "../state/chat-requests.js";
import { loadFlag, saveFlag } from "../state/layout.js";
import AppButton from "../components/ui/AppButton.vue";
import AppIcon from "../components/ui/AppIcon.vue";
import AnswerContent from "../components/chat/AnswerContent.vue";
import OfficeDocumentCard from "../components/chat/OfficeDocumentCard.vue";
// 旧版下拉框同时需要模式列表；新输入区不再显示该选择器。
// import { OFFICE_OUTPUT_MODES, officeOutputMode } from "../state/office-documents.js";
import { officeOutputMode } from "../state/office-documents.js";
import { conversationMenuPosition, questionSuggestions } from "../components/chat/chat-layout.js";

const props = defineProps({ status: { type: Object, default: () => ({}) } });
const SUGGESTIONS = computed(() => questionSuggestions(props.status));
const workspaceOwnerId = appState.signedInUserId;
const workspaceOwnerEpoch = appState.authEpoch;
const initial = loadConversationWorkspace();
const sessions = ref(initial.sessions);
const sessionId = ref(initial.currentSessionId);
const currentSession = computed(() => sessions.value.find(session => session.id === sessionId.value));
/* 旧版：从输入区下拉框读取并持久化输出格式。
const selectedOutputFormat = computed({
  get: () => officeOutputMode(currentSession.value?.outputFormat),
  set: value => { if (currentSession.value) { currentSession.value.outputFormat = officeOutputMode(value); saveWorkspace(); } },
});
*/
const turns = computed(() => currentSession.value?.turns || []);
const draft = ref(currentSession.value?.draft || "");
const sessionQuery = ref("");
const sessionGroups = computed(() => groupConversations(sessions.value, sessionQuery.value));
const sessionsOpen = ref(loadFlag("spatial:chat:sessions-open", true));
const sessionDrawerOpen = ref(false);
const contextOpen = ref(false);
const historyEl = ref(null), inputEl = ref(null), sessionDrawerEl = ref(null), historyToggleEl = ref(null), renameEl = ref(null);
const menuSessionId = ref(""), editingSessionId = ref(""), renameDraft = ref("");
const menuSession = computed(() => sessions.value.find(session => session.id === menuSessionId.value));
const sessionMenuEl = ref(null), sessionMenuPosition = ref({ left: 0, top: 0 });
let sessionMenuAnchor = null;
const feedbackPending = reactive(new Set()), deletingSessions = reactive(new Set()), copiedTurns = reactive(new Set());
const requestRevision = ref(0);
const requests = createConversationRequests(() => { requestRevision.value += 1; });
const activeRequest = computed(() => { requestRevision.value; return requests.get(sessionId.value); });
function sessionIsPending(targetId) { requestRevision.value; return Boolean(requests.get(targetId)); }
const streaming = computed(() => Boolean(activeRequest.value));
const unseenAnswer = ref(false);
const scrollPositions = new Map();
let disposed = false, persistenceWarningShown = false, draftTimer;

const historyReady = ref(workspaceOwnerId === 'mock-local-experience');
const historyError = ref('');
const historySync = historyReady.value ? null : createAccountHistorySync({ api,
  owns: () => workspaceOwnerId === appState.signedInUserId && workspaceOwnerEpoch === appState.authEpoch,
  onError: failure => { historyError.value = failure.message; notify(failure.message, 'error', 0); },
});
async function restoreAccountHistory() {
  if (!historySync || disposed) return;
  historyError.value = '';
  try {
    const saved = await historySync.load();
    if (disposed || workspaceOwnerId !== appState.signedInUserId || workspaceOwnerEpoch !== appState.authEpoch) return;
    if (saved) {
      // 原直接用服务端快照覆盖缓存，刷新时尚未同步的草稿会丢失。
      const local=loadConversationWorkspace();
      const merged=presentationState.enabled && local.sessions.every(item=>!item.turns.length&&!item.draft)?saved:restoreLocalDrafts(saved,local);
      persistConversationWorkspace(merged);
      const restored = loadConversationWorkspace();
      sessions.value = restored.sessions; sessionId.value = restored.currentSessionId;
      draft.value = currentSession.value?.draft || '';
    }
    historyReady.value = true;
    saveWorkspace();
    await nextTick(); await scrollToBottom();
  } catch (failure) { if (!disposed) historyError.value = failure.message; }
}

function saveWorkspace() {
  if (!historyReady.value || disposed || !isSignedIn.value || workspaceOwnerId !== appState.signedInUserId || workspaceOwnerEpoch !== appState.authEpoch) return;
  const normalized = persistConversationWorkspace({ currentSessionId: sessionId.value, sessions: sessions.value });
  // Use the same limits in memory and storage. Request turns retain their object identity.
  sessions.value = normalized.sessions;
  sessionId.value = normalized.currentSessionId;
  historySync?.save(normalized);
  if (!didLastConversationPersistenceSucceed() && !persistenceWarningShown) {
    persistenceWarningShown = true;
    notify("浏览器保存失败，关闭页面后会话将丢失。", "warning", 0);
  }
}
function saveDraft() {
  clearTimeout(draftTimer);
  if (currentSession.value) currentSession.value.draft = draft.value;
  if (!disposed && isSignedIn.value) saveWorkspace();
}

function exportHistory() {
  if (disposed || workspaceOwnerId !== appState.signedInUserId || workspaceOwnerEpoch !== appState.authEpoch) return;
  try {
    const text = exportConversationArchive({currentSessionId: sessionId.value, sessions: sessions.value}, workspaceOwnerId);
    saveOfficeBlob(new Blob([text], {type: "application/json"}), "会话备份.json");
  } catch (failure) { notify(failure.message, "error"); }
}

async function importHistory(file) {
  if (!file || disposed) return;
  const owner = appState.signedInUserId, epoch = appState.authEpoch;
  if (file.size > 2000000) { notify("会话备份超过 2 MB。", "error"); return; }
  if (sessions.value.some(item => sessionIsPending(item.id))) { notify("请等待回答完成后恢复会话。", "warning"); return; }
  try {
    const text = await file.text();
    if (disposed || owner !== appState.signedInUserId || epoch !== appState.authEpoch) return;
    const restored = importConversationArchive(text, owner, {currentSessionId: sessionId.value, sessions: sessions.value});
    sessions.value = restored.sessions; sessionId.value = restored.currentSessionId;
    draft.value = ""; saveWorkspace();
    notify("会话备份已合并。", "success");
  } catch (failure) {
    if (!disposed && owner === appState.signedInUserId && epoch === appState.authEpoch) notify(failure.message, "error");
  }
}
function autoGrowInput() {
  const element = inputEl.value;
  if (!element) return;
  element.style.height = "auto";
  element.style.height = `${Math.min(element.scrollHeight, 180)}px`;
}
watch(draft, () => {
  if (currentSession.value) currentSession.value.draft = draft.value;
  clearTimeout(draftTimer); draftTimer = setTimeout(saveDraft, 250);
  nextTick(autoGrowInput);
});
watch(sessionsOpen, value => { saveFlag("spatial:chat:sessions-open", value); if (!value) menuSessionId.value = ""; });

function rememberScroll() {
  if (historyEl.value) scrollPositions.set(sessionId.value, historyEl.value.scrollTop);
}
function onHistoryScroll() {
  rememberScroll();
  if (isAtConversationBottom(historyEl.value)) unseenAnswer.value = false;
}
async function scrollToBottom(expectedId = sessionId.value) {
  await nextTick();
  if (sessionId.value !== expectedId || disposed) return;
  if (historyEl.value) historyEl.value.scrollTop = historyEl.value.scrollHeight;
  unseenAnswer.value = false;
}
async function openSession(targetId) {
  if (targetId === sessionId.value || deletingSessions.has(targetId)) return;
  const target = sessions.value.find(session => session.id === targetId);
  if (!target) return;
  saveDraft(); rememberScroll(); menuSessionId.value = "";
  sessionId.value = targetId;
  draft.value = target.draft || "";
  sessionDrawerOpen.value = false; unseenAnswer.value = false;
  saveWorkspace();
  await nextTick();
  if (disposed || sessionId.value !== targetId) return;
  if (historyEl.value) historyEl.value.scrollTop = scrollPositions.has(targetId) ? scrollPositions.get(targetId) : historyEl.value.scrollHeight;
  autoGrowInput(); inputEl.value?.focus();
}
async function startNewSession() {
  if (!turns.value.length && !draft.value.trim()) { sessionDrawerOpen.value = false; inputEl.value?.focus(); return; }
  if (sessions.value.length >= MAX_SAVED_SESSIONS) { notify(`已保留 ${MAX_SAVED_SESSIONS} 个会话，请先删除一个会话。`, "info"); return; }
  saveDraft(); rememberScroll();
  const conversation = createConversation();
  sessions.value.unshift(conversation);
  sessionId.value = conversation.id; draft.value = "";
  sessionDrawerOpen.value = false; menuSessionId.value = ""; unseenAnswer.value = false;
  saveWorkspace(); await scrollToBottom(); inputEl.value?.focus();
}
function applyComplete(turn, body, question) {
  if (typeof body?.answer !== "string" || !body.answer.trim()) { markError(turn, "服务返回的回答为空，请重试。"); return; }
  Object.assign(turn, {
    status: "complete", answer: body.answer, answerMode: body.answer_mode,
    sources: body.sources || [], toolNames: body.tool_names || (body.tool_name ? [body.tool_name] : []),
    routingReason: body.routing_reason || "", retrievalMode: body.retrieval_mode || "", cacheStatus: body.cache_status || "bypassed",
    degradedReason: body.degraded_reason || "", intent: body.intent || "", sessionContext: body.session_context || null,
    executionId: body.execution_id || null, agentRunId: body.agent_run_id || null,
    document: body.document || null,
    resolvedQuestion: body.resolved_question || question,
    contextMerged: Boolean(body.resolved_question && body.resolved_question !== question), streamStatus: "",
  });
}
function markCancelled(turn) {
  Object.assign(turn, { status: "cancelled", answer: "已停止回答。", answerMode: "cancelled", sources: [], routingReason: "", retrievalMode: "not_applicable", degradedReason: "", streamStatus: "" });
}
function markError(turn, message) {
  Object.assign(turn, { status: "error", answer: message, answerMode: "error", sources: [], routingReason: "", retrievalMode: "not_applicable", streamStatus: "" });
}
async function ask({ retryTurn = null, retryQuestion = "", outputFormat = null } = {}) {
  const question = (retryTurn?.question || retryQuestion || draft.value).trim();
  const conversation = currentSession.value;
  if (!question || streaming.value || !conversation || deletingSessions.has(conversation.id)) { inputEl.value?.focus(); return; }
  if (!isSignedIn.value) { openLogin("请登录后继续问答。"); return; }
  // 旧版普通提问使用输入区下拉框的选择值。
  // const format = officeOutputMode(outputFormat || retryTurn?.outputFormat || selectedOutputFormat.value);
  const format = officeOutputMode(outputFormat || retryTurn?.outputFormat || "auto");
  const turn = reactive({
    id: crypto.randomUUID(), question, outputFormat: format, document: null, time: formatClock(), status: "pending", answer: "", answerMode: "", sources: [],
    toolNames: [], routingReason: "", retrievalMode: "", cacheStatus: "bypassed", degradedReason: "", intent: "", sessionContext: null,
    contextMerged: false, executionId: null, agentRunId: null, feedbackSubmitted: false, streamStatus: "正在连接…",
  });
  const request = requests.begin(conversation.id, appState.signedInUserId, turn.id, appState.authEpoch);
  if (!request) return;
  const retryIndex = retryTurn ? conversation.turns.findIndex(item => item.id === retryTurn.id) : -1;
  if (retryIndex >= 0) conversation.turns.splice(retryIndex, 1, turn);
  else conversation.turns = [...conversation.turns, turn].slice(-MAX_SAVED_TURNS);
  if (!conversation.customTitle && conversation.title === "新会话") conversation.title = conversationTitle(conversation.turns);
  conversation.updatedAt = new Date().toISOString();
  if (!retryTurn && !retryQuestion) { draft.value = ""; conversation.draft = ""; }
  clearTimeout(draftTimer); saveWorkspace();
  const accepts = () => !disposed && requests.accepts(request, appState.signedInUserId, appState.authEpoch) && sessions.value.some(session => session.id === request.sessionId);
  await scrollToBottom();
  if (!accepts()) { requests.finish(request); return; }
  try {
    const terminal = await streamChat({
      question, sessionId: request.sessionId, clientTurnId: request.turnId, outputFormat: format, signal: request.controller.signal,
      onEvent(event) { if (event === "accepted" && accepts()) turn.streamStatus = "正在处理…"; },
    });
    if (!accepts()) return;
    const follow = request.sessionId === sessionId.value && isAtConversationBottom(historyEl.value);
    if (terminal.cancelled) markCancelled(turn); else applyComplete(turn, terminal.completed, question);
    saveWorkspace();
    if (request.sessionId === sessionId.value) {
      if (follow) await scrollToBottom(); else unseenAnswer.value = true;
    }
  } catch (error) {
    if (!accepts()) return;
    const follow = request.sessionId === sessionId.value && isAtConversationBottom(historyEl.value);
    if (error.name === "AbortError") markCancelled(turn); else markError(turn, error.message || "回答失败，请重试。");
    saveWorkspace();
    if (request.sessionId === sessionId.value) { if (follow) await scrollToBottom(); else unseenAnswer.value = true; }
  } finally {
    requests.finish(request);
  }
}
function cancelConversation(targetId) {
  const request = requests.cancel(targetId);
  if (!request) return;
  const conversation = sessions.value.find(session => session.id === targetId);
  const turn = conversation?.turns.find(item => item.id === request.turnId);
  if (turn) markCancelled(turn);
  if (!disposed && isSignedIn.value) saveWorkspace();
  api.cancelStream(request.turnId).catch(() => {
    if (!disposed && request.ownerId === appState.signedInUserId && request.ownerEpoch === appState.authEpoch) notify("已停止等待，服务端停止请求发送失败。", "warning");
  });
}
function stopStream() { cancelConversation(sessionId.value); }
async function deleteSession(session) {
  if (!session || deletingSessions.has(session.id) || !window.confirm(`删除会话“${session.title}”？`)) return;
  const ownerId = appState.signedInUserId, ownerEpoch = appState.authEpoch;
  const targetId = session.id;
  deletingSessions.add(targetId); menuSessionId.value = "";
  cancelConversation(targetId);
  let cleanupFailed = false;
  try { await api.clearMemory(targetId); } catch { cleanupFailed = true; }
  finally { deletingSessions.delete(targetId); }
  if (disposed || ownerId !== appState.signedInUserId || ownerEpoch !== appState.authEpoch) return;
  saveDraft();
  sessions.value = sessions.value.filter(item => item.id !== targetId);
  scrollPositions.delete(targetId);
  if (!sessions.value.length) sessions.value.push(createConversation());
  if (sessionId.value === targetId) {
    const next = [...sessions.value].sort((a, b) => String(b.updatedAt).localeCompare(String(a.updatedAt)))[0];
    sessionId.value = next.id; draft.value = next.draft || ""; unseenAnswer.value = false;
    await nextTick(); if (historyEl.value) historyEl.value.scrollTop = scrollPositions.get(next.id) ?? historyEl.value.scrollHeight;
  }
  saveWorkspace(); notify(cleanupFailed ? "本机记录已删除，服务端上下文清理失败。" : "会话已删除。", cleanupFailed ? "warning" : "success");
}
async function editSessionTitle(session) {
  editingSessionId.value = session.id; renameDraft.value = session.title; menuSessionId.value = "";
  await nextTick(); renameEl.value?.focus(); renameEl.value?.select();
}
function setRenameEl(element) { if (element) renameEl.value = element; }
function renameSession() {
  const title = renameDraft.value.trim();
  const session = sessions.value.find(item => item.id === editingSessionId.value);
  if (!title) { renameEl.value?.focus(); return; }
  if (session) { session.customTitle = title; session.title = title; saveWorkspace(); }
  editingSessionId.value = "";
}
async function submitFeedback(turn, kind) {
  if (!turn || turn.feedbackSubmitted || feedbackPending.has(turn.id)) return;
  const targetId = sessionId.value, ownerId = appState.signedInUserId, ownerEpoch = appState.authEpoch;
  feedbackPending.add(turn.id);
  try {
    await api.feedback({ session_id: targetId, feedback_kind: kind, category: "answer_quality", agent_run_id: turn.agentRunId || undefined, execution_id: turn.executionId || undefined });
    if (disposed || ownerId !== appState.signedInUserId || ownerEpoch !== appState.authEpoch) return;
    const original = sessions.value.find(session => session.id === targetId)?.turns.find(item => item.id === turn.id);
    if (original) { original.feedbackSubmitted = true; original.feedbackKind = kind; saveWorkspace(); }
  } catch (error) { if (!disposed && ownerId === appState.signedInUserId && ownerEpoch === appState.authEpoch) notify(error.message, "error"); }
  finally { feedbackPending.delete(turn.id); }
}
async function copyAnswer(turn) {
  const ownerId = appState.signedInUserId, ownerEpoch = appState.authEpoch;
  try { await navigator.clipboard.writeText(turn.answer); if (!disposed && ownerId === appState.signedInUserId && ownerEpoch === appState.authEpoch) copiedTurns.add(turn.id); }
  catch { if (!disposed && ownerId === appState.signedInUserId && ownerEpoch === appState.authEpoch) notify("复制失败，请选中文字复制。", "error"); }
}
function onComposerKeydown(event) { if (shouldSendQuestion(event)) { event.preventDefault(); ask(); } }
function toggleSessionDrawer() { if (!sessionsOpen.value) sessionsOpen.value = true; sessionDrawerOpen.value = !sessionDrawerOpen.value; }
function resizeWorkspace() { menuSessionId.value = ""; if (window.innerWidth > 1100) sessionDrawerOpen.value = false; }
function closeSessionMenu(event) { if (!event.target.closest?.(".chat__session-menu,.chat__session-options")) menuSessionId.value = ""; }
function closeMenuOnScroll(event) { if (!sessionMenuEl.value?.contains(event.target)) menuSessionId.value = ""; }
function closeMenuOnFocus(event) { if (menuSessionId.value && !sessionMenuEl.value?.contains(event.target) && !sessionMenuAnchor?.contains(event.target)) menuSessionId.value = ""; }
async function toggleSessionMenu(session, event) {
  if (menuSessionId.value === session.id) { menuSessionId.value = ""; return; }
  sessionMenuAnchor = event.currentTarget;
  sessionMenuPosition.value = conversationMenuPosition(sessionMenuAnchor.getBoundingClientRect(), { width: window.innerWidth, height: window.innerHeight });
  menuSessionId.value = session.id;
  await nextTick();
  if (menuSessionId.value !== session.id) return;
  sessionMenuEl.value?.querySelector("button")?.focus();
}
function onSessionMenuKeydown(event) {
  const nodes = [...(sessionMenuEl.value?.querySelectorAll("button:not(:disabled)") || [])];
  const index = nodes.indexOf(document.activeElement);
  if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
    event.preventDefault();
    const next = event.key === "Home" ? 0 : event.key === "End" ? nodes.length - 1 : (index + (event.key === "ArrowDown" ? 1 : -1) + nodes.length) % nodes.length;
    nodes[next]?.focus();
  } else if (event.key === "Escape") {
    event.preventDefault(); event.stopPropagation(); menuSessionId.value = ""; sessionMenuAnchor?.focus();
  } else if (event.key === "Tab") {
    event.preventDefault();
    const scope = sessionDrawerOpen.value ? sessionDrawerEl.value : sessionDrawerEl.value?.closest(".chat");
    const controls = [...(scope?.querySelectorAll("button:not(:disabled),input:not(:disabled),textarea:not(:disabled),[tabindex='0']") || [])].filter(node => node.getClientRects().length);
    const anchorIndex = controls.indexOf(sessionMenuAnchor);
    menuSessionId.value = "";
    (event.shiftKey ? sessionMenuAnchor : controls[(anchorIndex + 1) % controls.length])?.focus();
  }
}
function onRenameKeydown(event) { if (shouldSendQuestion(event)) { event.preventDefault(); renameSession(); } }
watch(sessionDrawerOpen, async open => {
  await nextTick();
  if (open) sessionDrawerEl.value?.querySelector("button:not(:disabled)")?.focus();
  else if (appState.view === "question") historyToggleEl.value?.focus();
});
watch(() => appState.view, view => { if (view !== "question") { sessionDrawerOpen.value = false; menuSessionId.value = ""; } });
watch(() => [appState.signedInUserId, appState.authEpoch], () => {
  requests.cancelAll(); feedbackPending.clear(); clearTimeout(draftTimer);
  for (const session of sessions.value) for (const turn of session.turns) if (turn.status === "pending") markError(turn, "登录状态已更新，回答中断。");
}, { flush: "sync" });
function onGlobalKeydown(event) {
  if (event.defaultPrevented || appState.view !== "question" || event.isComposing || event.keyCode === 229 || document.querySelector("dialog[open]")) return;
  if (event.key === "Escape") {
    if (editingSessionId.value) { event.preventDefault(); editingSessionId.value = ""; return; }
    if (menuSessionId.value) { event.preventDefault(); menuSessionId.value = ""; return; }
    if (sessionDrawerOpen.value) { event.preventDefault(); sessionDrawerOpen.value = false; return; }
    if (streaming.value) { event.preventDefault(); stopStream(); }
  }
  if (sessionDrawerOpen.value && event.key === "Tab") {
    const nodes = [...sessionDrawerEl.value.querySelectorAll("button:not(:disabled),input:not(:disabled)")].filter(node => node.getClientRects().length);
    const first = nodes[0], last = nodes.at(-1);
    if ((event.shiftKey && document.activeElement === first) || (!event.shiftKey && document.activeElement === last)) { event.preventDefault(); (event.shiftKey ? last : first)?.focus(); }
  }
}
// One source of system state: the app owns refreshes and passes this snapshot.
async function refreshSystemStatus() { return props.status; }
const dataModeLabel = computed(() => DATA_MODE_LABELS[props.status?.data_mode || props.status?.mode] || props.status?.data_mode_label || (props.status?.degradation_reason ? "读取失败" : "读取中"));
const scopeFacts = computed(() => [
  { label: "数据模式", value: dataModeLabel.value }, { label: "数据日期", value: props.status?.data_date || (props.status?.data_mode ? "未提供" : "未读取") },
  { label: "数据批次", value: props.status?.data_batch || (props.status?.data_mode ? "未提供" : "未读取") },
]);
const latestContext = computed(() => [...turns.value].reverse().find(turn => turn.status === "complete" && turn.sessionContext)?.sessionContext);
const contextSummary = computed(() => {
  const context = latestContext.value;
  return [context?.entity_id && `对象 ${context.entity_id}`, context?.active_intent && `任务 ${intentLabel(context.active_intent)}`].filter(Boolean).join(" · ");
});
onMounted(() => {
  restoreAccountHistory();
  window.addEventListener("keydown", onGlobalKeydown); window.addEventListener("resize", resizeWorkspace);
  document.addEventListener("click", closeSessionMenu); document.addEventListener("scroll", closeMenuOnScroll, true); document.addEventListener("focusin", closeMenuOnFocus); window.addEventListener("pagehide", saveDraft);
  scrollToBottom(); nextTick(autoGrowInput);
});
onBeforeUnmount(() => {
  if (isSignedIn.value) saveDraft();
  historySync?.dispose().catch(() => {});
  disposed = true; clearTimeout(draftTimer); requests.cancelAll();
  window.removeEventListener("keydown", onGlobalKeydown); window.removeEventListener("resize", resizeWorkspace);
  document.removeEventListener("click", closeSessionMenu); document.removeEventListener("scroll", closeMenuOnScroll, true); document.removeEventListener("focusin", closeMenuOnFocus); window.removeEventListener("pagehide", saveDraft);
});
defineExpose({ ask, startNewSession, refreshSystemStatus });
</script>

<!-- 旧问答多根模板：保留对照。
<template>
  <div v-if="!historyReady" class="account-history-gate" role="status"><p>{{ historyError || "正在读取你的历史…" }}</p><AppButton v-if="historyError" @click="restoreAccountHistory">重试读取历史</AppButton><AppButton v-if="historyError" @click="exportHistory">导出本机备份</AppButton></div>
  <div v-if="historyReady" class="chat" :class="{ 'is-sessions-collapsed': !sessionsOpen, 'is-history-open': sessionDrawerOpen, 'is-empty-chat': !turns.length }">
    <div v-if="historyError" class="account-history-warning" role="alert">{{ historyError }} <button @click="exportHistory">导出备份</button><button @click="historySync.retry().then(() => historyError = '').catch(() => {})">重试保存</button></div>
    <button v-if="sessionDrawerOpen" class="chat__drawer-backdrop" type="button" aria-label="关闭会话列表" @click="sessionDrawerOpen = false"></button>
    <aside id="chat-session-drawer" ref="sessionDrawerEl" class="chat__sessions" aria-label="历史会话" :role="sessionDrawerOpen ? 'dialog' : undefined" :aria-modal="sessionDrawerOpen ? 'true' : undefined" :aria-owns="sessionDrawerOpen && menuSession ? 'chat-session-options' : undefined">
      <div class="chat__sessions-head"><strong>历史会话</strong><button class="chat__icon-btn" type="button" aria-label="收起会话列表" title="收起会话列表" @click="sessionsOpen = false; sessionDrawerOpen = false"><AppIcon name="chevronLeft" :size="16" /></button></div>
      <button class="chat__new-session" type="button" @click="startNewSession"><AppIcon name="plus" :size="18" />新建会话</button>
      <details class="chat__archive"><summary>会话备份</summary><button type="button" @click="exportHistory">导出会话</button><label>恢复会话<input type="file" accept=".json,application/json" @change="importHistory($event.target.files?.[0]); $event.target.value = ''" /></label><small>本人账号的数据库历史最多24个会话，每个保留最近20轮；备份仅由当前账号恢复。</small></details>
      <label class="chat__session-search"><span class="sr-only">搜索历史会话</span><AppIcon name="search" :size="15" /><input v-model="sessionQuery" type="search" placeholder="搜索会话" /></label>
      <div class="chat__session-list">
        <section v-for="group in sessionGroups" :key="group.id" class="chat__session-group">
          <h3>{{ group.label }}</h3>
          <div v-for="session in group.sessions" :key="session.id" class="chat__session-row" :class="{ 'is-current': session.id === sessionId }">
            <div v-if="editingSessionId === session.id" class="chat__session-rename">
              <input :ref="setRenameEl" v-model="renameDraft" aria-label="会话名称" maxlength="80" @keydown="onRenameKeydown" />
              <button type="button" aria-label="保存会话名称" @click="renameSession"><AppIcon name="check" :size="15" /></button>
              <button type="button" aria-label="取消重命名" @click="editingSessionId = ''"><AppIcon name="close" :size="15" /></button>
            </div>
            <template v-else>
              <button class="chat__session-item" type="button" :title="session.title" :aria-label="`打开会话：${session.title}`" :aria-current="session.id === sessionId ? 'true' : undefined" :disabled="deletingSessions.has(session.id)" @click="openSession(session.id)">
                <strong>{{ session.title }}</strong><span v-if="sessionIsPending(session.id)" class="chat__session-pending" aria-label="正在回答"></span><time>{{ formatConversationTime(session.updatedAt) }}</time>
              </button>
              <div class="chat__session-menu">
                <button class="chat__session-more" type="button" :aria-label="`会话操作：${session.title}`" :aria-expanded="menuSessionId === session.id" :disabled="deletingSessions.has(session.id)" @click="toggleSessionMenu(session, $event)"><AppIcon name="sliders" :size="14" /></button>
              </div>
            </template>
          </div>
        </section>
        <p v-if="!sessionGroups.length" class="chat__session-empty">没有匹配的会话</p>
      </div>
    </aside>
    <Teleport to="body">
      <div v-if="menuSession" id="chat-session-options" ref="sessionMenuEl" class="chat__session-options" role="group" :aria-label="`会话操作：${menuSession.title}`" :style="{ left: `${sessionMenuPosition.left}px`, top: `${sessionMenuPosition.top}px` }" @keydown="onSessionMenuKeydown">
        <button type="button" :aria-label="`重命名会话：${menuSession.title}`" @click="editSessionTitle(menuSession)">重命名</button>
        <button class="chat__session-delete" type="button" :aria-label="`删除会话：${menuSession.title}`" @click="deleteSession(menuSession)">删除</button>
      </div>
    </Teleport>
    <section class="chat__main" aria-label="运营问答对话">
      <header class="chat__head">
        <button v-if="!sessionsOpen" class="chat__head-icon" type="button" aria-label="展开会话列表" title="展开会话列表" aria-controls="chat-session-drawer" @click="sessionsOpen = true"><AppIcon name="chevronRight" :size="16" /></button>
        <button ref="historyToggleEl" class="chat__history-toggle" type="button" aria-label="打开会话列表" :aria-expanded="sessionDrawerOpen" aria-controls="chat-session-drawer" @click="toggleSessionDrawer"><AppIcon name="chat" :size="17" /></button>
        <h2 :title="currentSession?.title">{{ currentSession?.title || "新会话" }}</h2>
        <button v-if="!sessionDrawerOpen" class="chat__head-new" :class="{ 'chat__head-new--in-rail': sessionsOpen }" type="button" aria-label="新建会话" title="新建会话" @click="startNewSession"><AppIcon name="plus" :size="17" /></button>
        <button class="chat__head-icon" type="button" aria-label="查看数据范围" title="数据范围" :aria-expanded="contextOpen" @click="contextOpen = !contextOpen"><AppIcon name="shield" :size="17" /></button>
      </header>
      <aside v-if="contextOpen" class="chat__scope" aria-label="当前数据范围">
        <dl class="chat__scope-grid"><div v-for="fact in scopeFacts" :key="fact.label"><dt>{{ fact.label }}</dt><dd>{{ fact.value }}</dd></div></dl>
        <p v-if="props.status?.degradation_reason" class="helper-text">{{ props.status.degradation_reason }}</p>
        <p v-if="contextSummary" class="chat__context-note">{{ contextSummary }}</p>
      </aside>
      <div ref="historyEl" class="chat__history" :class="{ 'is-empty': !turns.length }" aria-label="会话消息" tabindex="0" @scroll="onHistoryScroll">
        <div class="chat__column">
          <section v-if="!turns.length" class="chat__overview" aria-labelledby="chat-welcome-title">
            <h2 id="chat-welcome-title">今天想了解什么？</h2>
            <div class="chat__suggestions" aria-label="快捷问题"><button v-for="suggestion in SUGGESTIONS" :key="suggestion.label" type="button" :aria-label="suggestion.question" @click="draft = suggestion.question; inputEl?.focus()"><span class="chat__suggestion-label">{{ suggestion.label }}</span><span class="chat__suggestion-question">{{ suggestion.question }}</span><AppIcon name="chevronRight" :size="15" /></button></div>
          </section>
          <template v-for="turn in turns" :key="turn.id">
            <article class="msg msg--user" :data-turn="turn.id" aria-label="提问"><div class="msg__bubble msg__bubble--user"><p>{{ turn.question }}</p></div></article>
            <article class="msg msg--assistant" :data-turn="`${turn.id}-answer`" aria-label="回答">
              <div class="msg__body">
                <p v-if="turn.status === 'pending'" class="msg__pending" role="status"><span class="typing" aria-hidden="true"><i></i><i></i><i></i></span>{{ turn.streamStatus || "正在处理…" }}</p>
                <div v-else class="msg__answer" :class="{ 'is-error': turn.status === 'error', 'is-cancelled': turn.status === 'cancelled' }">
                  <AnswerContent v-if="turn.status === 'complete'" :content="turn.answer" @copy-error="notify('复制失败，请选中文字复制。', 'error')" />
                  <p v-else role="status">{{ turn.answer }}</p>
                </div>
                <details v-if="turn.status === 'complete'" class="msg__evidence">
                  <summary>查看本次依据<span v-if="turn.sources?.length"> · {{ turn.sources.length }} 个来源</span></summary>
                  <div class="evidence">
                    <p v-if="turn.answerMode" class="evidence__line">回答方式：{{ ANSWER_MODE_LABELS[turn.answerMode] || turn.answerMode }}</p>
                    <ul v-if="turn.sources?.length" class="evidence__sources"><li v-for="(source, index) in turn.sources" :key="index"><strong>{{ source.filename }}</strong><span>{{ source.text }}</span></li></ul>
                    <p v-if="turn.intent" class="evidence__line">任务：{{ INTENT_LABELS[turn.intent] || turn.intent }}</p>
                    <p v-if="turn.toolNames?.length" class="evidence__line">调用工具：{{ [...new Set(turn.toolNames)].map(toolLabel).join("、") }}</p>
                    <p v-if="turn.routingReason" class="evidence__line">{{ turn.routingReason }}</p>
                    <p v-if="turn.contextMerged" class="evidence__line">已使用本会话上下文</p>
                    <p v-if="turn.sessionContext?.entity_id" class="chat__context-note">对象 {{ turn.sessionContext.entity_id }}</p>
                    <p v-if="turn.degradedReason" class="evidence__line evidence__line--warn">{{ DEGRADATION_LABELS[turn.degradedReason] || turn.degradedReason }}</p>
                    <p v-if="turn.cacheStatus" class="evidence__line evidence__line--quiet">缓存：{{ CACHE_STATUS_LABELS[turn.cacheStatus] || turn.cacheStatus }}</p>
                    <p v-if="turn.retrievalMode" class="evidence__line evidence__line--quiet">检索：{{ RETRIEVAL_MODE_LABELS[turn.retrievalMode] || turn.retrievalMode }}</p>
                    <p v-if="turn.agentRunId || turn.executionId" class="evidence__line evidence__line--quiet">运行编号：{{ turn.agentRunId || turn.executionId }}</p>
                  </div>
                </details>
                <OfficeDocumentCard v-if="turn.status === 'complete' && turn.document" :document="turn.document" @regenerate="ask({ retryQuestion: turn.resolvedQuestion || turn.question, outputFormat: turn.document.format })" />
                <div v-if="turn.status === 'complete'" class="msg__actions">
                  <button type="button" :aria-label="copiedTurns.has(turn.id) ? '回答已复制' : '复制回答'" :title="copiedTurns.has(turn.id) ? '已复制' : '复制回答'" @click="copyAnswer(turn)"><AppIcon :name="copiedTurns.has(turn.id) ? 'check' : 'copy'" :size="15" /></button>
                  <template v-if="!turn.document"><button type="button" :disabled="streaming" @click="ask({ retryQuestion: turn.resolvedQuestion || turn.question, outputFormat: 'xlsx' })">生成 Excel</button><button type="button" :disabled="streaming" @click="ask({ retryQuestion: turn.resolvedQuestion || turn.question, outputFormat: 'pdf' })">生成 PDF</button></template>
                  <span v-if="turn.feedbackSubmitted" class="msg__feedback-done" role="status">反馈已提交。</span>
                  <template v-else><button type="button" :disabled="feedbackPending.has(turn.id)" @click="submitFeedback(turn, 'helpful')">有帮助</button><button type="button" :disabled="feedbackPending.has(turn.id)" @click="submitFeedback(turn, 'needs_improvement')">需改进</button></template>
                  <span v-if="feedbackPending.has(turn.id)" class="msg__feedback-done" role="status">正在提交…</span>
                </div>
                <div v-else-if="turn.status === 'error' || turn.status === 'cancelled'" class="msg__actions"><AppButton variant="quiet" size="sm" :disabled="streaming" @click="ask({ retryTurn: turn })"><AppIcon name="refresh" :size="14" />重试</AppButton></div>
              </div>
            </article>
          </template>
        </div>
      </div>
      <div v-if="unseenAnswer" class="chat__new-answer"><button type="button" @click="scrollToBottom()"><AppIcon name="moveDown" :size="14" />查看新回答</button></div>
      <footer class="chat__composer"><div class="chat__column">
        <form class="chat__composer-shell" @submit.prevent="ask">
          <label class="sr-only" for="question-input">输入你的问题</label>
          <textarea id="question-input" ref="inputEl" v-model="draft" maxlength="1000" rows="1" placeholder="输入问题" @keydown="onComposerKeydown"></textarea>
          <div class="chat__composer-bar">
            〈!-- 旧版输出格式选择器，已从输入区移除；Excel/PDF 仍由回答操作按钮触发。
            <label class="sr-only" for="question-output-format">输出格式</label>
            <select id="question-output-format" v-model="selectedOutputFormat" class="chat__output-format" :disabled="streaming" aria-label="输出格式">
              <option v-for="mode in OFFICE_OUTPUT_MODES" :key="mode.value" :value="mode.value">{{ mode.label }}</option>
            </select>
            --〉
            <span class="chat__composer-hint">Enter 发送 · Shift+Enter 换行</span>
            <span class="chat__composer-spacer"></span>
            <span v-if="draft.length >= 900" class="chat__character-count">{{ draft.length }}/1000</span>
            <AppButton v-if="streaming" class="chat__stop" variant="outline" size="sm" aria-label="停止回答" title="停止回答（Esc）" @click="stopStream"><AppIcon name="stop" :size="15" />停止</AppButton>
            <AppButton v-else class="chat__send" variant="primary" size="sm" type="submit" :disabled="!draft.trim() || deletingSessions.has(sessionId)" aria-label="发送问题"><AppIcon name="moveUp" :size="19" /></AppButton>
          </div>
        </form>
      </div></footer>
    </section>
  </div>
</template>
-->
<template>
  <div class="chat-view-root">
  <div v-if="!historyReady" class="account-history-gate" role="status"><p>{{ historyError || "正在读取你的历史…" }}</p><AppButton v-if="historyError" @click="restoreAccountHistory">重试读取历史</AppButton><AppButton v-if="historyError" @click="exportHistory">导出本机备份</AppButton></div>
  <div v-if="historyReady" class="chat" :class="{ 'is-sessions-collapsed': !sessionsOpen, 'is-history-open': sessionDrawerOpen, 'is-empty-chat': !turns.length }">
    <div v-if="historyError" class="account-history-warning" role="alert">{{ historyError }} <button @click="exportHistory">导出备份</button><button @click="historySync.retry().then(() => historyError = '').catch(() => {})">重试保存</button></div>
    <button v-if="sessionDrawerOpen" class="chat__drawer-backdrop" type="button" aria-label="关闭会话列表" @click="sessionDrawerOpen = false"></button>
    <aside id="chat-session-drawer" ref="sessionDrawerEl" class="chat__sessions" aria-label="历史会话" :role="sessionDrawerOpen ? 'dialog' : undefined" :aria-modal="sessionDrawerOpen ? 'true' : undefined" :aria-owns="sessionDrawerOpen && menuSession ? 'chat-session-options' : undefined">
      <div class="chat__sessions-head"><strong>历史会话</strong><button class="chat__icon-btn" type="button" aria-label="收起会话列表" title="收起会话列表" @click="sessionsOpen = false; sessionDrawerOpen = false"><AppIcon name="chevronLeft" :size="16" /></button></div>
      <button class="chat__new-session" type="button" @click="startNewSession"><AppIcon name="plus" :size="18" />新建会话</button>
      <details class="chat__archive"><summary>会话备份</summary><button type="button" @click="exportHistory">导出会话</button><label>恢复会话<input type="file" accept=".json,application/json" @change="importHistory($event.target.files?.[0]); $event.target.value = ''" /></label><small>本人账号的数据库历史最多24个会话，每个保留最近20轮；备份仅由当前账号恢复。</small></details>
      <label class="chat__session-search"><span class="sr-only">搜索历史会话</span><AppIcon name="search" :size="15" /><input v-model="sessionQuery" type="search" placeholder="搜索会话" /></label>
      <div class="chat__session-list">
        <section v-for="group in sessionGroups" :key="group.id" class="chat__session-group">
          <h3>{{ group.label }}</h3>
          <div v-for="session in group.sessions" :key="session.id" class="chat__session-row" :class="{ 'is-current': session.id === sessionId }">
            <div v-if="editingSessionId === session.id" class="chat__session-rename">
              <input :ref="setRenameEl" v-model="renameDraft" aria-label="会话名称" maxlength="80" @keydown="onRenameKeydown" />
              <button type="button" aria-label="保存会话名称" @click="renameSession"><AppIcon name="check" :size="15" /></button>
              <button type="button" aria-label="取消重命名" @click="editingSessionId = ''"><AppIcon name="close" :size="15" /></button>
            </div>
            <template v-else>
              <button class="chat__session-item" type="button" :title="session.title" :aria-label="`打开会话：${session.title}`" :aria-current="session.id === sessionId ? 'true' : undefined" :disabled="deletingSessions.has(session.id)" @click="openSession(session.id)">
                <strong>{{ session.title }}</strong><span v-if="sessionIsPending(session.id)" class="chat__session-pending" aria-label="正在回答"></span><time>{{ formatConversationTime(session.updatedAt) }}</time>
              </button>
              <div class="chat__session-menu">
                <button class="chat__session-more" type="button" :aria-label="`会话操作：${session.title}`" :aria-expanded="menuSessionId === session.id" :disabled="deletingSessions.has(session.id)" @click="toggleSessionMenu(session, $event)"><AppIcon name="sliders" :size="14" /></button>
              </div>
            </template>
          </div>
        </section>
        <p v-if="!sessionGroups.length" class="chat__session-empty">没有匹配的会话</p>
      </div>
    </aside>
    <Teleport to="body">
      <div v-if="menuSession" id="chat-session-options" ref="sessionMenuEl" class="chat__session-options" role="group" :aria-label="`会话操作：${menuSession.title}`" :style="{ left: `${sessionMenuPosition.left}px`, top: `${sessionMenuPosition.top}px` }" @keydown="onSessionMenuKeydown">
        <button type="button" :aria-label="`重命名会话：${menuSession.title}`" @click="editSessionTitle(menuSession)">重命名</button>
        <button class="chat__session-delete" type="button" :aria-label="`删除会话：${menuSession.title}`" @click="deleteSession(menuSession)">删除</button>
      </div>
    </Teleport>
    <section class="chat__main" aria-label="运营问答对话">
      <header class="chat__head">
        <button v-if="!sessionsOpen" class="chat__head-icon" type="button" aria-label="展开会话列表" title="展开会话列表" aria-controls="chat-session-drawer" @click="sessionsOpen = true"><AppIcon name="chevronRight" :size="16" /></button>
        <button ref="historyToggleEl" class="chat__history-toggle" type="button" aria-label="打开会话列表" :aria-expanded="sessionDrawerOpen" aria-controls="chat-session-drawer" @click="toggleSessionDrawer"><AppIcon name="chat" :size="17" /></button>
        <h2 :title="currentSession?.title">{{ currentSession?.title || "新会话" }}</h2>
        <button v-if="!sessionDrawerOpen" class="chat__head-new" :class="{ 'chat__head-new--in-rail': sessionsOpen }" type="button" aria-label="新建会话" title="新建会话" @click="startNewSession"><AppIcon name="plus" :size="17" /></button>
        <button class="chat__head-icon" type="button" aria-label="查看数据范围" title="数据范围" :aria-expanded="contextOpen" @click="contextOpen = !contextOpen"><AppIcon name="shield" :size="17" /></button>
      </header>
      <aside v-if="contextOpen" class="chat__scope" aria-label="当前数据范围">
        <dl class="chat__scope-grid"><div v-for="fact in scopeFacts" :key="fact.label"><dt>{{ fact.label }}</dt><dd>{{ fact.value }}</dd></div></dl>
        <p v-if="props.status?.degradation_reason" class="helper-text">{{ props.status.degradation_reason }}</p>
        <p v-if="contextSummary" class="chat__context-note">{{ contextSummary }}</p>
      </aside>
      <div ref="historyEl" class="chat__history" :class="{ 'is-empty': !turns.length }" aria-label="会话消息" tabindex="0" @scroll="onHistoryScroll">
        <div class="chat__column">
          <section v-if="!turns.length" class="chat__overview" aria-labelledby="chat-welcome-title">
            <h2 id="chat-welcome-title">今天想了解什么？</h2>
            <div class="chat__suggestions" aria-label="快捷问题"><button v-for="suggestion in SUGGESTIONS" :key="suggestion.label" type="button" :aria-label="suggestion.question" @click="draft = suggestion.question; inputEl?.focus()"><span class="chat__suggestion-label">{{ suggestion.label }}</span><span class="chat__suggestion-question">{{ suggestion.question }}</span><AppIcon name="chevronRight" :size="15" /></button></div>
          </section>
          <template v-for="turn in turns" :key="turn.id">
            <article class="msg msg--user" :data-turn="turn.id" aria-label="提问"><div class="msg__bubble msg__bubble--user"><p>{{ turn.question }}</p></div></article>
            <article class="msg msg--assistant" :data-turn="`${turn.id}-answer`" aria-label="回答">
              <div class="msg__body">
                <p v-if="turn.status === 'pending'" class="msg__pending" role="status"><span class="typing" aria-hidden="true"><i></i><i></i><i></i></span>{{ turn.streamStatus || "正在处理…" }}</p>
                <div v-else class="msg__answer" :class="{ 'is-error': turn.status === 'error', 'is-cancelled': turn.status === 'cancelled' }">
                  <AnswerContent v-if="turn.status === 'complete'" :content="turn.answer" @copy-error="notify('复制失败，请选中文字复制。', 'error')" />
                  <p v-else role="status">{{ turn.answer }}</p>
                </div>
                <details v-if="turn.status === 'complete'" class="msg__evidence">
                  <summary>查看本次依据<span v-if="turn.sources?.length"> · {{ turn.sources.length }} 个来源</span></summary>
                  <div class="evidence">
                    <p v-if="turn.answerMode" class="evidence__line">回答方式：{{ ANSWER_MODE_LABELS[turn.answerMode] || turn.answerMode }}</p>
                    <ul v-if="turn.sources?.length" class="evidence__sources"><li v-for="(source, index) in turn.sources" :key="index"><strong>{{ source.filename }}</strong><span>{{ source.text }}</span></li></ul>
                    <p v-if="turn.intent" class="evidence__line">任务：{{ INTENT_LABELS[turn.intent] || turn.intent }}</p>
                    <p v-if="turn.toolNames?.length" class="evidence__line">调用工具：{{ [...new Set(turn.toolNames)].map(toolLabel).join("、") }}</p>
                    <p v-if="turn.routingReason" class="evidence__line">{{ turn.routingReason }}</p>
                    <p v-if="turn.contextMerged" class="evidence__line">已使用本会话上下文</p>
                    <p v-if="turn.sessionContext?.entity_id" class="chat__context-note">对象 {{ turn.sessionContext.entity_id }}</p>
                    <p v-if="turn.degradedReason" class="evidence__line evidence__line--warn">{{ DEGRADATION_LABELS[turn.degradedReason] || turn.degradedReason }}</p>
                    <p v-if="turn.cacheStatus" class="evidence__line evidence__line--quiet">缓存：{{ CACHE_STATUS_LABELS[turn.cacheStatus] || turn.cacheStatus }}</p>
                    <p v-if="turn.retrievalMode" class="evidence__line evidence__line--quiet">检索：{{ RETRIEVAL_MODE_LABELS[turn.retrievalMode] || turn.retrievalMode }}</p>
                    <p v-if="turn.agentRunId || turn.executionId" class="evidence__line evidence__line--quiet">运行编号：{{ turn.agentRunId || turn.executionId }}</p>
                  </div>
                </details>
                <OfficeDocumentCard v-if="turn.status === 'complete' && turn.document" :document="turn.document" @regenerate="ask({ retryQuestion: turn.resolvedQuestion || turn.question, outputFormat: turn.document.format })" />
                <div v-if="turn.status === 'complete'" class="msg__actions">
                  <button type="button" :aria-label="copiedTurns.has(turn.id) ? '回答已复制' : '复制回答'" :title="copiedTurns.has(turn.id) ? '已复制' : '复制回答'" @click="copyAnswer(turn)"><AppIcon :name="copiedTurns.has(turn.id) ? 'check' : 'copy'" :size="15" /></button>
                  <template v-if="!turn.document"><button type="button" :disabled="streaming" @click="ask({ retryQuestion: turn.resolvedQuestion || turn.question, outputFormat: 'xlsx' })">生成 Excel</button><button type="button" :disabled="streaming" @click="ask({ retryQuestion: turn.resolvedQuestion || turn.question, outputFormat: 'pdf' })">生成 PDF</button></template>
                  <span v-if="turn.feedbackSubmitted" class="msg__feedback-done" role="status">反馈已提交。</span>
                  <template v-else><button type="button" :disabled="feedbackPending.has(turn.id)" @click="submitFeedback(turn, 'helpful')">有帮助</button><button type="button" :disabled="feedbackPending.has(turn.id)" @click="submitFeedback(turn, 'needs_improvement')">需改进</button></template>
                  <span v-if="feedbackPending.has(turn.id)" class="msg__feedback-done" role="status">正在提交…</span>
                </div>
                <div v-else-if="turn.status === 'error' || turn.status === 'cancelled'" class="msg__actions"><AppButton variant="quiet" size="sm" :disabled="streaming" @click="ask({ retryTurn: turn })"><AppIcon name="refresh" :size="14" />重试</AppButton></div>
              </div>
            </article>
          </template>
        </div>
      </div>
      <div v-if="unseenAnswer" class="chat__new-answer"><button type="button" @click="scrollToBottom()"><AppIcon name="moveDown" :size="14" />查看新回答</button></div>
      <footer class="chat__composer"><div class="chat__column">
        <form class="chat__composer-shell" @submit.prevent="ask">
          <label class="sr-only" for="question-input">输入你的问题</label>
          <textarea id="question-input" ref="inputEl" v-model="draft" maxlength="1000" rows="1" placeholder="输入问题" @keydown="onComposerKeydown"></textarea>
          <div class="chat__composer-bar">
            <!-- 旧版输出格式选择器，已从输入区移除；Excel/PDF 仍由回答操作按钮触发。
            <label class="sr-only" for="question-output-format">输出格式</label>
            <select id="question-output-format" v-model="selectedOutputFormat" class="chat__output-format" :disabled="streaming" aria-label="输出格式">
              <option v-for="mode in OFFICE_OUTPUT_MODES" :key="mode.value" :value="mode.value">{{ mode.label }}</option>
            </select>
            -->
            <span class="chat__composer-hint">Enter 发送 · Shift+Enter 换行</span>
            <span class="chat__composer-spacer"></span>
            <span v-if="draft.length >= 900" class="chat__character-count">{{ draft.length }}/1000</span>
            <AppButton v-if="streaming" class="chat__stop" variant="outline" size="sm" aria-label="停止回答" title="停止回答（Esc）" @click="stopStream"><AppIcon name="stop" :size="15" />停止</AppButton>
            <AppButton v-else class="chat__send" variant="primary" size="sm" type="submit" :disabled="!draft.trim() || deletingSessions.has(sessionId)" aria-label="发送问题"><AppIcon name="moveUp" :size="19" /></AppButton>
          </div>
        </form>
      </div></footer>
    </section>
  </div>
  </div>
</template>
<style scoped src="../styles/chat-modern.css"></style>

<style scoped>
.account-history-gate {padding:32px;display:grid;justify-content:start;gap:16px;}.account-history-warning {position:absolute;z-index:30;top:8px;left:24px;right:24px;padding:12px 16px;border:1px solid var(--brick-line);background:var(--surface);border-radius:8px;font-size:13px;}.account-history-warning button {margin-left:16px;text-decoration:underline;}
</style>

<style scoped>
.chat-view-root {height:100%;min-height:0;position:relative;}
.chat-view-root>.chat {height:100%;}
</style>
