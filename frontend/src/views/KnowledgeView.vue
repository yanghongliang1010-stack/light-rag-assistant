<!--
  QA Core 模块说明：frontend/src/views/KnowledgeView.vue
  模块职责：承载运营控制台的独立业务页面与用户操作流程。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
import {presentationState} from "../state/presentation-mode.js";
/** 授权知识库：一次发布多份资料形成新版本；版本记录只展示登记信息，不展示正文。 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";

import { api } from "../api/client.js";
import { appState, isSignedIn, openLogin } from "../state/app.js";
import { DOCUMENT_KINDS } from "../state/labels.js";
import { formatTime } from "../state/session.js";
import { knowledgeOverlapPercent, normalizeKnowledgeChunking } from "../state/knowledge-chunking.js";
import { filterKnowledgeDocuments, inspectKnowledgeDraft, knowledgeDocumentPayloads } from "../state/knowledge-publish.js";
import AppButton from "../components/ui/AppButton.vue";
import AppCard from "../components/ui/AppCard.vue";
import AppEmpty from "../components/ui/AppEmpty.vue";
import AppField from "../components/ui/AppField.vue";
import AppIcon from "../components/ui/AppIcon.vue";
import AppTag from "../components/ui/AppTag.vue";

const MAX_KNOWLEDGE_FILE_BYTES = 200000;
const DEFAULT_CHUNKING_CONFIG = Object.freeze({
  parent_chunk_size: 800,
  child_chunk_size: 160,
  child_chunk_overlap: 24,
});

const versionKey = ref("");
const chunkingConfig = ref({ ...DEFAULT_CHUNKING_CONFIG });
const documents = ref([emptyDocument()]);
const activeDocumentId = ref(documents.value[0].id);
const publishing = ref(false);
const publishMessage = ref("");
const publishError = ref("");
const publishAttempted = ref(false);
const serverIssues = ref([]);
const editorForm = ref(null);
const catalogQuery = ref("");
const baseVersion = ref(null);
const retainedIds = ref([]);
const cacheMaintenanceFailed = ref(false);
const cacheMaintenanceBusy = ref(false);
const cacheMaintenanceError = ref("");
const retainedDocuments = computed(() => (baseVersion.value?.documents || []).filter(item => retainedIds.value.includes(item.document_version_id)));

const versions = ref([]);
const versionsLoading = ref(false);
const versionsError = ref("");
const versionPage = ref(0);
const versionsHasNext = ref(false);
const versionQuery = ref("");
const readingDocumentIds = ref(new Set());
const overlapPercentage = computed(() => knowledgeOverlapPercent(chunkingConfig.value));
const draftInspection = computed(() => inspectKnowledgeDraft({ versionKey: versionKey.value, documents: documents.value, versions: versions.value, retainedDocuments: retainedDocuments.value }));
const visibleDocuments = computed(() => filterKnowledgeDocuments(documents.value, catalogQuery.value));
const publishIssues = computed(() => [...draftInspection.value.issues, ...serverIssues.value]);
const documentIssueCounts = computed(() => {
  const counts = new Map();
  for (const issue of draftInspection.value.issues) if (issue.documentId) counts.set(issue.documentId, (counts.get(issue.documentId) || 0) + 1);
  return counts;
});
let versionsPromise = null;
let disposed = false;

/** 拖动排序：按住手柄才能拖动，避免误触正文输入。 */
const dragIndex = ref(-1);
const dragOverIndex = ref(-1);

function emptyDocument() {
  return {
    id: crypto.randomUUID(),
    collapsed: false,
    source_name: "",
    document_kind: "POLICY",
    authorization_scope_ref: "",
    content_mode: "text",
    text: "",
    content_blocks: [],
  };
}

function emptyContentBlock(kind = "text") {
  return {
    id: crypto.randomUUID(),
    kind,
    title: "",
    text: "",
    asset_ref: "",
  };
}

function addContentBlock(document, kind = "text") {
  if (publishing.value || document.content_blocks.length >= 200) return;
  clearPublishResult();
  document.content_blocks.push(emptyContentBlock(kind));
}

function removeContentBlock(document, index) {
  if (publishing.value) return;
  clearPublishResult();
  document.content_blocks.splice(index, 1);
}

function normalizeChunkingConfig() {
  chunkingConfig.value = normalizeKnowledgeChunking(chunkingConfig.value);
}

function resetChunkingConfig() {
  chunkingConfig.value = { ...DEFAULT_CHUNKING_CONFIG };
}

const summary = computed(() => {
  if (versionsLoading.value) return "读取中…";
  return versions.value.length ? `${versions.value.length} 个版本` : "";
});

function addDocument() {
  if (publishing.value || documents.value.length >= 20) return;
  clearPublishResult();
  catalogQuery.value = "";
  const document = emptyDocument();
  documents.value = [...documents.value, document];
  activeDocumentId.value = document.id;
}

function removeDocument(index) {
  if (publishing.value) return;
  if (documents.value.length === 1 && !retainedDocuments.value.length) {
    publishError.value = "知识库版本至少需要保留一份资料。";
    return;
  }
  const remaining = documents.value.filter((_, position) => position !== index);
  if (documents.value[index]?.id === activeDocumentId.value) {
    activeDocumentId.value = remaining[Math.min(index, remaining.length - 1)]?.id || "";
  }
  documents.value = remaining;
  clearPublishResult();
  for (const id of readingDocumentIds.value) {
    if (!remaining.some(document => document.id === id)) invalidateFileRead({ id });
  }
}

function selectDocument(document) {
  activeDocumentId.value = document.id;
  document.collapsed = false;
}

/** 上下调序：父级版本内调整子资料的排列，发布时按当前顺序提交。 */
function moveDocument(index, delta) {
  if (publishing.value) return;
  const target = index + delta;
  if (target < 0 || target >= documents.value.length) return;
  const next = [...documents.value];
  const [moved] = next.splice(index, 1);
  next.splice(target, 0, moved);
  documents.value = next;
}

function clearPublishResult(event) {
  if (publishing.value) return;
  if (event?.target?.closest(".knowledge__search")) return;
  publishError.value = "";
  publishMessage.value = "";
  serverIssues.value = [];
}

