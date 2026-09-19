<script setup>
/** 数据导入：先预检（不落地、不建批次），通过后才允许提交为受控批次。 */
import { computed, reactive, ref } from "vue";

import { api } from "../api/client.js";
import { isSignedIn, notify, openLogin, setView } from "../state/app.js";
import AppButton from "../components/ui/AppButton.vue";
import AppCard from "../components/ui/AppCard.vue";
import AppEmpty from "../components/ui/AppEmpty.vue";
import AppFacts from "../components/ui/AppFacts.vue";
import AppField from "../components/ui/AppField.vue";
import AppFileDrop from "../components/ui/AppFileDrop.vue";
import AppTag from "../components/ui/AppTag.vue";

const form = reactive({
  batch_type: "DAILY_PARTITION_SNAPSHOT",
  source_system: "uci_online_retail_ii",
  source_export_id: "uci-online-retail-ii-2009-12-01",
  schema_version: "qa-core-public-example-v1",
  authorization_scope_ref: "uci-online-retail-ii-cc-by-4-local-pilot",
  business_date_start: "2009-12-01",
  business_date_end: "2009-12-01",
});

const productFile = ref(null);
const orderFile = ref(null);
const previewing = ref(false);
const submitting = ref(false);
const preview = ref(null);
const message = ref("");
const error = ref("");

const isDailySnapshot = computed(() => form.batch_type === "DAILY_PARTITION_SNAPSHOT");

const canSubmit = computed(() => Boolean(preview.value?.valid));

function resetPreview() {
  preview.value = null;
  message.value = "";
  error.value = "";
}

function onFile(kind, file, fileError) {
  if (fileError) {
    error.value = fileError;
    return;
  }
  if (kind === "PRODUCT_MASTER") productFile.value = file;
  else orderFile.value = file;
  resetPreview();
}

function buildFormData({ includeFields }) {
  const data = new FormData();
  if (productFile.value) {
    data.append("files", productFile.value);
    data.append("entity_kinds", "PRODUCT_MASTER");
  }
  if (orderFile.value) {
    data.append("files", orderFile.value);
    data.append("entity_kinds", "ORDER_DETAIL");
  }
  data.append("schema_version", form.schema_version.trim());
  if (includeFields) {
    Object.entries(form).forEach(([name, value]) => {
      if (name === "schema_version") return;
      const trimmed = String(value ?? "").trim();
      if (trimmed) data.append(name, trimmed);
    });
    if (isDailySnapshot.value) data.append("complete_snapshot", "true");
  }
  return data;
}

async function runPreview() {
  error.value = "";
  message.value = "";
  if (!isSignedIn.value) {
    openLogin("请先登录管理员账号，再进行导入预检。");
    return;
  }
  if (!productFile.value || !orderFile.value) {
    error.value = "请同时选择商品主表和订单明细 CSV 文件。";
    return;
  }
  previewing.value = true;
  message.value = "正在预检字段映射与质量；文件不会被保存。";
  try {
    preview.value = await api.previewImport(buildFormData({ includeFields: false }));
    if (preview.value.valid) {
      message.value = `预检通过；提交后仍会执行完整 Worker 校验与发布门禁。${preview.value.publish_checkpoint || ""}`;
    } else {
      message.value = "预检发现字段或安全问题，尚未提交任何数据。";
    }
  } catch (failure) {
    resetPreview();
    error.value = failure.message;
  } finally {
    previewing.value = false;
  }
}

async function submit() {
  error.value = "";
  if (!isSignedIn.value) {
    openLogin("请先登录管理员账号，再提交受控导入。");
    return;
  }
  if (!productFile.value || !orderFile.value) {
    error.value = "请同时选择商品主表和订单明细文件。";
    return;
  }
  if (isDailySnapshot.value && (!form.business_date_start || form.business_date_start !== form.business_date_end)) {
    error.value = "每日完整快照需要填写同一个业务日期。";
    return;
  }
  submitting.value = true;
  message.value = "正在受控提交；文件内容不会显示在页面或日志中。";
  try {
    const body = await api.submitImport(buildFormData({ includeFields: true }));
    notify(body.reused ? "已识别为同一批次，无需重复提交。" : "已提交，正在排队处理。", "success");
    setView("tasks");
  } catch (failure) {
    error.value = failure.message;
  } finally {
    submitting.value = false;
  }
}

function previewFacts(file) {
  return [
    { label: "字段映射", value: `${file.present_expected_field_count}/${file.expected_field_count}` },
    { label: "缺失字段", value: file.missing_field_count },
    { label: "额外字段", value: file.unexpected_field_count },
    {
      label: "抽样行数",
      value: `${file.sampled_row_count}${file.content_truncated ? "（片段已截断）" : ""}`,
    },
  ];
}
</script>

