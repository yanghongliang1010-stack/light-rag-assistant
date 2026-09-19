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
import AppTag from "../components/ui/AppTag.vue";

const MAX_KNOWLEDGE_FILE_BYTES = 200000;

const versionKey = ref("");
const documents = ref([emptyDocument()]);
const publishing = ref(false);
const publishMessage = ref("");
const publishError = ref("");

const versions = ref([]);
const versionsLoading = ref(false);
const versionsMessage = ref("");
const versionsError = ref("");

function emptyDocument() {
  return { source_name: "", document_kind: "POLICY", authorization_scope_ref: "", text: "" };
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
      publishMessage.value = "资料内容已载入，请确认资料名称、类型和授权登记编号。";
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
  const payloadDocuments = documents.value.map((document) => ({
    source_name: document.source_name.trim(),
    document_kind: document.document_kind,
    authorization_scope_ref: document.authorization_scope_ref.trim(),
    text: document.text.trim(),
  }));
  if (!key || payloadDocuments.some((item) => !item.source_name || !item.authorization_scope_ref || !item.text)) {
    publishError.value = "请完整填写版本、资料名称、授权登记编号和资料内容。";
    return;
  }
  const names = payloadDocuments.map((item) => item.source_name);
  if (new Set(names).size !== names.length) {
    publishError.value = "同一版本内的资料名称不能重复。";
    return;
  }

  publishing.value = true;
  publishMessage.value = "正在发布知识库版本…";
  try {
    const body = await api.publishKnowledge({ version_key: key, documents: payloadDocuments });
    publishMessage.value = `已发布 ${body.version_key}，包含 ${body.document_count} 份资料。`;
    documents.value = documents.value.map((document) => ({ ...document, text: "" }));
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
    <div class="grid-2">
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

          <fieldset v-for="(document, index) in documents" :key="index" class="doc">
            <legend>
              <span>资料 {{ index + 1 }}</span>
              <AppButton
                v-if="documents.length > 1"
                variant="quiet"
                size="sm"
                @click="removeDocument(index)"
              >
                移除
              </AppButton>
            </legend>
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
            <div class="doc__file">
              <label class="doc__file-label">
                载入 .txt 文件（可选）
                <input
                  type="file"
                  accept=".txt,text/plain"
                  @change="onFileSelected(index, $event.target.files?.[0], ''); $event.target.value = ''"
                />
              </label>
            </div>
            <AppField label="资料内容" required hint="可直接粘贴，或选择 .txt 文件自动载入；最多 200,000 字符。">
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
          </fieldset>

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
    </div>
  </div>
</template>

<style scoped>
.knowledge__form {
  display: grid;
  gap: var(--space-4);
}

.doc {
  display: grid;
  gap: var(--space-3);
  margin: 0;
  padding: var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-warm);
}

.doc legend {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: 0 var(--space-2);
  color: var(--ink-soft);
  font-size: var(--text-sm);
  font-weight: 600;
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
