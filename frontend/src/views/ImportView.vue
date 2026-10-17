<!--
旧实现已注释：手工文件与连接草稿曾共用此页面。
按负责人要求保留旧代码；下方新实现只管理外部 API，手工表单迁到 ManualBusinessUpload.vue。
旧注释边界用全角尖括号表示，避免嵌套 HTML 注释提前结束。
〈!--
  QA Core 模块说明：frontend/src/views/ImportView.vue
  模块职责：承载运营控制台的独立业务页面与用户操作流程。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
--〉
<script setup>
/**
 * 数据导入工作区。
 * 交互结构参考 Airbyte 的分步连接配置、RudderStack 的合同驱动字段和 n8n 的凭据分离：
 * 本页只保存非敏感接入计划；凭据与真实连通性测试不在这里发生。
 */
import { computed, onMounted, reactive, ref, watch } from "vue";

import { api } from "../api/client.js";
import { isSignedIn, notify, openLogin, setView } from "../state/app.js";
import AppButton from "../components/ui/AppButton.vue";
import AppCard from "../components/ui/AppCard.vue";
import AppEmpty from "../components/ui/AppEmpty.vue";
import AppFacts from "../components/ui/AppFacts.vue";
import AppField from "../components/ui/AppField.vue";
import AppFileDrop from "../components/ui/AppFileDrop.vue";
import AppTag from "../components/ui/AppTag.vue";

const LOCAL_PROFILES = [
  {
    key: "retail_sales_detail",
    display_name: "销量明细",
    description: "商品主表 + 订单明细，按上传批次更新销量和销售额。",
    entity_kinds: ["PRODUCT_MASTER", "ORDER_DETAIL"],
    schema_version: "qa-core-retail-detail-v1",
    default_source_system: "manual_retail_csv",
    recommended_batch_type: "DAILY_PARTITION_SNAPSHOT",
  },
  {
    key: "inventory_snapshot",
    display_name: "库存快照",
    description: "一个时点的可用、锁定和在途库存；不等同于平台实时推送。",
    entity_kinds: ["INVENTORY_SNAPSHOT"],
    schema_version: "qa-core-inventory-snapshot-v1",
    default_source_system: "manual_inventory_csv",
    recommended_batch_type: "DAILY_PARTITION_SNAPSHOT",
  },
];

const FILE_SLOTS = {
  PRODUCT_MASTER: { label: "商品主表", hint: "UTF-8 CSV，单文件不超过 100 MiB" },
  ORDER_DETAIL: { label: "销量明细", hint: "订单明细 CSV；字段名需与当前模板一致" },
  INVENTORY_SNAPSHOT: {
    label: "库存快照",
    hint: "需要 snapshot_at、product_id、available_stock、locked_stock、in_transit_stock",
  },
};

const entryMode = ref("manual");
const activeProfileKey = ref("retail_sales_detail");
const selectedConnectorKey = ref("");
const connectorQuery = ref("");
const connectorCategory = ref("all");
const loadingCatalog = ref(false);
const loadingDrafts = ref(false);
const savingDraft = ref(false);
const catalogError = ref("");
const draftError = ref("");
const draftMessage = ref("");
const previewing = ref(false);
const submitting = ref(false);
const preview = ref(null);
const message = ref("");
const error = ref("");
const connectorDrafts = ref([]);
const capabilities = ref({ manual_upload_profiles: LOCAL_PROFILES, connectors: [] });
const files = reactive({ PRODUCT_MASTER: null, ORDER_DETAIL: null, INVENTORY_SNAPSHOT: null });
const form = reactive({
  batch_type: "DAILY_PARTITION_SNAPSHOT",
  source_system: LOCAL_PROFILES[0].default_source_system,
  source_export_id: "",
  schema_version: LOCAL_PROFILES[0].schema_version,
  authorization_scope_ref: "",
  business_date_start: "",
  business_date_end: "",
});
const connectorDraft = reactive({
  connection_name: "",
  upload_profile_key: LOCAL_PROFILES[0].key,
  sync_mode: "manual_export_csv",
  authorization_method: "",
  resource_reference: "",
  authorization_scope_ref: "",
  schedule_key: "daily",
});

const activeProfile = computed(
  () => capabilities.value.manual_upload_profiles.find((item) => item.key === activeProfileKey.value) || LOCAL_PROFILES[0],
);
const isDailySnapshot = computed(() => form.batch_type === "DAILY_PARTITION_SNAPSHOT");
const selectedFileSlots = computed(() => activeProfile.value.entity_kinds.map((kind) => ({ kind, ...FILE_SLOTS[kind] })));
const hasRequiredFiles = computed(() => activeProfile.value.entity_kinds.every((kind) => Boolean(files[kind])));
const canSubmit = computed(() => Boolean(preview.value?.valid));
const connectorCategories = computed(() => ["all", ...new Set(capabilities.value.connectors.map((connector) => connector.category))]);
const filteredConnectors = computed(() => {
  const query = connectorQuery.value.trim().toLocaleLowerCase();
  return capabilities.value.connectors.filter((connector) => {
    const inCategory = connectorCategory.value === "all" || connector.category === connectorCategory.value;
    const matchesQuery = !query || `${connector.display_name} ${connector.category}`.toLocaleLowerCase().includes(query);
    return inCategory && matchesQuery;
  });
});
const selectedConnector = computed(() => capabilities.value.connectors.find((connector) => connector.key === selectedConnectorKey.value) || null);
const selectedSyncMode = computed(() => selectedConnector.value?.sync_modes.find((mode) => mode.key === connectorDraft.sync_mode) || null);
const canSaveConnectorDraft = computed(() => Boolean(
  selectedConnector.value && connectorDraft.connection_name.trim() && connectorDraft.upload_profile_key && connectorDraft.sync_mode &&
  connectorDraft.authorization_method && connectorDraft.resource_reference.trim() && connectorDraft.authorization_scope_ref.trim() && connectorDraft.schedule_key,
));

function resetPreview() {
  preview.value = null;
  message.value = "";
  error.value = "";
}

function selectProfile(profile) {
  activeProfileKey.value = profile.key;
  form.schema_version = profile.schema_version;
  form.source_system = profile.default_source_system || "manual_csv";
  form.batch_type = profile.recommended_batch_type;
  connectorDraft.upload_profile_key = profile.key;
  Object.keys(files).forEach((kind) => { files[kind] = null; });
  resetPreview();
}