function fieldError(document, field, block) {
  if (!publishAttempted.value) return "";
  return publishIssues.value.find(issue => issue.documentId === document?.id && issue.field === field && issue.blockId === block?.id)?.message || "";
}

/** A failed validation returns to the correct document, expands it and focuses its editor. */
async function focusIssue(issue) {
  if (!issue || publishing.value) return;
  if (issue.documentId) {
    const target = documents.value.find(document => document.id === issue.documentId);
    if (!target) return;
    catalogQuery.value = "";
    selectDocument(target);
  }
  await nextTick();
  const scope = issue.documentId
    ? [...editorForm.value?.querySelectorAll("[data-document-id]") || []].find(element => element.dataset.documentId === issue.documentId)
    : editorForm.value;
  const blockScope = issue.blockId
    ? [...scope?.querySelectorAll("[data-block-id]") || []].find(element => element.dataset.blockId === issue.blockId)
    : scope;
  const field = blockScope?.querySelector(`[data-knowledge-field="${issue.field}"]`);
  const control = field?.querySelector("input, textarea, select, button") || field;
  control?.focus();
  (control || scope)?.scrollIntoView({ block: "nearest" });
}

function onDragStart(index, event) {
  dragIndex.value = index;
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer?.setData("text/plain", String(index));
}

function onDragOver(index) {
  if (dragIndex.value === -1) return;
  dragOverIndex.value = index;
}

function onDrop(index) {
  const from = dragIndex.value;
  dragIndex.value = -1;
  dragOverIndex.value = -1;
  if (publishing.value || from < 0 || from >= documents.value.length || index < 0 || index >= documents.value.length || from === index) return;
  const next = [...documents.value];
  const [moved] = next.splice(from, 1);
  next.splice(index, 0, moved);
  documents.value = next;
}

function onDragEnd() {
  dragIndex.value = -1;
  dragOverIndex.value = -1;
}

function documentSummary(document) {
  const name = document.source_name.trim() || "未命名资料";
  if (document.content_mode === "blocks") {
    return document.content_blocks.length ? `${name} · ${document.content_blocks.length} 个内容块` : name;
  }
  const body = document.text.trim();
  return body ? `${name} · ${body.length} 字` : name;
}

const fileReadSequence = new Map();
function invalidateFileRead(document) {
  fileReadSequence.set(document.id, (fileReadSequence.get(document.id) || 0) + 1);
  readingDocumentIds.value = new Set([...readingDocumentIds.value].filter(id => id !== document.id));
}

function onFileSelected(index, file, error) {
  const document = documents.value[index];
  if (!document || publishing.value) return;
  if (error || file) invalidateFileRead(document);
  if (error) {
    publishError.value = error;
    return;
  }
  if (!file) return;
  const officeFile = /\.(pdf|docx|xlsx)$/i.test(file.name);
  if (!officeFile && !file.name.toLowerCase().endsWith(".txt")) {
    publishError.value = "请选择 TXT、PDF、DOCX 或 XLSX 文件。";
    return;
  }
  if (file.size > (officeFile ? 2000000 : MAX_KNOWLEDGE_FILE_BYTES)) {
    publishError.value = officeFile ? "资料文件超过 2 MB，请拆分后载入。" : "TXT 文件超过 200,000 字节，请拆分后载入。";
    return;
  }
  const sequence = (fileReadSequence.get(document.id) || 0) + 1;
  const epoch = appState.authEpoch;
  fileReadSequence.set(document.id, sequence);
  readingDocumentIds.value = new Set([...readingDocumentIds.value, document.id]);
  (officeFile ? api.previewKnowledgeFile(file).then(body => body.text) : file.text())
    .then((text) => {
      if (!text.trim()) throw new Error("资料文件为空，请选择包含内容的文件。");
      if (disposed || epoch !== appState.authEpoch || fileReadSequence.get(document.id) !== sequence || !documents.value.includes(document)) return;
      document.text = text;
      clearPublishResult();
      publishMessage.value = "资料已载入。";
    })
    .catch((failure) => {
      if (!disposed && epoch === appState.authEpoch && fileReadSequence.get(document.id) === sequence && documents.value.includes(document)) publishError.value = failure.message || "文件读取失败。请选择文件重新载入。";
    }).finally(() => {
      if (fileReadSequence.get(document.id) === sequence) readingDocumentIds.value = new Set([...readingDocumentIds.value].filter(id => id !== document.id));
    });
}

async function publish() {
  if (publishing.value || readingDocumentIds.value.size) return;
  publishError.value = "";
  publishMessage.value = "";
  serverIssues.value = [];
  publishAttempted.value = true;
  if (!isSignedIn.value) {
    openLogin("请先登录管理员账号，再发布知识库。");
    return;
  }
  const key = versionKey.value.trim();
  const epoch = appState.authEpoch;
  normalizeChunkingConfig();
  const config = { ...chunkingConfig.value };
  if (draftInspection.value.issues.length) {
    publishError.value = `发布前需修改 ${draftInspection.value.issues.length} 项。`;
    await focusIssue(draftInspection.value.issues[0]);
    return;
  }
  const payloadDocuments = knowledgeDocumentPayloads(documents.value);

  publishing.value = true;
  try {
    const duplicateCheck = payloadDocuments.length ? await api.checkKnowledgeDuplicates({ documents: payloadDocuments }) : { duplicate_source_names: [] };
    if (disposed || epoch !== appState.authEpoch) return;
    if (duplicateCheck.duplicate_source_names?.length) {
      const duplicateNames = new Set(duplicateCheck.duplicate_source_names);
      serverIssues.value = documents.value.filter(document => duplicateNames.has(document.source_name.trim())).map(document => ({
        documentId: document.id,
        documentLabel: document.source_name.trim(),
        field: document.content_mode === "blocks" ? "content_blocks" : "text",
        message: "资料内容已存在，更换内容后发布。",
      }));
      publishError.value = "资料内容重复，请修改下方列出的资料。";
      return;
    }
    publishMessage.value = "正在发布知识库版本…";
    const body = await api.publishKnowledge({
      version_key: key,
      documents: payloadDocuments,
      ...(baseVersion.value ? {base_version_id: baseVersion.value.knowledge_base_version_id, retained_document_version_ids: [...retainedIds.value]} : {}),
      chunking_config: config,
    });
    if (disposed || epoch !== appState.authEpoch) return;
    publishMessage.value = `已发布 ${body.version_key}，包含 ${body.document_count} 份资料。`;
    cacheMaintenanceFailed.value = body.cache_cleanup_state === "best_effort_failed";
    cacheMaintenanceError.value = "";
    documents.value = documents.value.map((document) => ({
      ...document,
      text: "",
      content_blocks: [],
    }));
    versionKey.value = "";
    publishAttempted.value = false;
    versionPage.value = 0;
    versionQuery.value = "";
    await refreshVersions({ afterPending: true });
    await reloadBase();
  } catch (failure) {
    if (disposed || epoch !== appState.authEpoch) return;
    publishError.value = failure.message || "知识库发布失败。请重新发布。";
    publishMessage.value = "";
  } finally {
    publishing.value = false;
  }
}

