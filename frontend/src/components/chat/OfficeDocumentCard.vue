<script setup>
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { downloadOfficeFile } from "../../api/client.js";
import { appState } from "../../state/app.js";
import { formatTime } from "../../state/session.js";
import { saveOfficeBlob } from "../../state/office-documents.js";
import AppIcon from "../ui/AppIcon.vue";
const props = defineProps({ document: { type: Object, required: true } });
const emit = defineEmits(["regenerate"]);
const busy = ref(""), error = ref(""), message = ref(""), expired = ref(false);
const timeExpired = ref(false);
let expiryTimer;
function scheduleExpiry() {
  clearTimeout(expiryTimer);
  const remaining = Date.parse(props.document.expires_at) - Date.now();
  timeExpired.value = Number.isFinite(remaining) && remaining <= 0;
  if (Number.isFinite(remaining) && remaining > 0) expiryTimer = setTimeout(() => { timeExpired.value = true; }, Math.min(remaining + 1, 2147483647));
}
scheduleExpiry();
watch(() => props.document.id, () => { controller?.abort(); expired.value = false; error.value = ""; scheduleExpiry(); });
const rowCount = computed(() => (props.document.tables || []).reduce((sum, table) => sum + table.total_rows, 0));
let controller = null, disposed = false;
async function download(format) {
  if (busy.value || disposed || timeExpired.value) return;
  const owner = appState.signedInUserId, epoch = appState.authEpoch, id = props.document.id;
  if (!owner) return;
  const request = new AbortController();
  controller = request; busy.value = format; error.value = ""; message.value = "";
  const owns = () => !disposed && owner === appState.signedInUserId && epoch === appState.authEpoch && id === props.document.id;
  try {
    const file = await downloadOfficeFile(id, format, { signal: request.signal });
    if (!owns()) return;
    saveOfficeBlob(file.blob, file.filename);
    message.value = (format === "xlsx" ? "Excel" : "PDF") + " 已开始下载。";
  } catch (failure) {
    if (!owns() || failure.name === "AbortError") return;
    expired.value = failure.status === 410;
    error.value = failure.message || "文件下载失败，请重试。";
  } finally {
    if (controller === request) { controller = null; busy.value = ""; }
  }
}
watch(() => appState.authEpoch, () => controller?.abort(), { flush: "sync" });
onBeforeUnmount(() => { disposed = true; controller?.abort(); clearTimeout(expiryTimer); });
</script>
<template>
  <section class="office-card" aria-label="生成的办公文件">
    <div class="office-card__heading"><AppIcon name="book" :size="22" /><div><strong>{{ document.title }}</strong><span>{{ document.kind === "template" ? "空白模板" : "数据快照" }} · {{ rowCount }} 行</span></div></div>
    <div class="office-card__actions">
      <button type="button" :disabled="Boolean(busy) || expired || timeExpired" @click="download('xlsx')">{{ busy === 'xlsx' ? '下载中…' : '下载 Excel' }}</button>
      <button type="button" :disabled="Boolean(busy) || expired || timeExpired" @click="download('pdf')">{{ busy === 'pdf' ? '下载中…' : '下载 PDF' }}</button>
      <button v-if="expired || timeExpired" type="button" @click="emit('regenerate')">重新生成文件</button>
    </div>
    <p v-if="error" class="office-card__error" role="alert">{{ error }}</p>
    <p v-else-if="message" class="office-card__status" role="status">{{ message }}</p>
    <details class="office-card__preview"><summary>预览数据</summary><div v-for="(table, index) in document.tables || []" :key="index" class="office-card__table">
      <p>{{ table.title }}<span v-if="table.total_rows > table.rows.length"> · 显示前 {{ table.rows.length }} 行，共 {{ table.total_rows }} 行；下载包含全部行</span></p>
      <div class="office-card__scroll" tabindex="0" :aria-label="table.title + '表格'"><table><thead><tr><th v-for="(column, columnIndex) in table.columns" :key="columnIndex" scope="col">{{ column }}</th></tr></thead><tbody><tr v-for="(row, rowIndex) in table.rows" :key="rowIndex"><td v-for="(cell, cellIndex) in row" :key="cellIndex">{{ cell ?? '' }}</td></tr></tbody></table></div>
    </div></details>
    <small class="office-card__retention">{{ document.expires_at ? '到期：' + formatTime(document.expires_at) : '文件保留 30 分钟' }}；到期、容量淘汰或服务重启后可重新生成。</small>
  </section>
</template>
<style scoped>
.office-card { margin-top: 16px; padding: 18px; min-width: 0; border: 1px solid var(--line); border-radius: 10px; background: var(--surface-warm); }
.office-card__heading { display: flex; gap: 12px; align-items: center; color: var(--seal-deep); }
.office-card__heading > div { display: grid; gap: 4px; min-width: 0; }
.office-card__heading strong { color: var(--ink); font-size: 15px; overflow-wrap: anywhere; }
.office-card__heading span,.office-card__retention { color: var(--ink-muted); font-size: 12px; line-height: 1.6; }
.office-card__actions { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 14px; }
.office-card__actions button { min-height: 34px; padding: 6px 12px; border: 1px solid var(--line); border-radius: 6px; background: var(--surface); color: var(--ink); font-size: 13px; }
.office-card__actions button:hover { border-color: var(--seal-line); color: var(--seal-deep); }
.office-card__actions button:focus-visible { outline: 2px solid var(--seal); outline-offset: 3px; }
.office-card__actions button:disabled { opacity: .5; cursor: not-allowed; }
.office-card__preview { margin-top: 14px; font-size: 13px; }
.office-card__preview summary { cursor: pointer; color: var(--ink-soft); }
.office-card__table { margin-top: 12px; min-width: 0; }
.office-card__table p { color: var(--ink-muted); font-size: 12px; margin-bottom: 8px; }
.office-card__scroll { overflow: auto; max-height: 320px; }
.office-card__scroll table { border-collapse: collapse; width: 100%; }
.office-card__scroll th,.office-card__scroll td { padding: 8px 10px; border: 1px solid var(--line-soft); min-width: 90px; font-size: 13px; text-align: left; white-space: pre-wrap; overflow-wrap: anywhere; max-width: 320px; }
.office-card__scroll th { background: var(--surface-sunk); color: var(--ink-soft); }
.office-card__error,.office-card__status { margin-top: 10px; font-size: 13px; line-height: 1.7; overflow-wrap: anywhere; }
.office-card__error { color: var(--brick); }.office-card__status { color: var(--ink-soft); }
.office-card__retention { display: block; margin-top: 12px; }
</style>