function chooseEntryMode(mode) {
  entryMode.value = mode;
  error.value = "";
  message.value = "";
  draftError.value = "";
  draftMessage.value = "";
}

function selectConnector(connector) {
  selectedConnectorKey.value = connector.key;
  connectorDraft.authorization_method = connector.auth_methods[0]?.key || "";
  connectorDraft.sync_mode = connector.sync_modes[0]?.key || "manual_export_csv";
  connectorDraft.schedule_key = connector.schedules.find((item) => item.key === "daily")?.key || connector.schedules[0]?.key || "";
  connectorDraft.connection_name ||= `${connector.display_name} · ${activeProfile.value.display_name}`;
  draftError.value = "";
  draftMessage.value = "";
}

function onFile(kind, file, fileError) {
  if (fileError) { error.value = fileError; return; }
  files[kind] = file;
  resetPreview();
}

function buildFormData({ includeFields }) {
  const data = new FormData();
  activeProfile.value.entity_kinds.forEach((kind) => {
    if (files[kind]) { data.append("files", files[kind]); data.append("entity_kinds", kind); }
  });
  data.append("schema_version", form.schema_version.trim());
  if (includeFields) {
    Object.entries(form).forEach(([name, value]) => {
      if (name !== "schema_version" && String(value ?? "").trim()) data.append(name, String(value).trim());
    });
    if (isDailySnapshot.value) data.append("complete_snapshot", "true");
  }
  return data;
}

function validateBeforePreview() {
  if (!hasRequiredFiles.value) {
    error.value = `请先选择${selectedFileSlots.value.map((item) => item.label).join("、")} CSV 文件。`;
    return false;
  }
  return true;
}

async function runPreview() {
  error.value = "";
  message.value = "";
  if (!isSignedIn.value) { openLogin("请先登录管理员账号，再进行导入预检。"); return; }
  if (!validateBeforePreview()) return;
  previewing.value = true;
  message.value = "正在预检字段映射与质量；文件不会被保存。";
  try {
    preview.value = await api.previewImport(buildFormData({ includeFields: false }));
    message.value = preview.value.valid ? `预检通过；提交后仍会执行完整 Worker 校验与发布门禁。${preview.value.publish_checkpoint || ""}` : "预检发现字段或安全问题，尚未提交任何数据。";
  } catch (failure) {
    resetPreview();
    error.value = failure.message;
  } finally { previewing.value = false; }
}

async function submit() {
  error.value = "";
  if (!isSignedIn.value) { openLogin("请先登录管理员账号，再提交受控导入。"); return; }
  if (!validateBeforePreview()) return;
  if (!form.source_system.trim() || !form.source_export_id.trim() || !form.authorization_scope_ref.trim()) {
    error.value = "请填写来源系统、来源导出编号和授权登记编号。";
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
  } catch (failure) { error.value = failure.message; } finally { submitting.value = false; }
}

async function loadConnectorDrafts() {
  if (!isSignedIn.value || loadingDrafts.value) return;
  loadingDrafts.value = true;
  try { connectorDrafts.value = await api.importConnectorDrafts(); } catch (failure) { draftError.value = failure.message; } finally { loadingDrafts.value = false; }
}

async function saveConnectorDraft() {
  draftError.value = "";
  draftMessage.value = "";
  if (!isSignedIn.value) { openLogin("请先登录管理员账号，再保存外部系统连接草稿。"); return; }
  if (!canSaveConnectorDraft.value || !selectedConnector.value) {
    draftError.value = "请依次选择连接器并填写连接名称、数据资源标识和授权登记编号。";
    return;
  }
  savingDraft.value = true;
  try {
    const saved = await api.createImportConnectorDraft({
      connector_key: selectedConnector.value.key,
      connection_name: connectorDraft.connection_name.trim(),
      upload_profile_key: connectorDraft.upload_profile_key,
      sync_mode: connectorDraft.sync_mode,
      authorization_method: connectorDraft.authorization_method,
      resource_reference: connectorDraft.resource_reference.trim(),
      authorization_scope_ref: connectorDraft.authorization_scope_ref.trim(),
      schedule_key: connectorDraft.schedule_key,
    });
    connectorDrafts.value = [saved, ...connectorDrafts.value.filter((item) => item.connector_draft_id !== saved.connector_draft_id)];
    draftMessage.value = saved.connection_state === "manual_export_ready" ? "连接草稿已保存。下一步可切换到“手动文件”上传该系统导出的 CSV。" : "连接草稿已保存，等待后续单独完成授权与字段映射后才能启用直连。";
    notify("外部数据源连接草稿已保存。", "success");
  } catch (failure) { draftError.value = failure.message; } finally { savingDraft.value = false; }
}

function startManualUploadFromConnector() {
  if (!selectedConnector.value) return;
  const profile = capabilities.value.manual_upload_profiles.find((item) => item.key === connectorDraft.upload_profile_key);
  if (profile) selectProfile(profile);
  form.source_system = selectedConnector.value.source_system;
  chooseEntryMode("manual");
  message.value = `已带入来源“${selectedConnector.value.display_name}”。请填写本次导出编号并上传 CSV。`;
}

async function loadCapabilities() {
  if (!isSignedIn.value || loadingCatalog.value) return;
  loadingCatalog.value = true;
  catalogError.value = "";
  try {
    capabilities.value = await api.importCapabilities();
    if (!capabilities.value.manual_upload_profiles.some((item) => item.key === activeProfileKey.value)) selectProfile(capabilities.value.manual_upload_profiles[0] || LOCAL_PROFILES[0]);
  } catch (failure) { catalogError.value = failure.message; } finally { loadingCatalog.value = false; }
}

function previewFacts(file) {
  return [
    { label: "字段映射", value: `${file.present_expected_field_count}/${file.expected_field_count}` },
    { label: "缺失字段", value: file.missing_field_count },
    { label: "额外字段", value: file.unexpected_field_count },
    { label: "抽样行数", value: `${file.sampled_row_count}${file.content_truncated ? "（片段已截断）" : ""}` },
  ];
}

watch(isSignedIn, (signedIn) => { if (signedIn) { loadCapabilities(); loadConnectorDrafts(); } });
onMounted(() => { loadCapabilities(); loadConnectorDrafts(); });
</script>