async function reloadBase() {
  const epoch = appState.authEpoch;
  try {
    const body = await api.knowledgeBases(1, {current_only: true});
    if (disposed || epoch !== appState.authEpoch) return;
    baseVersion.value = body.find(item => item.visibility_state === "published" && !item.retired_at) || null;
    if(presentationState.enabled && baseVersion.value && documents.value.every(item=>!item.text && !item.source_name)) {
      documents.value=baseVersion.value.documents.map(item=>({...emptyDocument(),...item,content_mode:'text'}));
      activeDocumentId.value=documents.value[0]?.id||'';versionKey.value=baseVersion.value.version_key+'-草稿';
    }
    retainedIds.value = (baseVersion.value?.documents || []).filter(item => item.reusable !== false).map(item => item.document_version_id).filter(Boolean);
  } catch (failure) {
    if (!disposed && epoch === appState.authEpoch) versionsError.value = failure.message || "当前资料读取失败。";
  }
}

async function changeVersionPage(direction = 0) {
  if (versionsLoading.value) return;
  versionPage.value = Math.max(0, versionPage.value + direction);
  await refreshVersions();
}

async function retryCacheMaintenance() {
  if (cacheMaintenanceBusy.value) return;
  cacheMaintenanceBusy.value = true;
  cacheMaintenanceError.value = "";
  const epoch = appState.authEpoch;
  try {
    const result = await api.retryKnowledgeCache();
    if (disposed || epoch !== appState.authEpoch) return;
    if (result?.cache_cleanup_state !== "completed") throw new Error("缓存维护结果未确认，请重试。");
    cacheMaintenanceFailed.value = false;
  } catch (failure) {
    if (!disposed && epoch === appState.authEpoch) cacheMaintenanceError.value = failure.message || "缓存维护失败，请重试。";
  } finally {
    if (!disposed && epoch === appState.authEpoch) cacheMaintenanceBusy.value = false;
  }
}

function refreshVersions({ afterPending = false } = {}) {
  if (disposed) return Promise.resolve();
  if (versionsPromise) return afterPending ? versionsPromise.then(() => refreshVersions()) : versionsPromise;
  versionsPromise = loadVersions().finally(() => { versionsPromise = null; });
  return versionsPromise;
}

async function loadVersions() {
  if (!isSignedIn.value) {
    openLogin("请先登录管理员账号，再查看知识库版本。");
    return;
  }
  versionsLoading.value = true;
  const epoch = appState.authEpoch;
  versionsError.value = "";
  try {
    const body = await api.knowledgeBases(21, {offset: versionPage.value * 20, query: versionQuery.value.trim()});
    if (disposed || epoch !== appState.authEpoch) return;
    versionsHasNext.value = body.length > 20;
    versions.value = body.slice(0, 20);
    if (!baseVersion.value) await reloadBase();
  } catch (failure) {
    if (disposed || epoch !== appState.authEpoch) return;
    versionsError.value = failure.message;
  } finally {
    versionsLoading.value = false;
  }
}

function versionState(version) {
  return version.visibility_state === "published" && !version.retired_at ? "当前使用中" : "历史版本";
}

onMounted(() => {
  if (isSignedIn.value) refreshVersions();
});
onBeforeUnmount(() => { disposed = true; fileReadSequence.clear(); });

defineExpose({ refreshVersions });
</script>

<template>
 <div class="view-root knowledge-page">
   <form ref="editorForm" class="knowledge__form" @submit.prevent="publish" @input="clearPublishResult" @change="clearPublishResult">
     <div class="knowledge__workspace knowledge__workspace--rebuild">
       <AppCard class="knowledge__editor" title="知识资料">
         <!-- 原搜索/添加工具栏在资料列表上方单独占一行；现在放入卡片页头。 -->
         <template #actions><div class="knowledge__catalog-toolbar"><label class="knowledge__search" for="knowledge-catalog-query"><AppIcon name="search" :size="14" /><span class="sr-only">搜索资料</span><input id="knowledge-catalog-query" v-model="catalogQuery" type="search" placeholder="搜索资料名称或授权编号" /></label><AppButton variant="outline" size="sm" :disabled="publishing || documents.length >= 20" @click="addDocument"><AppIcon name="plus" :size="14" />添加资料</AppButton></div></template>
         <div v-if="baseVersion" class="knowledge__retained">
           <strong>保留当前资料 · {{ baseVersion.version_key }}</strong>
           <p class="helper-text">勾选的资料继续使用；替换同名资料前取消勾选。<button type="button" :disabled="publishing" @click="reloadBase">载入最新版本</button></p>
           <label v-for="item in baseVersion.documents" :key="item.document_version_id"><input v-model="retainedIds" type="checkbox" :value="item.document_version_id" :disabled="publishing || !item.document_version_id || item.reusable === false" />{{ item.source_name }}<small v-if="item.reusable === false">已失效，发布时不保留</small></label>
         </div>
