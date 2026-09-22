<!--
  QA Core 模块说明：frontend/src/views/KnowledgeView.vue
  模块职责：承载运营控制台的独立业务页面与用户操作流程。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 授权知识库：一次发布多份资料形成新版本；版本记录只展示登记信息，不展示正文。 */
import { computed, onMounted, ref } from "vue";

import { api } from "../api/client.js";
import { isSignedIn, notify, openLogin } from "../state/app.js";
import { DOCUMENT_KINDS } from "../state/labels.js";
import { formatTime } from "../state/session.js";
import AppButton from "../components/ui/AppButton.vue";
import AppCard from "../components/ui/AppCard.vue";
import AppEmpty from "../components/ui/AppEmpty.vue";
import AppField from "../components/ui/AppField.vue";
import AppIcon from "../components/ui/AppIcon.vue";
import AppSplit from "../components/ui/AppSplit.vue";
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
const publishing = ref(false);
const publishMessage = ref("");
const publishError = ref("");

const versions = ref([]);
const versionsLoading = ref(false);
const versionsMessage = ref("");
const versionsError = ref("");
const overlapPercentage = computed(() => {
  const splitSize = Math.max(Number(chunkingConfig.value.parent_chunk_size) || 1, 1);
  const overlap = Math.max(Number(chunkingConfig.value.child_chunk_overlap) || 0, 0);
  return Math.round((overlap / splitSize) * 100);
});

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
  document.content_blocks.push(emptyContentBlock(kind));
}

function removeContentBlock(document, index) {
  document.content_blocks.splice(index, 1);
}

function normalizeChunkingConfig() {
  const parent = clamp(Number(chunkingConfig.value.parent_chunk_size) || 800, 200, 4000);
  const child = clamp(Number(chunkingConfig.value.child_chunk_size) || 160, 80, Math.min(1000, parent));
  const overlap = clamp(Number(chunkingConfig.value.child_chunk_overlap) || 0, 0, child - 1);
  chunkingConfig.value = {
    parent_chunk_size: parent,
    child_chunk_size: child,
    child_chunk_overlap: overlap,
  };
}

function resetChunkingConfig() {
  chunkingConfig.value = { ...DEFAULT_CHUNKING_CONFIG };
}

function clamp(value, minimum, maximum) {
  return Math.min(Math.max(Math.round(value), minimum), maximum);
}

const summary = computed(() => {
  if (!isSignedIn.value) return "请先登录管理员账号，再查看知识库版本。";
  if (versionsError.value) return versionsError.value;
  if (versionsMessage.value) return versionsMessage.value;
  return "尚未读取版本记录。";
});

function addDocument() {
  documents.value = [...documents.value, emptyDocument()];
}

function removeDocument(index) {
  if (documents.value.length === 1) {
    publishError.value = "知识库版本至少需要保留一份资料。";
    return;
  }
  documents.value = documents.value.filter((_, position) => position !== index);
}

/** 上下调序：父级版本内调整子资料的排列，发布时按当前顺序提交。 */
function moveDocument(index, delta) {
  const target = index + delta;
  if (target < 0 || target >= documents.value.length) return;
  const next = [...documents.value];
  const [moved] = next.splice(index, 1);
  next.splice(target, 0, moved);
  documents.value = next;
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
  if (from === -1 || from === index) return;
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

function onFileSelected(index, file, error) {
  if (error) {
    publishError.value = error;
    return;
  }
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".txt")) {
    publishError.value = "资料文件仅支持 .txt 格式。";
    return;
  }
  if (file.size > MAX_KNOWLEDGE_FILE_BYTES) {
    publishError.value = "资料文件超过 200,000 字节，请拆分后再发布。";
    return;
  }
  file
    .text()
    .then((text) => {
      if (!text.trim()) throw new Error("资料文件为空，请选择包含内容的文件。");
      documents.value[index].text = text;
      publishError.value = "";
      publishMessage.value = "资料内容已载入；发布前会使用 MD5 检查是否已存在。";
    })
    .catch((failure) => {
      publishError.value = failure.message || "无法读取资料文件。";
    });
}