<template>
  <div class="view-root import">
    <AppCard eyebrow="数据导入" title="新建数据源" description="先确定数据如何进入 QA Core，再配置连接或提交文件。只有通过校验与发布门禁的数据版本才会进入问答。">
      <div class="import__mode-tabs" role="tablist" aria-label="数据入口方式">
        <button class="import__mode" :class="{ 'is-active': entryMode === 'manual' }" type="button" role="tab" :aria-selected="entryMode === 'manual'" @click="chooseEntryMode('manual')"><span>01</span><strong>手动文件</strong><small>现在可用 · 上传销量或库存 CSV</small></button>
        <button class="import__mode" :class="{ 'is-active': entryMode === 'connector' }" type="button" role="tab" :aria-selected="entryMode === 'connector'" @click="chooseEntryMode('connector')"><span>02</span><strong>外部系统</strong><small>保存连接计划 · 授权后可启用直连</small></button>
      </div>

      <section v-if="entryMode === 'manual'" class="import__workspace" aria-labelledby="manual-title">
        <ol class="import__steps" aria-label="手动文件流程">
          <li class="is-current"><span>1</span><div><strong>选择数据</strong><small>销量明细或库存快照</small></div></li>
          <li><span>2</span><div><strong>填写批次</strong><small>来源、日期和授权登记</small></div></li>
          <li><span>3</span><div><strong>预检并提交</strong><small>Worker 校验后发布</small></div></li>
        </ol>
        <div class="import__work-main">
          <header class="import__section-head"><div><p class="eyebrow">手动文件</p><h3 id="manual-title">上传一个可核验的数据批次</h3></div><AppTag tone="olive">可用</AppTag></header>
          <div class="import__profile-grid"><button v-for="profile in capabilities.manual_upload_profiles" :key="profile.key" class="import__profile" :class="{ 'is-selected': activeProfile.key === profile.key }" type="button" @click="selectProfile(profile)"><span><strong>{{ profile.display_name }}</strong><small>{{ profile.description }}</small></span><span class="import__profile-check">{{ activeProfile.key === profile.key ? "已选择" : "选择" }}</span></button></div>
          <form class="import__form" @submit.prevent="submit">
            <div class="import__form-head"><div><p class="eyebrow">批次配置</p><h3>{{ activeProfile.display_name }} · {{ activeProfile.schema_version }}</h3></div><span class="helper-text">预检不会保存文件或创建任务。</span></div>
            <div class="import__grid">
              <AppField label="导入方式" required><template #default="{ id }"><select :id="id" v-model="form.batch_type" @change="resetPreview"><option value="DAILY_PARTITION_SNAPSHOT">每日完整快照</option><option value="HISTORICAL_FULL">历史全量</option></select></template></AppField>
              <AppField label="来源系统" required hint="可以填写，也可从“外部系统”带入。"><template #default="{ id }"><input :id="id" v-model="form.source_system" maxlength="64" autocomplete="off" @input="resetPreview" /></template></AppField>
              <AppField label="来源导出编号" required hint="例如报表编号或导出批次号。"><template #default="{ id }"><input :id="id" v-model="form.source_export_id" maxlength="128" autocomplete="off" @input="resetPreview" /></template></AppField>
              <AppField label="授权登记编号" required><template #default="{ id }"><input :id="id" v-model="form.authorization_scope_ref" maxlength="128" autocomplete="off" @input="resetPreview" /></template></AppField>
              <AppField label="业务日期开始" :required="isDailySnapshot"><template #default="{ id }"><input :id="id" v-model="form.business_date_start" type="date" @input="resetPreview" /></template></AppField>
              <AppField label="业务日期结束" :required="isDailySnapshot" :hint="isDailySnapshot ? '每日完整快照必须与开始日期相同。' : ''"><template #default="{ id }"><input :id="id" v-model="form.business_date_end" type="date" @input="resetPreview" /></template></AppField>
            </div>
            <div class="import__files"><AppFileDrop v-for="slot in selectedFileSlots" :key="slot.kind" :label="slot.label" accept=".csv,text/csv" required :file="files[slot.kind]" :hint="slot.hint" @select="(file, fileError) => onFile(slot.kind, file, fileError)" /></div>
            <p class="helper-text">不要上传姓名、手机号、地址、订单备注、Cookie、Token、密码或 API Key。预检仅返回聚合质量结论。</p>
            <div class="import__actions"><AppButton variant="outline" :busy="previewing" @click="runPreview">预检映射与质量</AppButton><AppButton variant="primary" type="submit" :disabled="!canSubmit" :busy="submitting">{{ canSubmit ? "提交并开始处理" : "预检后提交并开始处理" }}</AppButton><span v-if="error" class="form-note form-note--error" role="alert">{{ error }}</span><span v-else-if="message" class="form-note">{{ message }}</span></div>
          </form>
        </div>
      </section>

      <section v-else class="import__workspace" aria-labelledby="connector-title">
        <ol class="import__steps" aria-label="外部系统流程">
          <li class="is-current"><span>1</span><div><strong>选择连接器</strong><small>按系统类别筛选</small></div></li>
          <li><span>2</span><div><strong>配置数据源</strong><small>资源、授权方案和节奏</small></div></li>
          <li><span>3</span><div><strong>保存计划</strong><small>授权与字段映射后再直连</small></div></li>
        </ol>
        <div class="import__work-main">
          <header class="import__section-head"><div><p class="eyebrow">外部系统</p><h3 id="connector-title">配置可追踪的连接计划</h3></div><AppTag tone="amber">授权后启用</AppTag></header>
          <p class="helper-text">此处保存来源、数据范围和同步意图，不收集任何凭据，也不测试连接。需要数据时仍可从系统导出 CSV，再切换到“手动文件”上传。</p>
          <div v-if="!isSignedIn" class="import__login-state"><p>登录管理员账号后，可以选择系统并保存连接草稿。</p><AppButton variant="primary" @click="openLogin('请先登录管理员账号，再配置外部数据源。')">管理员登录</AppButton></div>
          <p v-else-if="loadingCatalog" class="helper-text">正在加载连接器目录…</p>
          <p v-else-if="catalogError" class="form-note form-note--error">{{ catalogError }}</p>
          <div v-else class="import__connector-workbench">
            <section class="import__connector-catalog" aria-label="连接器目录">
              <label class="import__search"><span>查找系统</span><input v-model="connectorQuery" type="search" placeholder="例如：飞书、CRM、金蝶" /></label>
              <div class="import__filter-row" role="tablist" aria-label="连接器类别"><button v-for="category in connectorCategories" :key="category" :class="{ 'is-active': connectorCategory === category }" type="button" @click="connectorCategory = category">{{ category === 'all' ? '全部' : category }}</button></div>
              <div class="import__connector-list"><button v-for="connector in filteredConnectors" :key="connector.key" class="import__connector" :class="{ 'is-selected': selectedConnectorKey === connector.key }" type="button" @click="selectConnector(connector)"><span><strong>{{ connector.display_name }}</strong><small>{{ connector.category }} · {{ connector.transport }}</small></span><span aria-hidden="true">›</span></button><AppEmpty v-if="!filteredConnectors.length" icon="search" title="没有匹配的系统" description="尝试清除关键词或切换类别。" /></div>
            </section>
            <form class="import__connector-config" @submit.prevent="saveConnectorDraft">
              <template v-if="selectedConnector">
                <div class="import__selected-connector"><div><span class="eyebrow">已选择连接器</span><h4>{{ selectedConnector.display_name }}</h4><p>{{ selectedConnector.transport }}</p></div><AppTag tone="amber">待授权</AppTag></div>
                <div class="import__grid">
                  <AppField label="连接名称" required hint="用于区分同一系统的不同业务数据源。"><template #default="{ id }"><input :id="id" v-model="connectorDraft.connection_name" maxlength="128" autocomplete="off" placeholder="例如：华东库存日报" /></template></AppField>
                  <AppField label="数据类型" required><template #default="{ id }"><select :id="id" v-model="connectorDraft.upload_profile_key"><option v-for="profile in capabilities.manual_upload_profiles" :key="profile.key" :value="profile.key">{{ profile.display_name }}</option></select></template></AppField>
                  <AppField label="接入方式" required><template #default="{ id }"><select :id="id" v-model="connectorDraft.sync_mode"><option v-for="mode in selectedConnector.sync_modes" :key="mode.key" :value="mode.key">{{ mode.display_name }}{{ mode.availability === 'available' ? '' : ' · 需授权' }}</option></select></template></AppField>
                  <AppField label="授权方案" required hint="这里只登记方案，不填写凭据。"><template #default="{ id }"><select :id="id" v-model="connectorDraft.authorization_method"><option v-for="method in selectedConnector.auth_methods" :key="method.key" :value="method.key">{{ method.display_name }}</option></select></template></AppField>
                  <AppField label="数据资源标识" required :hint="selectedConnector.resource_reference_hint"><template #default="{ id }"><input :id="id" v-model="connectorDraft.resource_reference" maxlength="128" autocomplete="off" placeholder="例如：库存日报表" /></template></AppField>
                  <AppField label="更新节奏" required><template #default="{ id }"><select :id="id" v-model="connectorDraft.schedule_key"><option v-for="schedule in selectedConnector.schedules" :key="schedule.key" :value="schedule.key">{{ schedule.display_name }}</option></select></template></AppField>
                  <AppField label="授权登记编号" required hint="记录数据用途和授权范围；不填写 OAuth、Token 或密码。"><template #default="{ id }"><input :id="id" v-model="connectorDraft.authorization_scope_ref" maxlength="128" autocomplete="off" placeholder="例如：operations-local-use-v2" /></template></AppField>
                </div>
                <div class="import__config-note" :class="{ 'is-ready': selectedSyncMode?.availability === 'available' }"><strong>{{ selectedSyncMode?.availability === 'available' ? '当前可执行方式' : '后续启用方式' }}</strong><span>{{ selectedSyncMode?.availability === 'available' ? '保存后可带入来源系统，继续上传该系统导出的 CSV。' : '草稿会保存，但在授权、字段映射、权限范围和连通性测试完成前不会发起同步。' }}</span></div>
                <div class="import__actions"><AppButton variant="outline" type="button" @click="startManualUploadFromConnector">使用该来源上传 CSV</AppButton><AppButton variant="primary" type="submit" :disabled="!canSaveConnectorDraft" :busy="savingDraft">保存连接草稿</AppButton><span v-if="draftError" class="form-note form-note--error" role="alert">{{ draftError }}</span><span v-else-if="draftMessage" class="form-note">{{ draftMessage }}</span></div>
              </template>
              <AppEmpty v-else icon="import" title="先从左侧选择一个系统" description="选择后会显示该系统支持的授权方案、接入方式、数据资源与更新节奏。" />
            </form>
          </div>
          <section class="import__saved-drafts" aria-labelledby="saved-draft-title">
            <div class="import__section-head"><div><p class="eyebrow">已保存</p><h3 id="saved-draft-title">连接草稿</h3></div><span class="helper-text">仅显示非敏感摘要</span></div>
            <p v-if="loadingDrafts" class="helper-text">正在读取连接草稿…</p>
            <p v-else-if="draftError && !selectedConnector" class="form-note form-note--error">{{ draftError }}</p>
            <div v-else-if="connectorDrafts.length" class="import__draft-list"><article v-for="draft in connectorDrafts" :key="draft.connector_draft_id" class="import__draft"><div><strong>{{ draft.connection_name }}</strong><p>{{ draft.connector_key }} · {{ draft.upload_profile_key }} · {{ draft.sync_mode }}</p></div><AppTag :tone="draft.connection_state === 'manual_export_ready' ? 'olive' : 'amber'">{{ draft.connection_state === 'manual_export_ready' ? '可导出上传' : '等待授权' }}</AppTag></article></div>
            <AppEmpty v-else icon="import" title="尚未保存连接草稿" description="配置一个系统来源后，保存的计划会显示在这里。" />
          </section>
        </div>
      </section>
    </AppCard>

    <AppCard v-if="entryMode === 'manual'" eyebrow="预检结果" title="字段映射与质量结论" description="dry-run 结论：不保存文件、不创建批次、不发布数据版本。">
      <div v-if="preview" class="preview"><div class="preview__verdict" :class="preview.valid ? 'is-ok' : 'is-blocked'"><AppTag :tone="preview.valid ? 'olive' : 'brick'">{{ preview.valid ? "预检通过" : "预检未通过" }}</AppTag><span class="helper-text">{{ preview.publish_checkpoint }}</span></div><ul v-if="preview.quality_checks?.length" class="preview__checks"><li v-for="check in preview.quality_checks" :key="check">{{ check }}</li></ul><article v-for="file in preview.file_results" :key="file.entity_kind" class="preview__file"><header><strong>{{ file.entity_kind }}</strong><AppTag tone="outline">{{ file.preview_state }}</AppTag></header><AppFacts :items="previewFacts(file)" /></article></div>
      <AppEmpty v-else icon="import" title="尚未预检" description="选择文件后点击“预检映射与质量”，这里会显示字段映射数量、缺失字段与抽样结论。" />
    </AppCard>
  </div>