<div class="knowledge__catalog" data-knowledge-field="documents" :inert="publishing || undefined">
<!-- 原工具栏位置已合并到卡片页头。 -->
 <div class="knowledge__catalog-list" aria-label="待发布资料">
 <button v-for="{document,index} in visibleDocuments" :key="document.id" class="knowledge__catalog-item" :class="{'is-active':activeDocumentId===document.id, 'is-drag-target':dragOverIndex===index && dragIndex!==index}" type="button" :aria-pressed="activeDocumentId === document.id" :draggable="documents.length > 1" title="选择资料；拖动可调整顺序" @click="selectDocument(document)" @dragstart="onDragStart(index, $event)" @dragover.prevent="onDragOver(index)" @drop.prevent.stop="onDrop(index)" @dragend="onDragEnd"><AppIcon :name="documentIssueCounts.has(document.id) ? 'book' : 'check'" :size="15" /><span>{{ document.source_name || `资料 ${index+1}` }}</span><small>{{ documentIssueCounts.has(document.id) ? `缺 ${documentIssueCounts.get(document.id)} 项` : '已填写' }}</small></button>
 </div><p v-if="!visibleDocuments.length" class="helper-text knowledge__catalog-empty" role="status">{{ documents.length ? '没有匹配的资料。清除关键词后查看全部。' : '本次未新增资料，发布将使用上方保留资料。' }}</p>