async function publish() {
  publishError.value = "";
  publishMessage.value = "";
  if (!isSignedIn.value) {
    openLogin("请先登录管理员账号，再发布知识库。");
    return;
  }
  const key = versionKey.value.trim();
  normalizeChunkingConfig();
  const payloadDocuments = documents.value.map((document) => {
    const isBlocks = document.content_mode === "blocks";
    return {
      source_name: document.source_name.trim(),
      document_kind: document.document_kind,
      authorization_scope_ref: document.authorization_scope_ref.trim(),
      text: isBlocks ? "" : document.text.trim(),
      content_blocks: isBlocks
        ? document.content_blocks.map((block) => ({
            kind: block.kind,
            title: block.title.trim() || null,
            text: block.text.trim(),
            asset_ref: block.asset_ref.trim() || null,
          }))
        : [],
    };
  });
  const contentIncomplete = payloadDocuments.some(
    (item) =>
      (!item.text && !item.content_blocks.length) ||
      item.content_blocks.some(
        (block) => !block.text || (block.kind === "image" && !block.asset_ref),
      ),
  );
  if (
    !key ||
    payloadDocuments.some((item) => !item.source_name || !item.authorization_scope_ref) ||
    contentIncomplete
  ) {
    publishError.value = "请完整填写版本、资料名称、授权登记编号和资料内容或内容块。";
    return;
  }
  const names = payloadDocuments.map((item) => item.source_name);
  if (new Set(names).size !== names.length) {
    publishError.value = "同一版本内的资料名称不能重复。";
    return;
  }

  let duplicateCheck;
  try {
    duplicateCheck = await api.checkKnowledgeDuplicates({ documents: payloadDocuments });
  } catch (failure) {
    publishError.value = failure.message || "资料去重检查暂时不可用。";
    return;
  }
  if (duplicateCheck.duplicate_source_names?.length) {
    publishError.value = "检测到重复资料：上传文件或内容已经存在，未进行切分或写入。";
    return;
  }

  publishing.value = true;
  publishMessage.value = "正在发布知识库版本…";
  try {
    const body = await api.publishKnowledge({
      version_key: key,
      documents: payloadDocuments,
      chunking_config: chunkingConfig.value,
    });
    publishMessage.value = `已发布 ${body.version_key}，包含 ${body.document_count} 份资料。`;
    documents.value = documents.value.map((document) => ({
      ...document,
      text: "",
      content_blocks: [],
    }));
    versionKey.value = "";
    notify("知识库版本已发布，问答将按新版本检索。", "success");
    await refreshVersions();
  } catch (failure) {
    publishError.value = failure.message;
    publishMessage.value = "";
  } finally {
    publishing.value = false;
  }
}

