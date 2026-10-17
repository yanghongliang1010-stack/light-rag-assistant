<script setup>
import DemoDataPanel from "../ui/DemoDataPanel.vue";
import { computed, onMounted, onBeforeUnmount, ref, watch } from "vue";
import { appState, notify } from "../../state/app.js";
import { getCreativeService } from "../../services/creative/index.js";
import {
  RUN_LABELS,
  STEP_LABELS,
  money,
} from "../../services/creative/contract.js";
import AppDialog from "../ui/AppDialog.vue";
import AppButton from "../ui/AppButton.vue";
import AssetPreview from "./AssetPreview.vue";
const props = defineProps({
  domain: { type: String, default: "" },
  compact: Boolean,
});
const emit = defineEmits(["changed"]);
const runs = ref([]),
  assets = ref([]),
  error = ref(""),
  selected = ref(""),
  busy = ref(false),
  service = ref(null);
let timer,
  disposed = false,
  sequence = 0;
const detail = computed(() => runs.value.find((r) => r.id === selected.value));
const query = ref(""),
  statusFilter = ref(""),
  page = ref(0);
const filtered = computed(() =>
  runs.value.filter(
    (r) =>
      (!statusFilter.value || r.state === statusFilter.value) &&
      `${r.name} ${r.input.product_name}`.includes(query.value),
  ),
);
const visibleRuns = computed(() =>
  filtered.value.slice(
    page.value * (props.compact ? 4 : 10),
    (page.value + 1) * (props.compact ? 4 : 10),
  ),
);
watch([query, statusFilter], () => {
  page.value = 0;
});
const results = computed(() =>
  assets.value.filter((a) => detail.value?.result_asset_ids.includes(a.id)),
);
async function refresh() {
  const token = ++sequence,
    epoch = appState.authEpoch;
  try {
    const s = await getCreativeService(),
      rows = await s.listRuns(),
      snapshot = await s.snapshot();
    if (disposed || token !== sequence || epoch !== appState.authEpoch) return;
    runs.value = rows.filter((r) => !props.domain || r.domain === props.domain);
    assets.value = snapshot.assets;
    service.value = s;
    error.value = "";
  } catch (e) {
    if (!disposed && token === sequence) error.value = e.message;
  } finally {
    clearTimeout(timer);
    if (!disposed) timer = setTimeout(refresh, 1200);
  }
}
async function handle(action) {
  if (busy.value || !detail.value) return;
  busy.value = true;
  const epoch = appState.authEpoch;
  const id = detail.value.id;
  try {
    const s = await getCreativeService();
    await s[action](id);
    if (disposed || epoch !== appState.authEpoch) return;
    await refresh();
    if (disposed || epoch !== appState.authEpoch) return;
    emit("changed");
    notify(
      action === "approveRun" ? "已确认，流程继续处理。" : "任务已取消。",
      "success",
    );
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
onMounted(refresh);
onBeforeUnmount(() => {
  disposed = true;
  sequence++;
  clearTimeout(timer);
});
defineExpose({
  refresh,
  open: (id) => {
    selected.value = id;
    refresh();
  },
});
</script>
<template>
  <section class="creative-runs" aria-label="创作与投放任务">
    <header>
      <h2>
        {{
          domain === "ads"
            ? "诊断任务"
            : domain === "creative"
              ? "创作任务"
              : "创作与投放任务"
        }}
      </h2>
      <AppButton variant="ghost" size="sm" @click="refresh">刷新记录</AppButton>
    </header>
    <p v-if="error" role="alert" class="creative-error">{{ error }}</p>
    <div v-if="!compact && runs.length" class="creative-filters">
      <label class="creative-search"
        ><span class="sr-only">搜索创作与诊断任务</span
        ><input v-model="query" placeholder="搜索商品或工作流" /></label
      ><select v-model="statusFilter" aria-label="创作与诊断任务状态">
        <option value="">全部状态</option>
        <option v-for="(label, key) in RUN_LABELS" :key="key" :value="key">
          {{ label }}
        </option>
      </select>
    </div>
    <p v-if="!runs.length" class="creative-empty">
      提交任务后可在这里查看进度、预览与确认结果。
    </p>
    <DemoDataPanel v-if="!runs.length && !error" scope="creative" />
    <div v-for="run in visibleRuns" :key="run.id" class="creative-run-row">
      <div>
        <strong>{{ run.input.product_name }}</strong
        ><small
          >{{ run.name }} · v{{ run.workflow.version }} ·
          {{ new Date(run.created_at).toLocaleString("zh-CN") }}</small
        >
      </div>
      <span class="creative-status" :data-state="run.state">{{
        RUN_LABELS[run.state]
      }}</span
      ><AppButton
        variant="outline"
        size="sm"
        :aria-label="'查看任务 ' + run.input.product_name"
        @click="selected = run.id"
        >查看</AppButton
      >
    </div>
    <div v-if="!compact && filtered.length > 10" class="creative-paging">
      <span>第 {{ page + 1 }} 页 · {{ filtered.length }} 条任务</span>
      <div class="creative-actions">
        <AppButton size="sm" :disabled="page === 0" @click="page--"
          >上一页</AppButton
        ><AppButton
          size="sm"
          :disabled="(page + 1) * 10 >= filtered.length"
          @click="page++"
          >下一页</AppButton
        >
      </div>
    </div>
    <AppDialog
      :open="Boolean(detail)"
      title="任务详情"
      :description="detail?.name || ''"
      width="920px"
      @close="selected = ''"
      ><template v-if="detail"
        ><div class="creative-run-meta">
          <span>状态：{{ RUN_LABELS[detail.state] }}</span
          ><span
            >模型费用：{{
              detail.actual_cost_cents == null
                ? "待对账"
                : "¥" + money(detail.actual_cost_cents)
            }}</span
          ><span>工作流版本：v{{ detail.workflow.version }}</span>
        </div>
        <p class="creative-muted">
          <!-- 原文：演示任务在本机浏览器推进；没有调用外部模型或广告账户。 -->
          {{
            service?.source === "api"
              ? "任务由服务端后台推进。"
              : "演示任务在此浏览器推进。"
          }}
          {{
            detail.input.provider === "demo"
              ? "示例视频固定为 8 秒，不执行自定义镜头和时长。"
              : detail.domain === "ads"
                ? "诊断报告不会自动操作广告账户。"
                : "请核对成品外观、文案和素材许可后确认保存。"
          }}
        </p>
        <ol class="creative-step-list">
          <li
            v-for="step in detail.steps"
            :key="step.id"
            :data-state="step.state"
          >
            <span>{{ step.label }}</span
            ><small>{{ STEP_LABELS[step.state] }}</small>
            <p v-if="step.error" class="creative-error">{{ step.error }}</p>
          </li>
        </ol>
        <div v-if="results.length" class="creative-result-grid">
          <article v-for="asset in results" :key="asset.id">
            <AssetPreview
              :asset="asset"
              :url="service?.mediaURL(asset)"
              controls
            />
            <p>{{ asset.name }}</p>
          </article>
        </div>
        <div v-if="detail.domain === 'ads'" class="creative-agent-list">
          <template
            v-for="step in detail.steps.filter((s) => s.artifact?.agents)"
            :key="step.id"
            ><article v-for="agent in step.artifact.agents" :key="agent.name">
              <strong>{{ agent.name }}</strong>
              <p>{{ agent.detail }}</p>
            </article></template
          >
        </div>
        <p v-if="detail.error" role="alert" class="creative-error">
          {{ detail.error }}
        </p></template
      ><template #footer
        ><AppButton
          v-if="detail?.state === 'waiting_confirmation'"
          variant="primary"
          :busy="busy"
          @click="handle('approveRun')"
          >{{
            detail.domain === "ads" ? "确认诊断并保存报告" : "确认成品并继续"
          }}</AppButton
        ><AppButton
          v-if="
            ['queued', 'running', 'waiting_confirmation'].includes(
              detail?.state,
            )
          "
          variant="danger"
          :disabled="busy"
          @click="handle('cancelRun')"
          >取消任务</AppButton
        ><AppButton variant="outline" @click="selected = ''"
          >关闭</AppButton
        ></template
      ></AppDialog
    >
  </section>
</template>