</div><!-- 原资料区只使用 inert，表单控件没有原生 disabled。发布期间也禁用字段，完成后恢复编辑。 -->
<section class="knowledge__document-panel" :inert="publishing || undefined">            <fieldset
            v-for="(document, index) in documents"
            v-show="activeDocumentId === document.id"
            :key="document.id"
            :data-document-id="document.id"
            class="doc"
            :disabled="publishing"
            :class="{ 'is-collapsed': document.collapsed, 'is-dragging': dragIndex === index, 'is-drag-target': dragOverIndex === index && dragIndex !== index }"
            :draggable="dragIndex === index"
            @dragstart="onDragStart(index, $event)"
            @dragover.prevent="onDragOver(index)"
            @drop.prevent="onDrop(index)"
            @dragend="onDragEnd"
          >
            <legend>
              <button
                class="doc__toggle"
                type="button"
                :aria-expanded="!document.collapsed"
                :title="document.collapsed ? '展开这份资料' : '收起这份资料'"
                @click="document.collapsed = !document.collapsed"
              >
                <AppIcon :name="document.collapsed ? 'chevronRight' : 'chevronDown'" :size="14" />
              </button>
              <span class="doc__identity">资料 {{ index + 1 }}</span>
              <span v-if="document.collapsed" class="doc__summary">{{ documentSummary(document) }}</span>
              <span class="doc__legend-actions">
                <button
                  class="doc__handle"
                  type="button"
                  title="按住拖动可调整顺序"
                  aria-label="拖动调整顺序"
                  @mousedown="dragIndex = index"
                  @mouseup="dragIndex = -1"
                >
                  <AppIcon name="grip" :size="14" />
                </button>
                <button
                  class="doc__move"
                  type="button"
                  title="上移一位（父级版本内的顺序）"
                  aria-label="上移"
                  :disabled="index === 0"
                  @click="moveDocument(index, -1)"
                >
                  <AppIcon name="moveUp" :size="14" />
                </button>
                <button
                  class="doc__move"
                  type="button"
                  title="下移一位（父级版本内的顺序）"
                  aria-label="下移"
                  :disabled="index === documents.length - 1"
                  @click="moveDocument(index, 1)"
                >
                  <AppIcon name="moveDown" :size="14" />
                </button>
                <AppButton v-if="documents.length > 1 || retainedDocuments.length" variant="quiet" size="sm" @click="removeDocument(index)">
                  移除
                </AppButton>
              </span>
            </legend>
            <div v-show="!document.collapsed" class="doc__body">
            <div class="doc__grid">
              <AppField data-knowledge-field="source_name" label="资料名称" required :error="fieldError(document, 'source_name')">
                <template #default="{ id, invalid, 'described-by': describedBy }">
                  <input
                    :id="id"
                    v-model="document.source_name"
                    :aria-invalid="invalid || undefined" :aria-describedby="describedBy"
                    maxlength="256"
                    autocomplete="off"
                    placeholder="例如：售后服务规则"
                  />
                </template>
              </AppField>
              <AppField data-knowledge-field="document_kind" label="资料类型" required :error="fieldError(document, 'document_kind')">
                <template #default="{ id, invalid, 'described-by': describedBy }">
                  <select :id="id" v-model="document.document_kind" :aria-invalid="invalid || undefined" :aria-describedby="describedBy">
                    <option v-for="kind in DOCUMENT_KINDS" :key="kind.value" :value="kind.value">
                      {{ kind.label }}
                    </option>
                  </select>
                </template>
              </AppField>
              <AppField data-knowledge-field="content_mode" label="内容格式" required :error="fieldError(document, 'content_mode')">
                <template #default="{ id, invalid, 'described-by': describedBy }">
                  <select :id="id" v-model="document.content_mode" :aria-invalid="invalid || undefined" :aria-describedby="describedBy" @change="invalidateFileRead(document)">
                    <option value="text">纯文本</option>
                    <option value="blocks">内容块（文本、表格、图片说明）</option>
                  </select>
                </template>
              </AppField>
              <AppField data-knowledge-field="authorization_scope_ref" label="授权登记编号" required :error="fieldError(document, 'authorization_scope_ref')">
                <template #default="{ id, invalid, 'described-by': describedBy }">
                  <input
                    :id="id"
                    v-model="document.authorization_scope_ref"
                    :aria-invalid="invalid || undefined" :aria-describedby="describedBy"
                    maxlength="128"
                    autocomplete="off"
                    placeholder="operations-local-use-v1"
                  />
                </template>
              </AppField>
            </div>
            <div v-if="document.content_mode === 'text'" class="doc__file">
              <label class="doc__file-label">
                <span>载入资料文件</span>
                <input
                  class="sr-only"
                  type="file"
                  accept=".txt,.pdf,.docx,.xlsx"
                  @change="onFileSelected(index, $event.target.files?.[0], ''); $event.target.value = ''"
                />
              </label>
              <span v-if="readingDocumentIds.has(document.id)" class="helper-text" role="status">正在载入文件…</span>
            </div>
            <AppField
              v-if="document.content_mode === 'text'"
              data-knowledge-field="text"
              label="资料内容"
              required
              :error="fieldError(document, 'text')"
              hint="粘贴最多 200,000 字符；TXT 最多 200,000 字节；PDF、DOCX、XLSX 最多 2 MB，载入后检查正文再发布。"
            >
              <template #default="{ id, invalid, 'described-by': describedBy }">
                <textarea
                  :id="id"
                  v-model="document.text"
                  :aria-invalid="invalid || undefined" :aria-describedby="describedBy"
                  @input="invalidateFileRead(document)"
                  maxlength="200000"
                  rows="5"
                  placeholder="粘贴资料正文…"
                ></textarea>
              </template>
            </AppField>
            <div v-else class="doc__blocks" data-knowledge-field="content_blocks" tabindex="-1">
              <p v-if="fieldError(document, 'content_blocks')" class="form-note form-note--error" role="alert">{{ fieldError(document, 'content_blocks') }}</p>
              <p class="helper-text">
                表格使用文本；图片填写授权说明与素材引用，不上传图片文件。
              </p>
              <fieldset v-for="(block, blockIndex) in document.content_blocks" :key="block.id" :data-block-id="block.id" class="doc__block">
                <legend>内容块 {{ blockIndex + 1 }}</legend>
                <div class="doc__grid">
                  <AppField data-knowledge-field="kind" label="类型" required :error="fieldError(document, 'kind', block)">
                    <template #default="{ id, invalid, 'described-by': describedBy }">
                      <select :id="id" v-model="block.kind" :aria-invalid="invalid || undefined" :aria-describedby="describedBy">
                        <option value="text">文本</option>
                        <option value="table">表格文本</option>
                        <option value="image">图片说明</option>
                      </select>
                    </template>
                  </AppField>
                  <AppField data-knowledge-field="title" label="标题（可选）" :error="fieldError(document, 'title', block)">
                    <template #default="{ id, invalid, 'described-by': describedBy }">
                      <input :id="id" v-model="block.title" maxlength="256" placeholder="例如：发货时效表" :aria-invalid="invalid || undefined" :aria-describedby="describedBy" />
                    </template>
                  </AppField>
                  <AppField v-if="block.kind === 'image' || block.asset_ref" data-knowledge-field="asset_ref" label="受控素材引用" :required="block.kind === 'image'" :error="fieldError(document, 'asset_ref', block)">
                    <template #default="{ id, invalid, 'described-by': describedBy }">
                      <input :id="id" v-model="block.asset_ref" maxlength="128" placeholder="media-..." :aria-invalid="invalid || undefined" :aria-describedby="describedBy" />
                    </template>
                  </AppField>
                </div>
                <AppField data-knowledge-field="text" :label="block.kind === 'image' ? '图片说明' : '内容文本'" required :error="fieldError(document, 'text', block)">
                  <template #default="{ id, invalid, 'described-by': describedBy }">
                    <textarea :id="id" v-model="block.text" maxlength="200000" rows="3" :aria-invalid="invalid || undefined" :aria-describedby="describedBy"></textarea>
                  </template>
                </AppField>
                <AppButton variant="quiet" size="sm" @click="removeContentBlock(document, blockIndex)">移除此块</AppButton>
              </fieldset>
              <div class="knowledge__actions">
                <AppButton variant="outline" size="sm" :disabled="document.content_blocks.length >= 200" @click="addContentBlock(document, 'text')">添加文本块</AppButton>
                <AppButton variant="outline" size="sm" :disabled="document.content_blocks.length >= 200" @click="addContentBlock(document, 'table')">添加表格块</AppButton>
                <AppButton variant="outline" size="sm" :disabled="document.content_blocks.length >= 200" @click="addContentBlock(document, 'image')">添加图片说明块</AppButton>
              </div>
              <p v-if="document.content_blocks.length >= 200" class="helper-text">已达到 200 个内容块上限，移除内容块后继续添加。</p>
            </div>
            </div>
            </fieldset>

            <details class="chunking-config">
              <!-- 原摘要：<summary>切分设置</summary> -->
              <summary><span>切分设置</span><small>{{chunkingConfig.parent_chunk_size}} / {{chunkingConfig.child_chunk_size}} / {{chunkingConfig.child_chunk_overlap}} 字</small></summary>
              <div class="chunking-config__identity">
                <div>
                  <span>应用于本次版本的全部资料</span>
                </div>
                <AppButton class="chunking-config__reset" variant="quiet" size="sm" type="button" @click="resetChunkingConfig">
                  恢复推荐值
                </AppButton>
              </div>
            <div class="chunking-config__controls">
              <label class="chunking-config__field" for="chunking-parent-size">
                <span>文档切分大小 <small>回答上下文</small></span>
                <div class="chunking-config__control">
                  <input
                    id="chunking-parent-size"
                    v-model.number="chunkingConfig.parent_chunk_size"
                    type="range"
                    min="200"
                    max="4000"
                    step="50"
                    aria-label="文档切分大小滑杆"
                    @change="normalizeChunkingConfig"
                  />
                  <input
                    v-model.number="chunkingConfig.parent_chunk_size"
                    class="chunking-config__number"
                    type="number"
                    min="200"
                    max="4000"
                    step="10"
                    inputmode="numeric"
                    aria-label="文档切分大小"
                    @change="normalizeChunkingConfig"
                  />
                  <em>字</em>
                </div>
              </label>
              <!-- 原检索片段字段没有按需解释；校验与绑定保持。 -->
              <AppField v-explain="'资料检索时用于匹配问题的小段文字；命中后再取完整上下文。'" class="chunking-config__child" label="检索片段大小" hint="80–1000 字，不超过文档大小。">
                <template #default="{id,'described-by':describedBy}"><input :id="id" v-model.number="chunkingConfig.child_chunk_size" type="number" min="80" :max="Math.min(1000,chunkingConfig.parent_chunk_size)" :aria-describedby="describedBy" @change="normalizeChunkingConfig" /></template>
              </AppField>
              <label class="chunking-config__field" for="chunking-child-overlap">
                <span>文档衔接 <small>占检索片段 {{ overlapPercentage }}%</small></span>
                <div class="chunking-config__control">
                  <input
                    id="chunking-child-overlap"
                    v-model.number="chunkingConfig.child_chunk_overlap"
                    type="range"
                    min="0"
                    :max="chunkingConfig.child_chunk_size - 1"
                    step="1"
                    aria-label="文档衔接滑杆"
                    @change="normalizeChunkingConfig"
                  />
                  <input
                    v-model.number="chunkingConfig.child_chunk_overlap"
                    class="chunking-config__number"
                    type="number"
                    min="0"
                    :max="chunkingConfig.child_chunk_size - 1"
                    step="1"
                    inputmode="numeric"
                    aria-label="文档衔接"
                    @change="normalizeChunkingConfig"
                  />
                  <em>字</em>
                  <output class="chunking-config__percent" for="chunking-child-overlap" aria-live="polite">
                    {{ overlapPercentage }}%
                  </output>
                </div>
              </label>
            </div>
