<script setup>
import DemoDataPanel from "../components/ui/DemoDataPanel.vue";
import { computed, onMounted, reactive, ref, nextTick, watch } from "vue";
import { useWorkspace } from "../components/creative/useWorkspace.js";
import {
  adMetrics,
  diagnoseAds,
  money,
  identifier,
} from "../services/creative/contract.js";
import {
  CREATIVE_SOURCE,
  getCreativeService,
} from "../services/creative/index.js";
import {
  creativeSelection,
  openWorkflow,
} from "../state/creative-workspace.js";
import { isAdmin } from "../state/app.js";
import AppButton from "../components/ui/AppButton.vue";
import AppDialog from "../components/ui/AppDialog.vue";
import Icon from "../components/ui/DashboardIcon.vue";
import HelpTip from "../components/creative/HelpTip.vue";
import RunPanel from "../components/creative/RunPanel.vue";
import { setView } from "../state/app.js";
const workspace = useWorkspace();
const importOpen = ref(false),
  importFile = ref(null),
  importError = ref("");
async function importReports() {
  importError.value = "";
  try {
    if (!importFile.value || importFile.value.size > 5 * 1024 * 1024)
      throw new Error("请选择不超过 5 MB 的投放报表 JSON。");
    const payload = JSON.parse(await importFile.value.text());
    const result = await action(
      (s) => s.importReports(payload),
      "投放报表已保存，可进行诊断。",
    );
    if (result) {
      importOpen.value = false;
      importFile.value = null;
      start.value = "";
      end.value = "";
      await refresh();
    }
  } catch (e) {
    importError.value = e.message;
  }
}
function downloadReportTemplate() {
  const payload = {
    campaigns: [
      {
        id: "my-campaign",
        name: "示例商品推广",
        channel: "手工报表",
        scene: "commerce",
        budget_cents: 100000,
      },
    ],
    rows: [
      {
        campaign_id: "my-campaign",
        date: new Date().toLocaleDateString("sv-SE"),
        spend_cents: 10000,
        revenue_cents: 40000,
        refund_cents: 0,
        cost_cents: 15000,
        fees_cents: 4000,
        impressions: 5000,
        clicks: 100,
        orders: 10,
        currency: "CNY",
        timezone: "Asia/Shanghai",
        attribution: "请替换为平台实际归因窗口",
      },
    ],
  };
  const url = URL.createObjectURL(
    new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = "投放报表模板.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const { data, busy, error, action, service } = workspace;
const report = ref(null),
  reportLoading = ref(false),
  query = ref(""),
  scene = ref(""),
  period = ref("week"),
  start = ref(""),
  end = ref(""),
  workflowId = ref("flow-live"),
  proposal = ref(null),
  budgetOpen = ref(false),
  budgetCampaign = ref(null),
  budget = ref(""),
  reportOpen = ref(false),
  runPanel = ref(null),
  tab = ref("overview");
let sequence = 0;
const workflows = computed(() =>
  data.value.workflows.filter(
    (w) => w.domain === "ads" && w.status === "published" && !w.archived,
  ),
);
const visible = computed(() =>
  (report.value?.campaigns || [])
    .filter(
      (c) =>
        c.name.includes(query.value) &&
        (!scene.value || c.scene === scene.value),
    )
    .map((c) => ({
      ...c,
      metric: adMetrics(
        report.value.rows.filter((r) => r.campaign_id === c.id),
      ),
    })),
);
const totals = computed(() =>
  adMetrics(
    (report.value?.rows || []).filter((r) =>
      visible.value.some((c) => c.id === r.campaign_id),
    ),
  ),
);
const diagnosis = computed(() =>
  diagnoseAds(
    (report.value?.rows || []).filter((r) =>
      visible.value.some((c) => c.id === r.campaign_id),
    ),
  ),
);
watch(
  () => creativeSelection.workflowId,
  (id) => {
    if (id) workflowId.value = id;
  },
);
async function refresh() {
  const token = ++sequence;
  if (start.value && end.value && start.value > end.value) {
    error.value = "开始日期不能晚于结束日期。";
    return;
  }
  reportLoading.value = true;
  try {
    const s = await getCreativeService(),
      result = await s.getAds({ start: start.value, end: end.value });
    if (token !== sequence) return;
    report.value = result;
    if (!end.value && result.dates.length) {
      end.value = result.dates.at(-1);
      setPeriod();
      return;
    }
    error.value = "";
  } catch (e) {
    if (token === sequence) error.value = e.message;
  } finally {
    if (token === sequence) reportLoading.value = false;
  }
}
function setPeriod() {
  const dates = report.value?.dates || [];
  if (!dates.length) return;
  end.value = dates.at(-1);
  start.value =
    period.value === "week"
      ? dates.at(-7) || dates[0]
      : period.value === "month"
        ? dates[0]
        : dates.at(-1);
  refresh();
}
async function diagnose() {
  const row = await action(
    (s) =>
      s.startRun(workflowId.value, {
        product_name: scene.value === "live" ? "直播广告诊断" : "商品广告诊断",
        facts: "仅分析选定期间报表；金额、成本和归因口径按来源说明计算。",
        mode: "ads",
        ratio: "9:16",
        duration: 8,
        budget: 0,
        confirmed_facts: true,
        asset_ids: [],
        campaign_ids: visible.value.map((c) => c.id),
        start: start.value,
        end: end.value,
        client_request_id: identifier("request"),
      }),
    "诊断已进入工作流。",
  );
  if (row) {
    tab.value = "tasks";
    await nextTick();
    runPanel.value?.open(row.id);
  }
}
function openBudget(c) {
  budgetCampaign.value = c;
  budget.value = (c.budget_cents / 100).toFixed(2);
  budgetOpen.value = true;
  proposal.value = null;
}
async function previewBudget() {
  const row = await action(
    (s) => s.previewProposal(budgetCampaign.value.id, budget.value),
    "",
  );
  if (row) {
    proposal.value = row;
    budgetOpen.value = false;
  }
}
async function confirm() {
  const row = await action(
    (s) => s.confirmProposal(proposal.value.id),
    "演示计划预算已更新，没有执行真实投放。",
  );
  if (row) {
    proposal.value = null;
    await refresh();
  }
}
function exportReport() {
  const rows = [
    ["来源", "计划", "日期", "广告消费", "归因收入", "转化数"],
    ...(report.value?.rows || []).map((r) => [
      report.value?.source === "demo" ? "演示数据" : "已导入／同步报表",
      report.value.campaigns.find((c) => c.id === r.campaign_id)?.name || "",
      r.date,
      (r.spend_cents / 100).toFixed(2),
      (r.revenue_cents / 100).toFixed(2),
      r.orders,
    ]),
  ];
  const cell = (v) => '"' + String(v).replaceAll('"', '""') + '"';
  const blob = new Blob(
      ["\ufeff" + rows.map((r) => r.map(cell).join(",")).join("\n")],
      { type: "text/csv;charset=utf-8" },
    ),
    url = URL.createObjectURL(blob),
    a = document.createElement("a");
  a.href = url;
  a.download = "投放报表.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
onMounted(() => {
  if (creativeSelection.workflowId)
    workflowId.value = creativeSelection.workflowId;
  refresh();
});
defineExpose({ refresh });
</script>
<template>
  <div class="creative-page">
    <div class="creative-toolbar">
      <p>对照消费、转化和经营成本，形成可核对的调整方案。</p>
      <div class="creative-actions">
        <span
          v-if="CREATIVE_SOURCE === 'mock' || report?.source === 'demo'"
          class="creative-mode"
          >演示数据 · 不执行真实投放</span
        ><!-- 原导入报表按钮对全部账号显示。 -->
        <AppButton
          v-if="isAdmin && service?.source === 'api'"
          variant="outline"
          size="sm"
          @click="importOpen = true"
          >导入投放报表</AppButton
        ><AppButton
          variant="outline"
          size="sm"
          @click="openWorkflow(workflowId)"
          ><Icon name="workflow" :size="15" />配置诊断流程</AppButton
        >
      </div>
    </div>
    <div class="creative-tabs" role="tablist" aria-label="投放功能">
      <button
        v-for="t in [
          { id: 'overview', label: '投放总览' },
          { id: 'proposals', label: '方案与记录' },
          { id: 'tasks', label: '诊断任务' },
        ]"
        :key="t.id"
        role="tab"
        :aria-selected="tab === t.id"
        @click="tab = t.id"
      >
        {{ t.label }}
      </button>
    </div>
    <p v-if="error" class="creative-error" role="alert">
      {{ error }} <button class="creative-link" @click="refresh">重试</button>
    </p>
    <template v-if="tab === 'overview'"
      ><form class="ads-period" @submit.prevent="refresh">
        <select v-model="period" aria-label="投放日期范围" @change="setPeriod">
          <option value="week">最近 7 天</option>
          <option value="month">全部可用日期</option>
          <option value="day">最近一天</option></select
        ><label
          >开始日期<input
            v-model="start"
            type="date"
            required
            :max="end" /></label
        ><span>至</span
        ><label
          >结束日期<input
            v-model="end"
            type="date"
            required
            :min="start" /></label
        ><AppButton type="submit" size="sm" :busy="reportLoading"
          >查询</AppButton
        ><AppButton variant="ghost" size="sm" @click="exportReport"
          >导出报表</AppButton
        >
      </form>
      <div class="ads-summary">
        <article>
          <span
            >广告消费<HelpTip
              label="广告消费"
              text="选定期间演示报表的消费合计，以金额分保存；模拟预算调整不会生成真实消费。" /></span
          ><strong>¥{{ money(totals.spend_cents) }}</strong>
        </article>
        <article>
          <span
            >归因收入<HelpTip
              label="归因收入"
              text="按演示点击归因合同汇总；不能与全店自然收入直接相加。真实平台归因窗口需要分别核实。" /></span
          ><strong>¥{{ money(totals.revenue_cents) }}</strong>
        </article>
        <article>
          <span
            >广告收入回报<HelpTip
              label="广告收入回报"
              text="ROAS = 同口径归因收入 ÷ 广告消费。这是收入回报，不是净利润回报；没有消费时不计算。" /></span
          ><strong>{{
            totals.roas == null ? "—" : totals.roas.toFixed(2)
          }}</strong>
        </article>
        <article>
          <span
            >投放后贡献收益<HelpTip
              label="贡献收益"
              text="演示净收入减货品成本、履约费用和广告消费。任何成本缺项时显示无法计算；不是包含全部固定成本的最终净利润。" /></span
          ><strong
            :class="{ 'ads-missing': totals.contribution_cents == null }"
            >{{
              totals.contribution_cents == null
                ? "成本待补齐"
                : "¥" + money(totals.contribution_cents)
            }}</strong
          >
        </article>
      </div>
      <section class="creative-section">
        <header>
          <h2>广告计划</h2>
          <div class="creative-actions">
            <AppButton variant="outline" size="sm" @click="reportOpen = true"
              >查看诊断依据</AppButton
            ><AppButton
              variant="primary"
              size="sm"
              :busy="busy"
              :disabled="!report?.rows.length"
              @click="diagnose"
              ><Icon name="agent" :size="16" />运行协同诊断</AppButton
            >
          </div>
        </header>
        <div class="creative-filters">
          <label class="creative-search"
            ><span class="sr-only">搜索广告计划</span
            ><Icon name="search" :size="16" /><input
              v-model="query"
              placeholder="搜索计划名称" /></label
          ><select v-model="scene" aria-label="投放场景">
            <option value="">全部场景</option>
            <option value="live">直播电商</option>
            <option value="commerce">商品广告</option></select
          ><select v-model="workflowId" aria-label="诊断工作流">
            <option v-for="w in workflows" :key="w.id" :value="w.id">
              {{ w.name }} · v{{ w.version }}
            </option>
          </select>
        </div>
        <div class="creative-table-wrap">
          <table class="creative-table">
            <caption class="sr-only">
              广告计划及指标
            </caption>
            <thead>
              <tr>
                <th>计划</th>
                <th>消费</th>
                <th>归因收入</th>
                <th>收入回报</th>
                <th>
                  转化成本<HelpTip
                    label="转化成本"
                    text="CPA = 广告消费 ÷ 对应口径转化数。零转化时不除以零，显示未计算。"
                  />
                </th>
                <th>日预算</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="c in visible" :key="c.id">
                <td>
                  <strong>{{ c.name }}</strong
                  ><small
                    >{{ c.channel }} ·
                    {{
                      c.status === "active"
                        ? c.source === "demo"
                          ? "演示投放中"
                          : "投放中"
                        : c.status === "paused"
                          ? "已暂停"
                          : "状态待提供"
                    }}</small
                  >
                </td>
                <td>¥{{ money(c.metric.spend_cents) }}</td>
                <td>¥{{ money(c.metric.revenue_cents) }}</td>
                <td>
                  {{ c.metric.roas == null ? "—" : c.metric.roas.toFixed(2) }}
                </td>
                <td>
                  {{
                    c.metric.cpa_cents == null
                      ? "—"
                      : "¥" + money(c.metric.cpa_cents)
                  }}
                </td>
                <td>¥{{ money(c.budget_cents) }}</td>
                <td>
                  <!-- 原预算按钮对所有来源都开放；真实／导入报表为只读。 -->
                  <button
                    class="creative-link"
                    :disabled="c.source && c.source !== 'demo'"
                    :title="
                      c.source && c.source !== 'demo'
                        ? '只读报表不执行平台预算调整'
                        : '预演示例计划预算'
                    "
                    @click="openBudget(c)"
                  >
                    预算预演
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-if="!visible.length" class="creative-empty">没有匹配的计划。</p>
        <DemoDataPanel v-if="report && !error && !report.campaigns.length" scope="ads" />
        <p class="ads-data-note">
          <!-- 原文：报表为公开合成数据，模拟平台的粒度、日期与归因；预算预演只修改本机演示设置。 -->
          {{
            report?.source === "demo" || CREATIVE_SOURCE === "mock"
              ? "演示报表；预算预演只修改示例计划。"
              : "报表按导入日期、币种和归因说明计算；没有执行平台投放。"
          }}
        </p>
      </section>
      <section class="ads-diagnosis">
        <div>
          <h2>数据与决策检查</h2>
          <p>{{ diagnosis.recommendation }}</p>
          <ul>
            <li v-for="issue in diagnosis.issues" :key="issue">{{ issue }}</li>
            <li>真实数据需考虑归因延迟、退款回补与平台学习期。</li>
          </ul>
        </div>
        <div>
          <h2>接入真实平台</h2>
          <!-- 原文：千川与商品广告适配位置已预留。接通后需要核对账户、报表字段、成本和归因口径。 -->
          <p>
            可先导入平台导出的报表进行诊断；自动读取需要平台账号与只读授权。
          </p>
          <AppButton variant="outline" size="sm" @click="setView('import')"
            >前往外部数据接入</AppButton
          >
          <p class="creative-muted">当前未配置真实广告账户；不发送外部请求。</p>
        </div>
      </section></template
    >
    <section v-if="tab === 'proposals'" class="creative-section">
      <header>
        <h2>预算方案与确认记录</h2>
        <AppButton size="sm" @click="refresh">刷新</AppButton>
      </header>
      <p v-if="!report?.proposals.length" class="creative-empty">
        从投放总览点击“预算预演”，生成可查看和确认的演示方案。
      </p>
      <article
        v-for="p in report?.proposals || []"
        :key="p.id"
        class="ads-proposal"
      >
        <div>
          <h3>{{ p.campaign_name }}</h3>
          <p>
            日预算 ¥{{ money(p.old_budget_cents) }} → ¥{{
              money(p.new_budget_cents)
            }}
          </p>
          <small
            >{{ new Date(p.created_at).toLocaleString("zh-CN") }} ·
            {{
              p.state === "simulated" ? "已确认演示调整" : "待确认／10分钟有效"
            }}</small
          >
        </div>
        <AppButton v-if="p.state === 'pending'" size="sm" @click="proposal = p"
          >查看方案</AppButton
        ><span v-else class="creative-muted">未执行平台操作</span>
      </article>
    </section>
    <section v-if="tab === 'tasks'" class="creative-section">
      <RunPanel ref="runPanel" domain="ads" @changed="workspace.refresh" />
    </section>
    <AppDialog
      :open="budgetOpen"
      title="预算调整预演"
      :description="budgetCampaign?.name || ''"
      @close="budgetOpen = false"
      ><form
        id="ads-budget"
        class="creative-form"
        @submit.prevent="previewBudget"
      >
        <label class="creative-field"
          ><span>拟调整日预算（元）</span
          ><input
            v-model="budget"
            type="number"
            min="100"
            max="10000"
            step=".01"
            required
        /></label>
        <p class="creative-muted">
          演示规则：单次变化不超过 30%，日预算为 100–10,000
          元。提交先生成方案，确认后只更新本机演示计划。
        </p>
        <p v-if="error" class="creative-error" role="alert">{{ error }}</p>
      </form>
      <template #footer
        ><AppButton @click="budgetOpen = false">取消</AppButton
        ><AppButton
          form="ads-budget"
          type="submit"
          variant="primary"
          :busy="busy"
          >生成预演方案</AppButton
        ></template
      ></AppDialog
    >
    <AppDialog
      :open="Boolean(proposal)"
      title="确认演示预算方案"
      :description="proposal?.campaign_name || ''"
      @close="proposal = null"
      ><p v-if="proposal" class="ads-confirm">
        ¥{{ money(proposal.old_budget_cents) }} <span>→</span> ¥{{
          money(proposal.new_budget_cents)
        }}
      </p>
      <p class="creative-muted">
        确认前校验计划版本和方案有效期。此操作不连接广告账户，不产生真实广告消费。
      </p>
      <p v-if="error" class="creative-error" role="alert">{{ error }}</p>
      <template #footer
        ><AppButton @click="proposal = null">返回</AppButton
        ><AppButton variant="primary" :busy="busy" @click="confirm"
          >确认演示调整</AppButton
        ></template
      ></AppDialog
    >
    <AppDialog
      :open="reportOpen"
      title="诊断依据"
      description="角色读取同一期间快照，精确指标由确定性程序计算。"
      width="750px"
      @close="reportOpen = false"
      ><div class="creative-agent-list">
        <article v-for="agent in diagnosis.agents" :key="agent.name">
          <strong>{{ agent.name }}</strong>
          <p>{{ agent.detail }}</p>
        </article>
      </div>
      <p class="creative-muted">
        金额以分为单位计算；不存在的成本没有补成零。这里只展示演示诊断，不代表实际广告效果。
      </p></AppDialog
    >
    <AppDialog
      :open="importOpen"
      title="导入投放报表"
      description="保存至服务端，替换当前报表快照；不会操作广告账户。"
      @close="importOpen = false"
    >
      <form
        id="ads-import-form"
        class="creative-form"
        @submit.prevent="importReports"
      >
        <p>
          按模板填写计划、日消费、归因收入、退款与成本。金额单位为“分”，缺少成本可留空，系统不会估算收益。
        </p>
        <AppButton variant="outline" @click="downloadReportTemplate"
          >下载报表模板</AppButton
        >
        <label class="creative-field"
          ><span>投放报表文件</span
          ><input
            type="file"
            accept="application/json,.json"
            @change="importFile = $event.target.files[0]"
        /></label>
        <p>
          模板示例需替换为已授权的真实数据；提交会替换全部投放计划和期间报表。
        </p>
        <p v-if="importError || error" role="alert" class="creative-error">
          {{ importError || error }}
        </p>
      </form>
      <template #footer
        ><AppButton variant="outline" @click="importOpen = false"
          >取消</AppButton
        ><AppButton
          type="submit"
          form="ads-import-form"
          variant="primary"
          :disabled="!importFile"
          :busy="busy"
          >确认导入报表</AppButton
        ></template
      >
    </AppDialog>
  </div>
</template>
<style scoped>
/* 原布局样式（已由统一样式替代）

.ads-period {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
  font-size: 12px;
}
.ads-period label {
  display: flex;
  gap: 7px;
  align-items: center;
  color: var(--ink-muted);
}
.ads-period input,
.ads-period select {
  padding: 7px 9px;
  border: 1px solid var(--line);
  border-radius: 5px;
  background: var(--surface);
  color: var(--ink);
  font-size: 12px;
  min-width: 0;
}
.ads-period > span {
  color: var(--ink-muted);
}
.ads-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: 7px;
}
.ads-summary article {
  padding: 20px 17px;
  border-right: 1px solid var(--line-soft);
}
.ads-summary article:last-child {
  border: 0;
}
.ads-summary span {
  display: flex;
  align-items: center;
  gap: 3px;
  font-size: 11px;
  color: var(--ink-muted);
}
.ads-summary strong {
  display: block;
  margin-top: 14px;
  font-size: 21px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}
.ads-summary strong.ads-missing {
  font-size: 16px;
  color: var(--amber);
  margin-top: 18px;
}
.ads-data-note {
  font-size: 11px;
  color: var(--ink-muted);
  margin: 14px 0 0;
}
.ads-diagnosis {
  display: grid;
  grid-template-columns: 1.3fr 1fr;
  gap: 24px;
}
.ads-diagnosis > div {
  padding: 4px 0;
}
.ads-diagnosis h2 {
  font-size: 13px;
}
.ads-diagnosis p,
.ads-diagnosis li {
  font-size: 12px;
  color: var(--ink-muted);
  line-height: 1.8;
}
.ads-diagnosis ul {
  padding-left: 18px;
}
.ads-proposal {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: center;
  padding: 17px 0;
  border-bottom: 1px solid var(--line-soft);
}
.ads-proposal p {
  font-size: 12px;
  margin: 8px 0;
}
.ads-proposal small {
  font-size: 11px;
  color: var(--ink-muted);
}
.ads-confirm {
  font-size: 25px;
  font-weight: 500;
  text-align: center;
  padding: 20px;
  font-variant-numeric: tabular-nums;
}
.ads-confirm span {
  color: var(--ink-muted);
  padding: 0 10px;
}
@media (max-width: 1150px) {
  .ads-summary strong {
    font-size: 18px;
  }
  .ads-period {
    gap: 8px;
  }
  .ads-summary article {
    padding: 16px 12px;
  }
}
@media (max-width: 700px) {
  .ads-summary {
    grid-template-columns: 1fr 1fr;
  }
  .ads-summary article:nth-child(2) {
    border-right: 0;
  }
  .ads-summary article:nth-child(-n + 2) {
    border-bottom: 1px solid var(--line-soft);
  }
  .ads-summary article:last-child {
    border: 0;
  }
  .ads-diagnosis {
    grid-template-columns: 1fr;
    gap: 10px;
  }
  .ads-period label {
    flex: 1;
  }
  .ads-period input {
    width: 100%;
  }
  .ads-period > select {
    flex-basis: 100%;
  }
  .ads-period > span {
    display: none;
  }
}

*/
/* 新布局见 styles/atelier.css。 */
</style>