</template>

<style scoped>
.import { display: grid; gap: var(--space-5); }
.import__mode-tabs { display: flex; gap: var(--space-1); width: fit-content; max-width: 100%; padding: 4px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface-warm); }
.import__mode { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 0 var(--space-2); min-width: 238px; padding: 9px var(--space-3); border: 1px solid transparent; border-radius: var(--radius-sm); background: transparent; color: var(--ink-soft); text-align: left; cursor: pointer; }
.import__mode:hover { background: var(--surface); color: var(--ink); }
.import__mode.is-active { border-color: var(--line); background: var(--surface); color: var(--ink); box-shadow: var(--shadow-hair); }
.import__mode > span { grid-row: span 2; color: var(--clay-deep); font-size: var(--text-xs); font-weight: 750; line-height: 1.6; }
.import__mode strong { font-size: var(--text-base); }
.import__mode small { margin-top: 1px; color: var(--ink-muted); font-size: var(--text-xs); }
.import__workspace { display: grid; gap: var(--space-5); padding-top: var(--space-5); }
.import__steps { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-4); margin: 0; padding: 0 0 var(--space-4); border-bottom: 1px solid var(--line-soft); }
.import__steps li { display: flex; align-items: flex-start; gap: var(--space-3); min-width: 0; color: var(--ink-muted); }
.import__steps li > span { display: grid; flex: 0 0 auto; place-items: center; width: 24px; height: 24px; border: 1px solid var(--line-strong); border-radius: 50%; color: var(--ink-muted); font-size: var(--text-xs); font-weight: 700; }
.import__steps li.is-current { color: var(--ink); }
.import__steps li.is-current > span { border-color: var(--clay); background: var(--clay); color: var(--ink-inverse); }
.import__steps strong, .import__steps small { display: block; }
.import__steps strong { font-size: var(--text-sm); }
.import__steps small { margin-top: 2px; color: var(--ink-muted); font-size: var(--text-xs); line-height: var(--leading-snug); }
.import__work-main, .import__form, .import__saved-drafts { display: grid; gap: var(--space-4); }
.import__section-head, .import__form-head, .import__selected-connector { display: flex; align-items: flex-start; justify-content: space-between; gap: var(--space-4); }
.import__section-head h3, .import__form-head h3, .import__selected-connector h4 { margin: var(--space-1) 0 0; font-size: var(--text-lg); }
.import__profile-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: var(--space-3); }
.import__profile { display: flex; align-items: center; justify-content: space-between; gap: var(--space-4); min-height: 108px; padding: var(--space-4); border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); color: var(--ink); text-align: left; cursor: pointer; }
.import__profile:hover { border-color: var(--clay-line); background: var(--surface-hover); }
.import__profile.is-selected { border-color: var(--clay); background: var(--clay-soft); }
.import__profile strong, .import__profile small { display: block; }
.import__profile small { margin-top: var(--space-1); color: var(--ink-muted); font-size: var(--text-sm); line-height: var(--leading-snug); }
.import__profile-check { flex: 0 0 auto; color: var(--clay-deep); font-size: var(--text-sm); font-weight: 700; }
.import__form { padding-top: var(--space-5); border-top: 1px solid var(--line-soft); }
.import__grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--space-4); align-items: start; }
/* 每个字段预留同样的标签、控件、说明行，避免提示文本把相邻控件推离基线。 */
.import__grid :deep(.field) { grid-template-rows: 20px 44px minmax(38px, auto); gap: var(--space-2); }
.import__grid :deep(.field__label) { min-height: 20px; }
.import__grid :deep(.field__control) { align-self: start; }
.import__grid :deep(.field__note) { min-height: 38px; }
.import__files { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: var(--space-3); }
.import__actions { display: flex; align-items: center; gap: var(--space-3); flex-wrap: wrap; padding-top: var(--space-3); border-top: 1px solid var(--line-soft); }
.form-note { flex: 1 1 260px; color: var(--ink-muted); font-size: var(--text-sm); line-height: var(--leading-snug); }
.form-note--error { color: var(--brick); }
.import__login-state { display: flex; align-items: center; justify-content: space-between; gap: var(--space-4); padding: var(--space-4); border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface-warm); }
.import__login-state p { color: var(--ink-soft); }
.import__connector-workbench { display: grid; grid-template-columns: minmax(235px, .78fr) minmax(0, 1.22fr); border: 1px solid var(--line); border-radius: var(--radius); overflow: hidden; background: var(--surface); }
.import__connector-catalog { display: grid; align-content: start; gap: var(--space-3); padding: var(--space-4); border-right: 1px solid var(--line); background: var(--surface-warm); }
.import__search { display: grid; gap: var(--space-1); color: var(--ink-soft); font-size: var(--text-sm); font-weight: 650; }
.import__search input { min-height: 38px; padding: 0 var(--space-3); border: 1px solid var(--line-strong); border-radius: var(--radius-sm); background: var(--surface); color: var(--ink); font: inherit; }
.import__filter-row { display: flex; gap: var(--space-1); flex-wrap: wrap; }
.import__filter-row button { padding: 5px 8px; border: 0; border-radius: var(--radius-sm); background: transparent; color: var(--ink-muted); font-size: var(--text-sm); cursor: pointer; }
.import__filter-row button:hover, .import__filter-row button.is-active { background: var(--clay-soft); color: var(--clay-deep); }
.import__connector-list { display: grid; gap: var(--space-2); max-height: 460px; overflow: auto; padding-right: 2px; }
.import__connector { display: flex; align-items: center; justify-content: space-between; gap: var(--space-2); padding: var(--space-3); border: 1px solid transparent; border-radius: var(--radius-sm); background: transparent; color: var(--ink); text-align: left; cursor: pointer; }
.import__connector:hover { border-color: var(--line-strong); background: var(--surface); }
.import__connector.is-selected { border-color: var(--clay); background: var(--clay-soft); }
.import__connector strong, .import__connector small { display: block; }
.import__connector small { margin-top: 3px; color: var(--ink-muted); font-size: 12px; line-height: var(--leading-snug); }
.import__connector-config { display: grid; align-content: start; gap: var(--space-4); min-height: 490px; padding: var(--space-5); }
.import__selected-connector p { margin-top: 2px; color: var(--ink-muted); font-size: var(--text-sm); }
.import__config-note { display: grid; gap: 3px; padding: var(--space-3) var(--space-4); border-left: 3px solid var(--amber); background: var(--amber-soft); color: var(--ink-soft); font-size: var(--text-sm); line-height: var(--leading-snug); }
.import__config-note.is-ready { border-left-color: var(--olive); background: var(--olive-soft); }
.import__saved-drafts { margin-top: var(--space-5); padding-top: var(--space-5); border-top: 1px solid var(--line-soft); }
.import__draft-list { display: grid; gap: var(--space-2); }
.import__draft { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); padding: var(--space-3) var(--space-4); border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--surface-warm); }
.import__draft p { margin-top: 3px; color: var(--ink-muted); font-size: var(--text-sm); }
.preview { display: grid; gap: var(--space-4); }
.preview__verdict { display: flex; align-items: center; gap: var(--space-3); flex-wrap: wrap; padding: var(--space-3) var(--space-4); border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface-warm); }
.preview__verdict.is-ok { border-color: var(--olive-line); background: var(--olive-soft); }
.preview__verdict.is-blocked { border-color: var(--brick-line); background: var(--brick-soft); }
.preview__checks { display: grid; gap: var(--space-2); padding: var(--space-3) var(--space-4); border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); color: var(--ink-soft); font-size: var(--text-sm); }
.preview__checks li { position: relative; padding-left: var(--space-4); }
.preview__checks li::before { content: ""; position: absolute; left: 0; top: 8px; width: 5px; height: 5px; border-radius: 50%; background: var(--clay); }
.preview__file { display: grid; gap: var(--space-3); padding: var(--space-4); border: 1px solid var(--line); border-radius: var(--radius); background: var(--surface); }
.preview__file header { display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); }
@media (max-width: 1100px) { .import__grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } .import__connector-workbench { grid-template-columns: 1fr; } .import__connector-catalog { border-right: 0; border-bottom: 1px solid var(--line); } .import__connector-list { max-height: 260px; } }
@media (max-width: 620px) { .import__mode-tabs, .import__steps, .import__grid { width: 100%; grid-template-columns: 1fr; } .import__mode { min-width: 0; } .import__steps { gap: var(--space-3); } .import__login-state, .import__draft, .import__section-head, .import__form-head, .import__selected-connector { align-items: flex-start; flex-direction: column; } .import__connector-config { padding: var(--space-4); } }
</style>