<!-- 原检索片段控件单独占满一行；移入同组的第二列。 -->
            <p class="chunking-config__note">
              修改只影响本次发布。
            </p>
            </details>
</section>
       </AppCard>
       <AppCard class="knowledge__versions" title="发布与版本">
         <template #actions><AppButton variant="quiet" size="sm" :busy="versionsLoading" @click="refreshVersions">刷新</AppButton></template>
              <AppField
                class="knowledge__version-field"
                data-knowledge-field="version_key"
                label="知识库版本"
                required
                :error="fieldError(undefined, 'version_key')"
                hint="3–128 位小写字母、数字或 ._-；版本名不能重复。"
              >
                <template #default="{ id, invalid, 'described-by': describedBy }">
                  <input :id="id" :disabled="publishing" v-model="versionKey" maxlength="128" autocomplete="off" placeholder="例如 kb-operations-v4" :aria-invalid="invalid || undefined" :aria-describedby="describedBy" />
                </template>
              </AppField>

              <div class="knowledge__readiness" role="status"><strong>保留 {{ retainedDocuments.length }} 份 · 新资料 {{ draftInspection.filledDocumentCount }}/{{ documents.length }} 份</strong><p>{{ readingDocumentIds.size ? `正在载入 ${readingDocumentIds.size} 份资料…` : '提交后检查授权与重复内容。' }}</p></div>

              <div class="knowledge__release-actions">
                <AppButton variant="primary" type="submit" block :busy="publishing" :disabled="readingDocumentIds.size > 0">发布知识库版本</AppButton>
                <span v-if="publishError" class="form-note form-note--error" role="alert">{{ publishError }}</span>
                <span v-else-if="publishMessage" class="form-note form-note--ok">{{ publishMessage }}</span>
                <div v-if="cacheMaintenanceFailed" role="alert" class="knowledge__cache-error"><p>资料已发布，缓存维护失败。重试维护即可，无需重新发布。</p><AppButton variant="outline" size="sm" :busy="cacheMaintenanceBusy" @click="retryCacheMaintenance">重试缓存维护</AppButton><p v-if="cacheMaintenanceError">{{ cacheMaintenanceError }}</p></div>
                <ul v-if="publishAttempted && publishIssues.length" class="knowledge__issues" aria-label="发布前需修改的字段"><li v-for="(issue,index) in publishIssues" :key="`${issue.documentId || 'version'}-${issue.blockId || ''}-${issue.field}-${index}`"><button class="knowledge__issue-link" type="button" :disabled="publishing" @click="focusIssue(issue)"><strong v-if="issue.documentLabel">{{ issue.documentLabel }}</strong><span>{{ issue.message }}</span></button></li></ul>
              </div>

              <div class="knowledge__version-search">
                <label><span class="sr-only">查找知识版本</span><input v-model="versionQuery" type="search" maxlength="128" placeholder="查找版本" @keydown.enter.prevent="versionPage = 0; changeVersionPage()" /></label>
                <AppButton variant="quiet" size="sm" :disabled="versionsLoading" @click="versionPage = 0; changeVersionPage()">查找版本</AppButton>
              </div><div class="knowledge__history-head">
                <p>已发布记录 · 第 {{ versionPage + 1 }} 页</p>
                <span class="helper-text knowledge__summary" role="status">{{ summary }}</span>
              </div>

              <div v-if="versions.length" class="versions">
                <p v-if="versionsError" class="form-note form-note--error" role="alert">刷新失败：{{ versionsError }}。当前显示上次记录。</p>
                <article v-for="version in versions" :key="version.version_key" class="version">
                  <header class="version__head">
                    <strong class="version__key">{{ version.version_key }}</strong>
                    <AppTag :tone="versionState(version) === '当前使用中' ? 'olive' : 'outline'">
                      {{ versionState(version) }}
                    </AppTag>
                  </header>
                  <p class="helper-text">
                    发布：{{ formatTime(version.published_at) }} · 资料 {{ version.documents?.length || 0 }} 份
                  </p>
                  <details class="version__details"><summary>资料与切分详情</summary><p v-if="version.chunking_config" class="helper-text">
                    切分：父块 {{ version.chunking_config.parent_chunk_size }} 字 · 子块 {{ version.chunking_config.child_chunk_size }} 字 · 衔接 {{ version.chunking_config.child_chunk_overlap }} 字
                  </p>
                  <ul v-if="version.documents?.length" class="version__docs">
                    <li v-for="document in version.documents" :key="document.source_name">
                      <strong>{{ document.source_name }}</strong>
                      <span>{{ document.document_kind }} · 授权：{{ document.authorization_scope_ref }}</span>
                    </li>
                  </ul>
                  </details>
                </article>
              </div>

              <AppEmpty
                v-else-if="!versionsLoading"
                icon="book"
                :tone="versionsError ? 'error' : 'quiet'"
                :title="versionsError ? '版本读取失败' : '暂无知识库版本'"
                :description="versionsError || '发布后查看版本记录。'"
              />
              <div class="knowledge__paging"><AppButton variant="outline" size="sm" :disabled="versionsLoading || versionPage === 0" @click="changeVersionPage(-1)">上一页</AppButton><AppButton variant="outline" size="sm" :disabled="versionsLoading || !versionsHasNext" @click="changeVersionPage(1)">下一页</AppButton></div>
</AppCard>
     </div>
   </form>
 </div>
</template>
 <style scoped>