async function refreshVersions() {
  if (!isSignedIn.value) {
    openLogin("请先登录管理员账号，再查看知识库版本。");
    return;
  }
  versionsLoading.value = true;
  versionsError.value = "";
  try {
    versions.value = await api.knowledgeBases(20);
    versionsMessage.value = versions.value.length
      ? `已读取 ${versions.value.length} 个知识库版本。`
      : "当前还没有可显示的知识库版本。";
  } catch (failure) {
    versionsError.value = failure.message;
    versions.value = [];
    versionsMessage.value = "";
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

defineExpose({ refreshVersions });
</script>

<template>
  <div class="view-root">
    <AppSplit
      direction="horizontal"
      storage-key="knowledge:split"
      :initial="720"
      :min="420"
      :max="1100"
      :stack-below="1180"
    >
      <template #first>
      <AppCard
        eyebrow="授权知识库"
        title="发布规则、常见问题与运营规范"
        description="一次发布可包含多份资料，系统按新版本统一检索并展示来源；正文只保存于受控数据库，不进入日志。"
      >
        <form class="knowledge__form" @submit.prevent="publish">
          <AppField
            label="知识库版本"
            required
            hint="例如 kb-operations-v4；同版本重复发布会被拒绝，请使用新版本号。"
          >
            <template #default="{ id }">
              <input :id="id" v-model="versionKey" maxlength="128" autocomplete="off" placeholder="kb-operations-v4" />
            </template>
          </AppField>

          <section class="upload-workbench" aria-labelledby="upload-workbench-title">
            <header class="upload-workbench__head">
              <div>
                <span>上传资料</span>
                <h3 id="upload-workbench-title">资料内容与切分配置</h3>
              </div>
              <p>切分配置随本次版本保存，适用于下方所有资料。</p>
            </header>

            <section class="chunking-config" aria-labelledby="chunking-config-title">
              <div class="chunking-config__identity">
                <div>
                  <span>切分配置</span>
                  <strong id="chunking-config-title">文档切分</strong>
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
              <label class="chunking-config__field" for="chunking-child-overlap">
                <span>文档衔接 <small>跨段连续 · 占切分大小 {{ overlapPercentage }}%</small></span>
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
            <p class="chunking-config__note">
              上传资料会按此设置切分并写入本地索引；本次版本生效，不会改变已发布版本。
            </p>
            </section>

            <fieldset
            v-for="(document, index) in documents"
            :key="document.id"
            class="doc"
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
              <span>资料 {{ index + 1 }}</span>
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
                <AppButton v-if="documents.length > 1" variant="quiet" size="sm" @click="removeDocument(index)">
                  移除
                </AppButton>
              </span>
            </legend>
            <div v-show="!document.collapsed" class="doc__body">
            <div class="doc__grid">
              <AppField label="资料名称" required>
                <template #default="{ id }">
                  <input
                    :id="id"
                    v-model="document.source_name"
                    maxlength="256"
                    autocomplete="off"
                    placeholder="after-sales-policy-v1"
                  />
                </template>
              </AppField>
              <AppField label="资料类型" required>
                <template #default="{ id }">
                  <select :id="id" v-model="document.document_kind">
                    <option v-for="kind in DOCUMENT_KINDS" :key="kind.value" :value="kind.value">
                      {{ kind.label }}
                    </option>
                  </select>
                </template>
              </AppField>
              <AppField label="切分内容形态" required>
                <template #default="{ id }">
                  <select :id="id" v-model="document.content_mode">
                    <option value="text">纯文本</option>
                    <option value="blocks">内容块（文本、表格、图片说明）</option>
                  </select>
                </template>
              </AppField>
              <AppField label="授权登记编号" required>
                <template #default="{ id }">
                  <input
                    :id="id"
                    v-model="document.authorization_scope_ref"
                    maxlength="128"
                    autocomplete="off"
                    placeholder="operations-local-use-v1"
                  />
                </template>
              </AppField>
            </div>
            <div v-if="document.content_mode === 'text'" class="doc__file">
              <label class="doc__file-label">
                载入 .txt 文件（可选）
                <input
                  type="file"
                  accept=".txt,text/plain"
                  @change="onFileSelected(index, $event.target.files?.[0], ''); $event.target.value = ''"
                />
              </label>
              <span class="helper-text">发布前会使用资料内容 MD5 去重；命中时不会切分或写入。</span>
            </div>
            <AppField
              v-if="document.content_mode === 'text'"
              label="资料内容"
              required
              hint="可直接粘贴，或选择 .txt 文件自动载入；最多 200,000 字符。"
            >
              <template #default="{ id }">
                <textarea
                  :id="id"
                  v-model="document.text"
                  maxlength="200000"
                  rows="5"
                  placeholder="粘贴资料正文…"
                ></textarea>
              </template>
            </AppField>
            <div v-else class="doc__blocks">
              <p class="helper-text">
                子块用于检索，命中后返回父块上下文。表格请粘贴已规范化文本；图片不上传文件，只记录已授权说明与受控素材引用。
              </p>
              <fieldset v-for="(block, blockIndex) in document.content_blocks" :key="block.id" class="doc__block">
                <legend>内容块 {{ blockIndex + 1 }}</legend>
                <div class="doc__grid">
                  <AppField label="类型" required>
                    <template #default="{ id }">
                      <select :id="id" v-model="block.kind">
                        <option value="text">文本</option>
                        <option value="table">表格文本</option>
                        <option value="image">图片说明</option>
                      </select>
                    </template>
                  </AppField>
                  <AppField label="标题（可选）">
                    <template #default="{ id }">
                      <input :id="id" v-model="block.title" maxlength="256" placeholder="例如：发货时效表" />
                    </template>
                  </AppField>
                  <AppField v-if="block.kind === 'image'" label="受控素材引用" required>
                    <template #default="{ id }">
                      <input :id="id" v-model="block.asset_ref" maxlength="128" placeholder="media-..." />
                    </template>
                  </AppField>
                </div>
                <AppField :label="block.kind === 'image' ? '图片说明' : '内容文本'" required>
                  <template #default="{ id }">
                    <textarea :id="id" v-model="block.text" maxlength="200000" rows="3"></textarea>
                  </template>
                </AppField>
                <AppButton variant="quiet" size="sm" @click="removeContentBlock(document, blockIndex)">移除此块</AppButton>
              </fieldset>
              <div class="knowledge__actions">
                <AppButton variant="outline" size="sm" @click="addContentBlock(document, 'text')">添加文本块</AppButton>
                <AppButton variant="outline" size="sm" @click="addContentBlock(document, 'table')">添加表格块</AppButton>
                <AppButton variant="outline" size="sm" @click="addContentBlock(document, 'image')">添加图片说明块</AppButton>
              </div>
            </div>
            </div>
            </fieldset>
          </section>

          <div class="knowledge__actions">
            <AppButton variant="outline" size="sm" @click="addDocument">
              <AppIcon name="plus" :size="14" />
              添加资料
            </AppButton>
            <span class="helper-text">
              请勿填写账号、手机号、地址、订单备注、密钥或其他不需要的个人信息。
            </span>
          </div>

          <div class="knowledge__submit">
            <AppButton variant="primary" type="submit" :busy="publishing">发布知识库版本</AppButton>
            <span v-if="publishError" class="form-note form-note--error" role="alert">{{ publishError }}</span>
            <span v-else-if="publishMessage" class="form-note form-note--ok">{{ publishMessage }}</span>
          </div>
        </form>
      </AppCard>
      </template>

      <template #second>
      <AppCard eyebrow="版本记录" title="查看当前知识库" description="只展示版本与资料登记信息，不展示资料正文。">
        <template #actions>
          <AppButton variant="outline" size="sm" :busy="versionsLoading" @click="refreshVersions">
            刷新版本记录
          </AppButton>
        </template>

        <p class="helper-text knowledge__summary" role="status">{{ summary }}</p>

        <div v-if="versions.length" class="versions">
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
            <p v-if="version.chunking_config" class="helper-text">
              切分：父块 {{ version.chunking_config.parent_chunk_size }} 字 · 子块 {{ version.chunking_config.child_chunk_size }} 字 · 衔接 {{ version.chunking_config.child_chunk_overlap }} 字
            </p>
            <ul v-if="version.documents?.length" class="version__docs">
              <li v-for="document in version.documents" :key="document.source_name">
                <strong>{{ document.source_name }}</strong>
                <span>{{ document.document_kind }} · 授权：{{ document.authorization_scope_ref }}</span>
              </li>
            </ul>
          </article>
        </div>

        <AppEmpty
          v-else-if="!versionsLoading"
          icon="book"
          :tone="versionsError ? 'error' : 'quiet'"
          :title="versionsError ? '版本记录暂时不可用' : '暂无知识库版本'"
          :description="versionsError || '发布一次知识库版本后，这里会显示版本与资料登记信息。'"
        />
      </AppCard>
      </template>
    </AppSplit>
  </div>
</template>

<style scoped>
.knowledge__form {
  display: grid;
  gap: var(--space-4);
}

.upload-workbench {
  display: grid;
  gap: var(--space-4);
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-warm);
}

.upload-workbench__head {
  display: flex;
  align-items: end;
  justify-content: space-between;
  gap: var(--space-4);
  padding: var(--space-4) var(--space-4) 0;
}

.upload-workbench__head > div {
  display: grid;
  gap: 2px;
}

.upload-workbench__head span,
.upload-workbench__head p {
  margin: 0;
  color: var(--ink-muted);
  font-size: var(--text-sm);
}

.upload-workbench__head h3 {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-xl);
}