<template>
  <div class="view-root">
    <div class="grid-2">
      <AppCard
        eyebrow="数据导入"
        title="提交数据批次"
        description="系统先登记批次，再由异步任务校验、处理和发布；未完成或失败的批次不会进入问答。"
      >
        <form class="import__form" @submit.prevent="submit">
          <div class="import__grid">
            <AppField label="导入方式" required>
              <template #default="{ id }">
                <select :id="id" v-model="form.batch_type" @change="resetPreview">
                  <option value="DAILY_PARTITION_SNAPSHOT">每日完整快照</option>
                  <option value="HISTORICAL_FULL">历史全量</option>
                </select>
              </template>
            </AppField>
            <AppField label="来源系统" required>
              <template #default="{ id }">
                <input :id="id" v-model="form.source_system" maxlength="64" autocomplete="off" @input="resetPreview" />
              </template>
            </AppField>
            <AppField label="来源导出编号" required>
              <template #default="{ id }">
                <input
                  :id="id"
                  v-model="form.source_export_id"
                  maxlength="128"
                  autocomplete="off"
                  @input="resetPreview"
                />
              </template>
            </AppField>
            <AppField label="导入格式版本" required>
              <template #default="{ id }">
                <input
                  :id="id"
                  v-model="form.schema_version"
                  maxlength="64"
                  autocomplete="off"
                  @input="resetPreview"
                />
              </template>
            </AppField>
            <AppField label="授权登记编号" required>
              <template #default="{ id }">
                <input
                  :id="id"
                  v-model="form.authorization_scope_ref"
                  maxlength="128"
                  autocomplete="off"
                  @input="resetPreview"
                />
              </template>
            </AppField>
            <AppField label="业务日期开始" :required="isDailySnapshot">
              <template #default="{ id }">
                <input :id="id" v-model="form.business_date_start" type="date" @input="resetPreview" />
              </template>
            </AppField>
            <AppField
              label="业务日期结束"
              :required="isDailySnapshot"
              :hint="isDailySnapshot ? '每日完整快照必须与开始日期相同。' : ''"
            >
              <template #default="{ id }">
                <input :id="id" v-model="form.business_date_end" type="date" @input="resetPreview" />
              </template>
            </AppField>
          </div>

          <div class="import__files">
            <AppFileDrop
              label="商品主表"
              accept=".csv,text/csv"
              required
              :file="productFile"
              hint="UTF-8 CSV，单文件不超过 100 MiB"
              @select="(file, fileError) => onFile('PRODUCT_MASTER', file, fileError)"
            />
            <AppFileDrop
              label="订单明细"
              accept=".csv,text/csv"
              required
              :file="orderFile"
              hint="列顺序不限，字段名需与模板一致"
              @select="(file, fileError) => onFile('ORDER_DETAIL', file, fileError)"
            />
          </div>

          <p class="helper-text">
            预检不保存文件、不创建批次。不要上传姓名、手机号、地址、订单备注等第一版不需要的个人信息。
          </p>

          <div class="import__actions">
            <AppButton variant="outline" :busy="previewing" @click="runPreview">预检映射与质量</AppButton>
            <AppButton variant="primary" type="submit" :disabled="!canSubmit" :busy="submitting">
              {{ canSubmit ? "提交并开始处理" : "预检后提交并开始处理" }}
            </AppButton>
            <span v-if="error" class="form-note form-note--error" role="alert">{{ error }}</span>
            <span v-else-if="message" class="form-note">{{ message }}</span>
          </div>
        </form>
      </AppCard>

      <AppCard
        eyebrow="预检结果"
        title="字段映射与质量结论"
        description="dry-run 结论：不保存文件、不创建批次、不发布数据版本。"
      >
        <div v-if="preview" class="preview">
          <div class="preview__verdict" :class="preview.valid ? 'is-ok' : 'is-blocked'">
            <AppTag :tone="preview.valid ? 'olive' : 'brick'">
              {{ preview.valid ? "预检通过" : "预检未通过" }}
            </AppTag>
            <span class="helper-text">{{ preview.publish_checkpoint }}</span>
          </div>

          <ul v-if="preview.quality_checks?.length" class="preview__checks">
            <li v-for="check in preview.quality_checks" :key="check">{{ check }}</li>
          </ul>

          <article v-for="file in preview.file_results" :key="file.entity_kind" class="preview__file">
            <header>
              <strong>{{ file.entity_kind }}</strong>
              <AppTag tone="outline">{{ file.preview_state }}</AppTag>
            </header>
            <AppFacts :items="previewFacts(file)" />
          </article>
        </div>

        <AppEmpty
          v-else
          icon="import"
          title="尚未预检"
          description="选择两个 CSV 后点击“预检映射与质量”，这里会显示字段映射数量、缺失字段与抽样结论。"
        />
      </AppCard>
    </div>
  </div>
</template>

<style scoped>
.import__form {
  display: grid;
  gap: var(--space-5);
}

.import__grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: var(--space-4);
}

.import__files {
  display: grid;
  gap: var(--space-3);
}

.import__actions {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex-wrap: wrap;
  padding-top: var(--space-3);
  border-top: 1px solid var(--line-soft);
}

.form-note {
  flex: 1 1 220px;
  color: var(--ink-muted);
  font-size: var(--text-sm);
  line-height: var(--leading-snug);
}

.form-note--error {
  color: var(--brick);
}

.preview {
  display: grid;
  gap: var(--space-4);
}

.preview__verdict {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex-wrap: wrap;
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-warm);
}

.preview__verdict.is-ok {
  border-color: var(--olive-line);
  background: var(--olive-soft);
}

.preview__verdict.is-blocked {
  border-color: var(--brick-line);
  background: var(--brick-soft);
}

.preview__checks {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  color: var(--ink-soft);
  font-size: var(--text-sm);
}

.preview__checks li {
  position: relative;
  padding-left: var(--space-4);
}

.preview__checks li::before {
  content: "";
  position: absolute;
  left: 0;
  top: 8px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--clay);
}

.preview__file {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
}

.preview__file header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
}
</style>