.knowledge__retained { display: grid; gap: 10px; padding: 0 0 18px; border-bottom: 1px solid var(--line-soft); margin-bottom: 18px; }
.knowledge__retained label { display: flex; gap: 8px; align-items: center; }
.knowledge__retained button { color: var(--seal); text-decoration: underline; margin-left: 10px; }
.knowledge__cache-error { display: grid; gap: 8px; color: var(--brick); }
.knowledge__paging { display: flex; gap: 8px; margin-top: 12px; }
.knowledge__version-search { display: flex; align-items: center; gap: 8px; margin: 16px 0; }
.knowledge__version-search label { flex: 1; min-width: 0; }
.knowledge__version-search input { width: 100%; min-width: 0; border: 1px solid var(--line); border-radius: var(--radius); padding: 8px; background: var(--surface); color: var(--ink); font: inherit; }
/* 原布局：.knowledge__workspace { display: grid; grid-template-columns: minmax(0,1fr) 310px; gap: 22px; align-items: start; } */
/* 原布局：.knowledge__catalog { display: grid; gap: 12px; padding-bottom: 18px; border-bottom: 1px solid var(--line-soft); margin-bottom: 20px; min-width: 0; } */
.knowledge__catalog-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.knowledge__search { display: flex; align-items: center; gap: 8px; min-width: 0; flex: 1; max-width: 350px; border: 1px solid var(--line); border-radius: 7px; padding: 0 10px; color: var(--ink-muted); }
.knowledge__search input { min-width: 0; width: 100%; height: 36px; padding: 8px 0; border: 0; outline: 0; background: transparent; color: var(--ink); font-size: var(--text-sm); }
.knowledge__search:focus-within { border-color: var(--seal); box-shadow: var(--focus-ring); }
.knowledge__catalog-list { display: flex; flex-wrap: wrap; gap: 7px; min-width: 0; max-height: 160px; overflow: auto; }
.knowledge__catalog-item { display: flex; align-items: center; gap: 7px; max-width: 250px; min-height: 36px; padding: 8px 10px; border: 1px solid var(--line); border-radius: 7px; font-size: 12px; }
.knowledge__catalog-item span { white-space: nowrap; text-overflow: ellipsis; overflow: hidden; }
.knowledge__catalog-item svg,.knowledge__catalog-item small { flex-shrink: 0; }
.knowledge__catalog-item small { color: var(--ink-muted); font-size: var(--text-xs); }
.knowledge__catalog-item:focus-visible { outline: 2px solid var(--seal); outline-offset: 2px; }
.knowledge__catalog-item.is-drag-target { border-color: var(--seal); background: var(--seal-wash); }
.knowledge__catalog-empty { margin: 0; }
.knowledge__catalog-item.is-active { background: var(--seal-wash); border-color: var(--seal-line); color: var(--seal-deep); }
/* 原布局：.knowledge__document-panel { display: grid; gap: 24px; } */
.doc { min-width: 0; padding: 0; margin: 0; border: 0; }
/* 原布局：.doc > legend { width: 100%; display: flex; align-items: center; gap: 8px; padding: 0 0 16px; font-size: 12px; } */
.doc__identity { font-weight: 650; }
.doc__summary { min-width: 0; overflow-wrap: anywhere; color: var(--ink-muted); }
.doc__legend-actions { display: flex; align-items: center; gap: 4px; margin-left: auto; flex-shrink: 0; }
.doc__toggle,.doc__handle,.doc__move { display: grid; place-items: center; width: 28px; height: 30px; border-radius: 5px; }
.doc__toggle:hover,.doc__handle:hover,.doc__move:hover { background: var(--surface-hover); }
.doc.is-dragging { opacity: .6; }.doc.is-drag-target { outline: 2px dashed var(--seal); }
/* 原布局：.doc__body { display: grid; gap: 18px; } */
/* 原布局：.doc__grid { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 16px; } */
/* 原布局：.doc__file { display: grid; gap: 7px; padding: 12px; background: var(--paper); border: 1px dashed var(--line-strong); border-radius: 8px; } */
.doc__file-label { display: inline-flex; align-items: center; width: fit-content; padding: 7px 12px; border: 1px solid var(--line); border-radius: 6px; background: var(--surface); cursor: pointer; font-size: 12px; }
.doc__file-label:hover { border-color: var(--seal-line); }
.doc__file-label:focus-within { outline: 2px solid var(--seal); outline-offset: 3px; }
.doc__blocks { display: grid; gap: 16px; }
.doc__block { display: grid; gap: 14px; border: 1px solid var(--line); padding: 16px; margin: 0; min-width: 0; border-radius: 8px; }
.doc__block legend { font-size: 12px; padding: 0 6px; }
.knowledge__actions { display: flex; flex-wrap: wrap; gap: 8px; }
/* 原布局：.chunking-config { border-top: 1px solid var(--line-soft); padding-top: 20px; } */
.chunking-config > summary,.version__details > summary { cursor: pointer; color: var(--ink-soft); font-size: var(--text-sm); }
/* 原布局：.chunking-config[open] > summary { margin-bottom: 18px; } */
/* 原布局：.chunking-config__controls { margin-bottom: 16px; } */
.knowledge__readiness { display: grid; gap: 6px; margin: 16px 0; font-size: var(--text-sm); color: var(--ink-soft); }
.knowledge__readiness p { margin: 0; color: var(--ink-muted); }
.knowledge__issues { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }
.knowledge__issue-link { display: grid; gap: 3px; width: 100%; padding: 0; text-align: left; font-size: var(--text-sm); color: var(--brick); overflow-wrap: anywhere; }
.knowledge__issue-link span { text-decoration: underline; text-underline-offset: 3px; }
.knowledge__issue-link:focus-visible { outline: 2px solid var(--seal); outline-offset: 3px; }
.version__details[open] > summary { margin-bottom: 8px; }
/* 原布局：.chunking-config__identity { display: flex; justify-content: space-between; gap: 12px; align-items: center; margin-bottom: 16px; } */
.chunking-config__identity span,.chunking-config__note { display: block; color: var(--ink-muted); font-size: 11px; margin-top: 5px; }
/* 原布局：.chunking-config__controls { display: grid; gap: 16px; } */
/* 原布局：.chunking-config__field > span { display: flex; flex-wrap: wrap; gap: 12px; font-size: 12px; font-weight: 600; } */
.chunking-config__field small { color: var(--ink-muted); font-weight: 400; }
/* 原布局：.chunking-config__control { display: flex; align-items: center; gap: 10px; margin-top: 8px; } */
.chunking-config__control input[type=range] { flex: 1; min-width: 0; accent-color: var(--seal); }
/* 原布局：.chunking-config__number { width: 70px; padding: 7px; border: 1px solid var(--line); border-radius: 6px; background: var(--surface); } */
.chunking-config__control em,.chunking-config__percent { color: var(--ink-muted); font-size: 11px; font-style: normal; }
.knowledge__release-actions { display: grid; gap: 12px; }
.form-note { font-size: 12px; overflow-wrap: anywhere; }.form-note--error { color: var(--brick); }.form-note--ok { color: var(--olive); }
.knowledge__history-head { padding-top: 22px; margin-top: 22px; border-top: 1px solid var(--line-soft); }
.knowledge__history-head > p { font-size: 13px; font-weight: 650; margin-bottom: 4px; }
.versions { display: grid; gap: 12px; margin-top: 18px; }
.version { padding: 12px; border: 1px solid var(--line-soft); border-radius: 8px; overflow-wrap: anywhere; }
.version__head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 8px; }.version__key { font-size: 12px; }
.version__docs { display: grid; gap: 6px; margin-top: 8px; }.version__docs li { display: grid; gap: 3px; font-size: 11px; }.version__docs span { color: var(--ink-muted); }
@media(max-width:1280px) { .knowledge__workspace { grid-template-columns: minmax(0,1fr); } }