-->

<!-- 外部数据接入只管理 API 连接与同步；所有手工操作位于商品页。 -->
<script setup>
import {computed,onMounted,onBeforeUnmount,reactive,ref,watch} from 'vue';
import ExternalCreativeConnection from '../components/creative/ExternalCreativeConnection.vue';
import {api} from '../api/client.js';
import {appState,notify,setView} from '../state/app.js';
import {catalogChanged,openCatalogBatch} from '../state/catalog-workspace.js';
import AppCard from '../components/ui/AppCard.vue';
import AppButton from '../components/ui/AppButton.vue';
import AppField from '../components/ui/AppField.vue';
import AppTag from '../components/ui/AppTag.vue';
import AppEmpty from '../components/ui/AppEmpty.vue';
import AppDialog from '../components/ui/AppDialog.vue';
const capabilities=ref({connectors:[],datasets:[]}),connections=ref([]),loading=ref(false),error=ref(''),busy=ref(''),query=ref(''),selected=ref(''),records=ref(null),recordConnection=ref(null);
const form=reactive({connection_name:'',resource_reference:'',authorization_method:'',authorization_scope_ref:'',sync_mode:'api_poll'});
let epochSequence=0,timer,disposed=false;
const connectorDrafts=new Map();
const connector=computed(()=>capabilities.value.connectors.find(c=>c.key===selected.value));
const filtered=computed(()=>capabilities.value.connectors.filter(c=>`${c.display_name} ${c.category}`.toLowerCase().includes(query.value.toLowerCase())));
const canSave=computed(()=>connector.value&&form.connection_name.trim()&&form.resource_reference.trim()&&form.authorization_method&&form.authorization_scope_ref.trim()&&!busy.value);
const labels={configured:'待测试',connected:'已连接',syncing:'同步中',error:'连接异常'};
function label(row){return row.mode==='real'&&row.state==='configured'?'待授权':labels[row.state]||row.state;}
async function refresh(){
 const current=++epochSequence,epoch=appState.authEpoch;loading.value=true;error.value='';
 try{const [caps,rows]=await Promise.all([api.externalCapabilities(),api.externalConnections()]);if(current!==epochSequence||epoch!==appState.authEpoch||disposed)return;capabilities.value=caps;connections.value=rows;if(!selected.value)choose(caps.connectors[0]);}
 catch(failure){if(current===epochSequence&&epoch===appState.authEpoch)error.value=failure.message;}
 finally{if(current===epochSequence)loading.value=false;schedule();}
}
// 原代码：function choose(row){if(!row||busy.value)return;selected.value=row.key;Object.assign(form,{connection_name:row.display_name+' · 商品',resource_reference:row.category==='演示'?'catalog-v1':'',authorization_method:row.auth_methods[0]?.key||'',authorization_scope_ref:row.category==='演示'?'public-synthetic':'',sync_mode:row.sync_modes[0]?.key||'api_poll'});}
// 原切换平台直接重建表单；保留每个平台本次登录的独立草稿。
function choose(row){if(!row||busy.value||row.key===selected.value)return;if(selected.value)connectorDrafts.set(selected.value,{...form});selected.value=row.key;Object.assign(form,connectorDrafts.get(row.key)||{connection_name:row.display_name+' · 商品',resource_reference:row.category==='演示'?'catalog-v1':'',authorization_method:row.auth_methods[0]?.key||'',authorization_scope_ref:row.category==='演示'?'public-synthetic':'',sync_mode:row.sync_modes[0]?.key||'api_poll'});}
async function save(){if(!canSave.value)return;busy.value='save';error.value='';const epoch=appState.authEpoch;try{await api.createExternalConnection({...form,connector_key:selected.value,upload_profile_key:'product_catalog',schedule_key:'manual'});if(epoch!==appState.authEpoch)return;notify('连接配置已保存，请测试连接。','success');await refresh();}catch(failure){if(epoch===appState.authEpoch)error.value=failure.message;}finally{if(epoch===appState.authEpoch)busy.value='';}}
async function action(row,kind){if(busy.value)return;const epoch=appState.authEpoch;busy.value=row.connection_id;error.value='';try{if(kind==='test'){const result=await api.testExternalConnection(row.connection_id);if(epoch===appState.authEpoch)notify('连接验证通过，可读取 '+result.product_count+' 个商品'+(result.mode==='demo'?'（演示数据）。':'。'),'success');}else{await api.syncExternalConnection(row.connection_id);if(epoch===appState.authEpoch)notify('同步已提交，发布成功后自动更新商品。','success');}if(epoch===appState.authEpoch)await refresh();}catch(failure){if(epoch===appState.authEpoch){error.value=failure.message;try{const rows=await api.externalConnections();if(epoch===appState.authEpoch)connections.value=rows;}catch{} }}finally{if(epoch===appState.authEpoch)busy.value='';}}
async function switchVersion(row){if(busy.value)return;busy.value=row.connection_id;error.value='';const epoch=appState.authEpoch;try{await api.externalDemoVersion(row.connection_id,row.resource_reference==='catalog-v1'?'catalog-v2':'catalog-v1');if(epoch===appState.authEpoch)await refresh();}catch(failure){if(epoch===appState.authEpoch)error.value=failure.message;}finally{if(epoch===appState.authEpoch)busy.value='';}}
async function history(row){const epoch=appState.authEpoch;try{const result=await api.externalHistory(row.connection_id);if(epoch===appState.authEpoch){recordConnection.value=row;records.value=result;}}catch(failure){if(epoch===appState.authEpoch)error.value=failure.message;}}
function schedule(){clearTimeout(timer);if(disposed||document.hidden||appState.view!=='import'||!connections.value.some(row=>row.state==='syncing'))return;timer=setTimeout(async()=>{const epoch=appState.authEpoch;try{const rows=await api.externalConnections();if(epoch!==appState.authEpoch||disposed)return;const completed=rows.some(row=>row.state==='connected'&&connections.value.some(old=>old.connection_id===row.connection_id&&old.state==='syncing'));connections.value=rows;if(completed)catalogChanged();}catch(failure){if(epoch===appState.authEpoch)error.value=failure.message;}schedule();},1500);}
// 原页面只在首次打开读取连接；恢复可见时重新读取同步状态。
function resumeConnections(){if(!document.hidden&&appState.view==='import')refresh();}
onMounted(()=>{document.addEventListener('visibilitychange',resumeConnections);refresh();});watch(()=>appState.view,view=>{if(view==='import')refresh();else clearTimeout(timer);});watch(()=>appState.authEpoch,()=>{epochSequence++;clearTimeout(timer);connectorDrafts.clear();selected.value='';Object.assign(form,{connection_name:'',resource_reference:'',authorization_method:'',authorization_scope_ref:'',sync_mode:'api_poll'});connections.value=[];records.value=null;busy.value='';});onBeforeUnmount(()=>{disposed=true;epochSequence++;clearTimeout(timer);document.removeEventListener('visibilitychange',resumeConnections);});
defineExpose({refresh});
const connectionSection = ref("business");
</script>
<template>
 <div class="view-root external">
  <!-- 原广告连接与业务连接纵向堆叠：<ExternalCreativeConnection /> -->
  <nav class="creative-tabs external__tabs" aria-label="外部接入类型"><button type="button" :aria-selected="connectionSection==='business'" @click="connectionSection='business'">业务数据</button><button type="button" :aria-selected="connectionSection==='creative'" @click="connectionSection='creative'">创作与投放</button></nav>
  <ExternalCreativeConnection v-show="connectionSection==='creative'" />
  <div v-show="connectionSection==='business'" class="external__business">
  <div class="external__intro"><p>连接外部系统，校验并发布数据后自动更新商品。手工新增和文件上传都在商品页完成。</p><AppButton variant="outline" size="sm" @click="setView('catalog')">前往商品</AppButton></div>
  <p v-if="error" role="alert" class="form-note form-note--error">{{error}}</p>
  <AppCard title="外部 API 连接"><template #actions><AppButton size="sm" :busy="loading" @click="refresh">刷新</AppButton></template>
   <div class="external__workbench"><aside class="external__providers"><label><span class="sr-only">搜索外部系统</span><input v-model="query" aria-label="搜索外部系统" placeholder="搜索系统，例如飞书、ERP"></label><button v-for="item in filtered" :key="item.key" :class="{'is-selected':selected===item.key}" @click="choose(item)"><strong>{{item.display_name}}</strong><small>{{item.category}} · {{item.availability==='available'?'可演示同步':'需配置适配器及授权'}}</small></button><AppEmpty v-if="!filtered.length" title="没有匹配的系统"/></aside>
    <form v-if="connector" class="external__config" @submit.prevent="save"><header><div><h3>{{connector.display_name}}</h3><p>{{connector.transport}}</p></div><AppTag :tone="connector.category==='演示'?'amber':'neutral'">{{connector.category==='演示'?'演示数据':'待授权'}}</AppTag></header>
     <fieldset :disabled="Boolean(busy)"><div class="external__fields"><AppField label="连接名称" required><template #default="{id}"><input :id="id" v-model="form.connection_name" maxlength="128"></template></AppField><AppField label="同步目标"><template #default="{id}"><input :id="id" value="商品资料 → 商品" readonly></template></AppField><AppField label="数据资源标识" required :hint="connector.resource_reference_hint"><template #default="{id}"><input :id="id" v-model="form.resource_reference" maxlength="128" :placeholder="connector.category==='演示'?'catalog-v1':'表格、店铺或资源 ID'"></template></AppField><AppField label="接入方式"><template #default="{id}"><select :id="id" v-model="form.sync_mode"><option v-for="mode in connector.sync_modes" :key="mode.key" :value="mode.key">{{mode.display_name}}</option></select></template></AppField><AppField label="授权方式"><template #default="{id}"><select :id="id" v-model="form.authorization_method"><option v-for="method in connector.auth_methods" :key="method.key" :value="method.key">{{method.display_name}}</option></select></template></AppField><AppField label="授权登记编号" required hint="登记数据用途与授权范围；此处不填写密码或 Token。"><template #default="{id}"><input :id="id" v-model="form.authorization_scope_ref" maxlength="128"></template></AppField></div></fieldset>
     <p class="external__note">{{connector.category==='演示'?'本机模拟 API 用于验证完整同步流程。切换 catalog-v1 / catalog-v2 可演示商品新增与更新。':'保存配置不代表已连通。完成平台适配器和授权后，才能测试连接及同步；真实接口失败不会返回演示数据。'}}</p><div><AppButton variant="primary" type="submit" :disabled="!canSave" :busy="busy==='save'">保存连接</AppButton></div>
    </form></div>
  </AppCard>
  <AppCard title="已配置连接"><div v-if="connections.length" class="external__connections"><article v-for="row in connections" :key="row.connection_id"><header><div><strong>{{row.connection_name}}</strong><small>{{row.mode==='demo'?'演示 API':'外部系统'}} · {{row.resource_reference}}</small></div><AppTag :tone="row.state==='connected'?'olive':row.state==='error'?'brick':'amber'">{{label(row)}}{{row.mode==='demo'?' · 演示':''}}</AppTag></header><p v-if="row.last_success_at">最近成功同步：{{new Date(row.last_success_at).toLocaleString('zh-CN')}}</p><p v-else>尚无成功发布记录。</p><p v-if="row.error" class="form-note form-note--error">{{row.error}}</p><div class="external__actions"><AppButton size="sm" :disabled="Boolean(busy)||row.state==='syncing'" @click="action(row,'test')">测试连接</AppButton><AppButton variant="primary" size="sm" :disabled="Boolean(busy)||!row.tested_at||row.state==='syncing'" @click="action(row,'sync')">开始同步</AppButton><AppButton variant="ghost" size="sm" @click="history(row)">同步记录</AppButton><AppButton v-if="row.mode==='demo'" variant="ghost" size="sm" :disabled="Boolean(busy)||row.state==='syncing'" @click="switchVersion(row)">切换演示版本</AppButton></div></article></div><AppEmpty v-else title="尚未配置外部连接" description="选择系统并保存配置，然后验证连接。"/></AppCard>
  </div>
  <AppDialog :open="Boolean(records)" title="同步记录" :description="recordConnection?.connection_name||''" width="680px" @close="records=null"><div class="external__history"><article v-for="record in records" :key="record.sync_id"><strong>{{{completed:'已发布',failed:'未发布',pending:'等待处理',processing:'处理中',validating:'校验中',indexing:'发布核验'}[record.task_state]||record.state}}</strong><p>{{record.remote_version||'未读取版本'}} · {{new Date(record.started_at).toLocaleString('zh-CN')}}</p><p v-if="record.error" role="alert">{{record.error}}</p><p v-if="record.summary">新增 {{record.summary.created||0}} 个 / 更新 {{record.summary.updated||0}} 个</p><AppButton v-if="record.task_state==='completed'" variant="outline" size="sm" @click="records=null;openCatalogBatch(record.batch_id)">查看商品</AppButton></article><AppEmpty v-if="records?.length===0" title="暂无同步记录"/></div></AppDialog>
 </div>