.upload-workbench__head p {
  max-width: 22rem;
  text-align: right;
}

.chunking-config {
  display: grid;
  gap: var(--space-3);
  padding: 0 var(--space-4) var(--space-4);
}

.chunking-config__identity {
  display: flex;
  align-items: end;
  justify-content: space-between;
  gap: var(--space-3);
}

.chunking-config__identity > div {
  display: grid;
  gap: 2px;
}

.chunking-config__identity span,
.chunking-config__field > span,
.chunking-config__note {
  color: var(--ink-muted);
  font-size: var(--text-sm);
}

.chunking-config__identity strong {
  color: var(--ink);
  font-size: var(--text-base);
}

.chunking-config__controls {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-3);
}

.chunking-config__field {
  display: grid;
  gap: var(--space-1);
  min-width: 0;
  color: var(--ink-soft);
  font-weight: 650;
}

.chunking-config__field small {
  color: var(--ink-muted);
  font-size: var(--text-xs);
  font-weight: 400;
}

.chunking-config__control {
  display: grid;
  grid-template-columns: minmax(2.5rem, 1fr) 4.75rem auto auto;
  align-items: center;
  gap: var(--space-2);
}

.chunking-config__control input[type="range"] {
  min-width: 0;
  accent-color: var(--clay);
}