/* 紧凑资料工作区：编辑为主，发布/版本为辅；常用字段同组排列。 */
.knowledge__workspace{display:grid;grid-template-columns:minmax(0,1fr) 280px;gap:16px;align-items:start}
.knowledge__editor,.knowledge__versions{padding:12px}
.knowledge-page :deep(.card__head){gap:8px;margin-bottom:8px;padding-bottom:8px}
.knowledge-page :deep(.card__heading){flex:1 1 auto;min-width:0}
.knowledge-page :deep(.card__head h2){font-size:14px}
.knowledge__catalog-toolbar{gap:8px;min-width:0;max-width:100%}
.knowledge__search{max-width:260px}
.knowledge__search input{height:30px;padding-block:5px;font-size:12px}
.knowledge__catalog{display:grid;gap:6px;padding-bottom:8px;margin-bottom:8px;border-bottom:1px solid var(--line-soft);min-width:0}
.knowledge__catalog-list{max-height:76px;gap:6px}
.knowledge__catalog-item{min-height:28px;padding:4px 8px;font-size:11px;border-radius:4px}
.knowledge__document-panel{display:grid;gap:12px}
.doc > legend{display:flex;align-items:center;flex-wrap:wrap;width:100%;gap:6px;padding:0 0 6px;font-size:12px}
.doc__body{display:grid;gap:8px}
.doc__grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}
.doc__file{display:flex;align-items:center;flex-wrap:wrap;gap:8px;padding:0;border:0;background:transparent}
.doc__file-label{padding:5px 10px;min-height:30px;border-radius:4px}
.knowledge-page :deep(.field){gap:4px}
.knowledge-page :deep(.field__label){font-size:11px;gap:6px}
.knowledge-page :deep(.field__control input),.knowledge-page :deep(.field__control select){min-height:32px;padding:5px 8px;font-size:12px;border-radius:4px}
.knowledge-page :deep(.field__control textarea){min-height:88px;height:88px;padding:7px 8px;font-size:12px;line-height:1.5;border-radius:4px}
.knowledge-page :deep(.field__note){font-size:10px;line-height:1.5}
.doc__blocks{gap:8px}
.doc__block{gap:8px;padding:10px;border-radius:5px}
.doc__block .doc__grid{grid-template-columns:repeat(2,minmax(0,1fr))}
.chunking-config{border-top:1px solid var(--line-soft);padding-top:10px}
.chunking-config > summary{font-size:12px}
.chunking-config > summary small{margin-left:10px;font-size:10px;color:var(--ink-muted);font-weight:400}
.chunking-config[open] > summary{margin-bottom:8px}
.chunking-config__identity{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px}
.chunking-config__identity span{margin:0;font-size:10px}
.chunking-config__controls{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:0}
.chunking-config__field{min-width:0}
.chunking-config__field > span{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px;font-size:11px;font-weight:600}
.chunking-config__field small{font-size:10px}
.chunking-config__control{display:flex;align-items:center;gap:6px;margin-top:6px;min-height:32px}
.chunking-config__control input[type=range]{width:0;flex:1;min-width:24px}
.chunking-config__number{width:60px;min-height:32px;padding:4px 6px;border:1px solid var(--line-strong);border-radius:4px;background:var(--surface);color:var(--ink);font-size:12px}
.chunking-config__percent{font-size:10px}
.chunking-config__note{margin:6px 0 0;font-size:10px}
.knowledge__retained{gap:6px;padding-bottom:8px;margin-bottom:8px;font-size:11px}
.knowledge__readiness{gap:4px;margin:10px 0;font-size:11px}
.knowledge__release-actions{gap:8px}
.knowledge__version-search{gap:6px;margin:10px 0}
.knowledge__version-search input{padding:5px 8px;min-height:30px;font-size:11px}
.knowledge__history-head{padding-top:10px;margin-top:10px}
.knowledge__history-head > p{font-size:12px}
.versions{gap:8px;margin-top:8px}
.version{padding:8px}
.knowledge__paging{display:flex;gap:6px;margin-top:8px}
.knowledge__versions :deep(.empty){padding:10px;gap:6px}
@media(max-width:1280px){.knowledge__workspace{grid-template-columns:minmax(0,1fr)}}
@media(max-width:620px){.doc__grid{grid-template-columns:repeat(2,minmax(0,1fr))}.chunking-config__controls{grid-template-columns:minmax(0,1fr);gap:10px}.knowledge-page :deep(.field__control input),.knowledge-page :deep(.field__control select){min-height:44px}.doc__toggle,.doc__handle,.doc__move{width:36px;height:36px}.chunking-config__control{min-height:40px}.chunking-config__number{min-height:40px}.knowledge__search{max-width:none;flex:1}.knowledge__catalog-toolbar{width:100%}}
</style>