</template>
<style scoped>
.external{gap:20px}.external__intro{display:flex;gap:18px;align-items:center;justify-content:space-between}.external__intro p{font-size:12px;color:var(--ink-muted);margin:0;line-height:1.7}.external__workbench{display:grid;grid-template-columns:240px minmax(0,1fr);gap:22px}.external__providers{display:grid;align-content:start;gap:8px;max-height:560px;overflow:auto}.external__providers input{width:100%;padding:9px;border:1px solid var(--line);background:var(--paper);color:var(--ink);border-radius:5px;margin-bottom:8px}.external__providers button{text-align:left;padding:12px;border:1px solid transparent;border-radius:5px}.external__providers button.is-selected{border-color:var(--seal-line);background:var(--seal-wash)}.external__providers strong{display:block;font-size:12px;font-weight:500}.external__providers small{display:block;margin-top:5px;color:var(--ink-muted);font-size:10px;line-height:1.5}.external__config{display:grid;gap:18px;align-content:start}.external__config header,.external__connections header{display:flex;justify-content:space-between;gap:18px}.external__config header,.external__connections header{align-items:flex-start}.external__config h3{font-size:17px;margin:0 0 5px;font-weight:500}.external__config header p{margin:0;font-size:11px;color:var(--ink-muted)}.external__config fieldset{border:0;margin:0;padding:0}.external__fields{display:grid;grid-template-columns:1fr 1fr;gap:18px}.external__note{padding:12px;border:1px solid var(--line);border-radius:5px;line-height:1.7;color:var(--ink-muted);font-size:12px;margin:0}.external__connections{display:grid;gap:16px}.external__connections article{padding:16px;border:1px solid var(--line);border-radius:6px}.external__connections strong{font-size:14px;font-weight:500}.external__connections small{display:block;color:var(--ink-muted);font-size:11px;margin-top:6px}.external__connections p,.external__history p{font-size:12px;color:var(--ink-muted);line-height:1.6;margin:12px 0}.external__actions{display:flex;gap:10px;flex-wrap:wrap;margin-top:14px}.external__history article{padding:12px 0;border-bottom:1px solid var(--line)}@media(max-width:1000px){.external__workbench{grid-template-columns:180px 1fr}.external__fields{grid-template-columns:1fr}}@media(max-width:650px){.external__workbench{grid-template-columns:1fr}.external__providers{max-height:220px}.external__intro{align-items:flex-start;flex-direction:column}.external__actions{gap:6px}}
</style>