.chunking-config__number {
  width: 4.75rem;
  min-width: 0;
  padding: 0.4rem var(--space-2);
  text-align: right;
}

.chunking-config__control em {
  color: var(--ink-muted);
  font-size: var(--text-sm);
  font-style: normal;
  font-weight: 400;
}

.chunking-config__percent {
  min-width: 2.8rem;
  padding: 0.32rem 0.42rem;
  border: 1px solid color-mix(in srgb, var(--clay) 36%, var(--line));
  border-radius: 999px;
  color: var(--clay-deep);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  font-weight: 700;
  line-height: 1;
  text-align: center;
}

.chunking-config__reset {
  white-space: nowrap;
}

.chunking-config__note {
  margin: 0;
  padding-top: var(--space-2);
  border-top: 1px solid color-mix(in srgb, var(--line) 78%, transparent);
}

.doc {
  display: grid;
  gap: var(--space-3);
  margin: 0;
  padding: var(--space-4);
  border: 0;
  border-top: 1px solid var(--line);
  background: transparent;
}

@media (max-width: 760px) {
  .upload-workbench__head {
    align-items: start;
    flex-direction: column;
    gap: var(--space-2);
  }

  .upload-workbench__head p {
    max-width: none;
    text-align: left;
  }

  .chunking-config__controls {
    grid-template-columns: 1fr;
  }
}

.doc legend {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  width: 100%;
  padding: 0 var(--space-2);
  color: var(--ink-soft);
  font-size: var(--text-sm);
  font-weight: 600;
}

.doc__toggle,
.doc__move,
.doc__handle {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  color: var(--ink-muted);
}

.doc__toggle:hover,
.doc__move:hover:not(:disabled),
.doc__handle:hover {
  border-color: var(--line-strong);
  background: var(--surface);
  color: var(--ink);
}

.doc__handle {
  cursor: grab;
}

.doc__move:disabled {
  opacity: 0.35;
}

.doc__summary {
  min-width: 0;
  overflow: hidden;
  color: var(--ink-faint);
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.doc__legend-actions {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  margin-left: auto;
}

.doc__body {
  display: grid;
  gap: var(--space-3);
}

.doc.is-collapsed {
  padding-bottom: var(--space-2);
}

.doc.is-dragging {
  opacity: 0.6;
}

.doc.is-drag-target {
  border-color: var(--clay);
  box-shadow: var(--focus-ring);
}

.doc__grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: var(--space-3);
}

.doc__file-label {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  color: var(--ink-soft);
  font-size: var(--text-sm);
  font-weight: 600;
}

.doc__file-label input {
  font-size: var(--text-sm);
}

.knowledge__actions {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex-wrap: wrap;
}

.knowledge__actions .helper-text {
  flex: 1 1 240px;
}

.knowledge__submit {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex-wrap: wrap;
  padding-top: var(--space-3);
  border-top: 1px solid var(--line-soft);
}

.form-note {
  font-size: var(--text-sm);
}

.form-note--ok {
  color: var(--olive);
}

.form-note--error {
  color: var(--brick);
}

.knowledge__summary {
  margin-bottom: var(--space-4);
}

.versions {
  display: grid;
  gap: var(--space-3);
  max-height: 62vh;
  overflow-y: auto;
}

.version {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-warm);
}

.version__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
}

.version__key {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  overflow-wrap: anywhere;
}

.version__docs {
  display: grid;
  gap: var(--space-2);
  padding-top: var(--space-2);
  border-top: 1px solid var(--line-soft);
}

.version__docs strong {
  display: block;
  font-size: var(--text-sm);
}

.version__docs span {
  display: block;
  color: var(--ink-muted);
  font-size: var(--text-xs);
}
</style>
