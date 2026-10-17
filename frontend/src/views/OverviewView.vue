<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { api } from "../api/client.js";
import { appState, notify, setView } from "../state/app.js";
import { getSessionOverviewService } from "../services/overview/index.js";
import {
  PERIODS,
  formatMoney,
  ordersCsv,
} from "../services/overview/contract.js";
import {
  growthChart,
  salesViewsChart,
  profitChart,
  budgetChart,
} from "../state/overview-charts.js";
import DashboardIcon from "../components/ui/DashboardIcon.vue";
import OverviewChart from "../components/overview/OverviewChart.vue";
import OverviewStat from "../components/overview/OverviewStat.vue";
import OverviewOrders from "../components/overview/OverviewOrders.vue";
import OverviewDialogs from "../components/overview/OverviewDialogs.vue";
import { dashboardAsset } from "../state/dashboard-assets.js";
import { usePopoverDismiss } from "../state/popover.js";
const service = getSessionOverviewService(appState.authEpoch);
const data = ref(null),
  loading = ref(false),
  error = ref(""),
  orders = ref(null),
  ordersLoading = ref(false),
  ordersError = ref("");
const period = ref("month"),
  query = ref(""),
  status = ref(""),
  page = ref(1),
  dateFrom = ref(""),
  dateTo = ref(""),
  showFilters = ref(false),
  settingsOpen = ref(false);
const dialog = ref(""),
  selectedOrder = ref(null),
  insight = ref(null),
  busy = ref(false),
  mutationError = ref("");
const connection = ref({ data: null, error: "", loading: true });
let disposed = false,
  overviewSequence = 0,
  orderSequence = 0,
  searchTimer;
const settingsElement = ref(null);
usePopoverDismiss(settingsElement, () => (settingsOpen.value = false));
const periodLabel = computed(
  () => PERIODS.find((item) => item.value === period.value)?.label || "本月",
);
const sourceLabel = computed(() =>
  service.source === "mock" ? "演示数据" : "接口数据",
);
const growthOption = computed(() =>
    data.value ? growthChart(data.value.growth) : {},
  ),
  salesOption = computed(() =>
    data.value ? salesViewsChart(data.value.salesViews) : {},
  ),
  profitOption = computed(() =>
    data.value ? profitChart(data.value.profit) : {},
  ),
  budgetOption = computed(() =>
    data.value ? budgetChart(data.value.budget) : {},
  );
async function loadOverview() {
  const seq = ++overviewSequence;
  loading.value = true;
  error.value = "";
  try {
    const result = await service.getOverview({ period: period.value });
    if (disposed || seq !== overviewSequence) return;
    data.value = result;
  } catch (e) {
    if (!disposed && seq === overviewSequence) {
      data.value = null;
      error.value = e.message;
    }
  } finally {
    if (!disposed && seq === overviewSequence) loading.value = false;
  }
}
async function loadOrders() {
  const seq = ++orderSequence;
  ordersLoading.value = true;
  ordersError.value = "";
  try {
    const result = await service.listOrders({
      query: query.value,
      status: status.value,
      page: page.value,
      pageSize: 6,
      from: dateFrom.value,
      to: dateTo.value,
    });
    if (disposed || seq !== orderSequence) return;
    orders.value = result;
  } catch (e) {
    if (!disposed && seq === orderSequence) {
      orders.value = null;
      ordersError.value = e.message;
    }
  } finally {
    if (!disposed && seq === orderSequence) ordersLoading.value = false;
  }
}
async function loadConnection() {
  connection.value = { data: null, error: "", loading: true };
  try {
    const result = await api.systemStatus();
    if (!disposed)
      connection.value = { data: result, error: "", loading: false };
  } catch (e) {
    if (!disposed)
      connection.value = { data: null, error: e.message, loading: false };
  }
}
async function refresh() {
  await Promise.allSettled([loadOverview(), loadOrders(), loadConnection()]);
}
function filterOrders(value) {
  status.value = value;
  page.value = 1;
  if (!value) query.value = "";
  showFilters.value = true;
  loadOrders();
}
function changePage(value) {
  page.value = value;
  loadOrders();
}
async function openOrder(order) {
  mutationError.value = "";
  try {
    selectedOrder.value = await service.getOrder(order.id);
    if (!disposed) dialog.value = "detail";
  } catch (e) {
    notify(e.message, "error");
  }
}
function openDialog(kind) {
  mutationError.value = "";
  dialog.value = kind;
  settingsOpen.value = false;
}
async function saveOrder(input) {
  if (busy.value) return;
  busy.value = true;
  mutationError.value = "";
  try {
    if (dialog.value === "edit")
      await service.updateOrder(selectedOrder.value.id, input);
    else await service.createOrder(input);
    if (disposed) return;
    dialog.value = "";
    page.value = 1;
    await Promise.all([loadOrders(), loadOverview()]);
    window.dispatchEvent(new CustomEvent("qa-core:overview-orders-changed"));
    notify("演示订单已保存。", "success");
  } catch (e) {
    if (!disposed) mutationError.value = e.message;
  } finally {
    if (!disposed) busy.value = false;
  }
}
async function saveBudget(input) {
  if (busy.value) return;
  busy.value = true;
  mutationError.value = "";
  try {
    await service.updateBudget(input);
    if (disposed) return;
    await loadOverview();
    dialog.value = "";
    window.dispatchEvent(new CustomEvent("qa-core:overview-orders-changed"));
    notify("演示预算已更新。", "success");
  } catch (e) {
    if (!disposed) mutationError.value = e.message;
  } finally {
    if (!disposed) busy.value = false;
  }
}
async function generateInsight() {
  if (busy.value) return;
  insight.value = null;
  openDialog("insight");
  busy.value = true;
  try {
    const result = await service.generateInsight({ period: period.value });
    if (!disposed) insight.value = result;
  } catch (e) {
    if (!disposed) mutationError.value = e.message;
  } finally {
    if (!disposed) busy.value = false;
  }
}
async function exportOrders() {
  try {
    const result = await service.listOrders({
      query: query.value,
      status: status.value,
      page: 1,
      pageSize: 100,
      from: dateFrom.value,
      to: dateTo.value,
    });
    const url = URL.createObjectURL(
      new Blob([ordersCsv(result, sourceLabel.value)], {
        type: "text/csv;charset=utf-8",
      }),
    );
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "NES-AI-demo-orders.csv";
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    notify("已导出演示列表。", "success");
  } catch (e) {
    notify(e.message, "error");
  }
}
function searchEvent(event) {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    query.value = String(event.detail?.query || "");
    page.value = 1;
    loadOrders();
  }, 120);
}
function actionEvent(event) {
  if (event.detail?.action === "unpaid") {
    filterOrders("unpaid");
  } else if (event.detail?.action === "insight") generateInsight();
}
function followUp() {
  dialog.value = "";
  filterOrders("unpaid");
  document
    .querySelector(".overview-orders")
    ?.scrollIntoView({ behavior: "smooth", block: "center" });
}
watch(period, () => {
  loadOverview();
});
watch([dateFrom, dateTo], () => {
  page.value = 1;
  loadOrders();
});
onMounted(() => {
  refresh();
  window.addEventListener("qa-core:overview-search", searchEvent);
  window.addEventListener("qa-core:overview-action", actionEvent);
});
onBeforeUnmount(() => {
  disposed = true;
  ++overviewSequence;
  ++orderSequence;
  clearTimeout(searchTimer);
  window.removeEventListener("qa-core:overview-search", searchEvent);
  window.removeEventListener("qa-core:overview-action", actionEvent);
});
defineExpose({ refresh });
</script>
<!-- 原模板已按要求注释保留；新模板支持服务端来源与缺失值。
<template>
  <div class="overview-page">
    <header class="overview-heading"><div class="overview-heading__identity"><h1>经营总览</h1><span class="overview-heading__divider"></span><DashboardIcon name="bag" :size="19" weight="fill" /><span class="overview-heading__context">零售工作台</span><span class="dashboard-source">{{sourceLabel}}</span></div><div class="overview-heading__tools"><span class="overview-connection" :class="{'is-error':connection.error}" :title="connection.error||'来自 /api/v1/system/status 的服务状态'"><i></i>{{connection.loading?'连接中':connection.error?'状态读取失败':'已连接'}}</span><div ref="settingsElement" class="dashboard-popover-wrap"><button class="dashboard-primary dashboard-settings" :aria-expanded="settingsOpen" @click="settingsOpen=!settingsOpen">设置<DashboardIcon name="chevronDown" :size="14" /></button><section v-if="settingsOpen" class="dashboard-popover overview-settings" aria-label="总览设置"><label>统计周期<select v-model="period" aria-label="统计周期"><option v-for="item in PERIODS" :key="item.value" :value="item.value">{{item.label}}</option></select></label><label>订单开始日期<input v-model="dateFrom" type="date" aria-label="订单开始日期" /></label><label>订单结束日期<input v-model="dateTo" type="date" aria-label="订单结束日期" /></label><button @click="refresh();settingsOpen=false"><DashboardIcon name="refresh" />刷新总览</button><button @click="openDialog('create')"><DashboardIcon name="plus" />新增演示订单</button><button @click="setView('dashboard')"><DashboardIcon name="gauge" />查看真实运行监控</button></section></div></div></header>
    <div v-if="error" class="overview-page-error" role="alert"><DashboardIcon name="info" :size="32" /><h2>经营总览读取失败</h2><p>{{error}}</p><button class="dashboard-primary" @click="loadOverview">重新读取</button></div>
    <div v-else-if="!data" class="overview-page-loading" role="status">正在读取经营总览…</div>
    <div v-else class="overview-content" :aria-busy="loading">
      <div class="overview-top-row"><article class="overview-card overview-welcome"><p>{{periodLabel}}经营表现</p><span>{{data.welcome.description}}</span><div class="overview-welcome__bottom"><strong>{{formatMoney(data.welcome.amount)}}</strong><p>销售目标已完成 {{data.welcome.targetRate}}%</p><button class="dashboard-primary overview-pill" @click="generateInsight">AI 经营分析</button></div><img class="overview-welcome__art" :src="dashboardAsset('celebration.png')" alt="" /></article><OverviewStat v-for="metric in data.metrics" :key="metric.id" :metric="metric" /></div>
      <div class="overview-middle-row"><article class="overview-card overview-growth"><div class="overview-growth__chart"><OverviewChart :option="growthOption" label="访客增长演示趋势" /></div><div class="overview-growth__value"><strong>{{data.growth.rate}}%</strong><span class="overview-change"><DashboardIcon name="trendUp" :size="16" />{{data.growth.change}}%</span></div><p>访客增长</p><div class="overview-progress"><div><span>点击量</span><span>{{data.growth.clicks}}</span></div><progress class="overview-progress--amber" :value="data.growth.clicks" :max="data.growth.clickTarget" :aria-label="'点击量 '+data.growth.clicks"></progress></div><div class="overview-progress"><div><span>互动量</span><span>{{data.growth.engagement}}</span></div><progress class="overview-progress--pink" :value="data.growth.engagement" :max="data.growth.engagementTarget" :aria-label="'互动量 '+data.growth.engagement"></progress></div></article><article class="overview-card overview-sales"><header class="overview-card__heading"><h2>销售额与访问量</h2><div class="overview-legend"><span><i class="legend-sales"></i>销售额</span><span><i class="legend-views"></i>访问量</span></div></header><div class="overview-sales__chart"><OverviewChart :option="salesOption" label="销售额与访问量对比演示柱状图" /></div></article></div>
      <div class="overview-bottom-row"><OverviewOrders :result="orders" :loading="ordersLoading" :error="ordersError" :status="status" :query="query" :page="page" :show-filters="showFilters" @select="openOrder" @create="openDialog('create')" @filter="filterOrders" @page="changePage" @retry="loadOrders" @export="exportOrders" @toggle-filters="showFilters=!showFilters" /><div class="overview-summary-column"><article class="overview-card overview-reach"><div><p>营销触达</p><strong>{{data.reach.value}}</strong></div><button class="overview-reach__icon" aria-label="查看演示经营分析" @click="generateInsight"><DashboardIcon name="cart" :size="23" /></button><progress :value="data.reach.progress" max="100" aria-label="演示触达进度"></progress><p class="overview-summary-change"><span>+{{data.reach.change}}%</span> 较上月</p></article><article class="overview-card overview-profit"><header><div><strong>{{formatMoney(data.profit.amount)}}</strong><p>总利润</p></div><button class="dashboard-icon-button" aria-label="查看利润分析" @click="generateInsight"><DashboardIcon name="more" :size="20" /></button></header><div class="overview-profit__chart"><OverviewChart :option="profitOption" label="利润演示柱状图" /></div><p><span>{{data.profit.change}}%</span> 较上月</p></article></div><article class="overview-card overview-budget"><header class="overview-card__heading"><h2>月度预算</h2><button class="dashboard-icon-button" aria-label="月度预算操作" @click="openDialog('budget')"><DashboardIcon name="more" :size="20" /></button></header><div class="overview-budget__chart"><OverviewChart :option="budgetOption" :label="'已使用月度预算占比 '+(data.budget.planned?Math.round(data.budget.spent/data.budget.planned*100):0)+'%'" /></div><strong>{{formatMoney(data.budget.spent)}}</strong><p>掌握预算使用进度，<br />让下一步经营决策更清晰。</p><button class="dashboard-primary overview-pill" @click="openDialog('budget')">调整预算</button></article></div>
    </div>
    <OverviewDialogs :source="data?.source||'demo'" :kind="dialog" :order="selectedOrder" :budget="data?.budget" :insight="insight" :busy="busy" :error="mutationError" @close="dialog=''" @edit="openDialog('edit')" @save-order="saveOrder" @save-budget="saveBudget" @follow-up="followUp" />
  </div>
</template>
-->
<template>
  <div class="overview-page">
    <header class="overview-heading">
      <div class="overview-heading__identity">
        <h1>经营总览</h1>
        <span class="overview-heading__divider"></span
        ><DashboardIcon name="bag" :size="19" weight="fill" /><span
          class="overview-heading__context"
          >零售工作台</span
        ><span class="dashboard-source">{{
          data?.source === "demo" ? "演示数据" : sourceLabel
        }}</span>
      </div>
      <div class="overview-heading__tools">
        <span
          class="overview-connection"
          :class="{ 'is-error': connection.error }"
          :title="connection.error || '来自 /api/v1/system/status 的服务状态'"
          ><i></i
          >{{
            connection.loading
              ? "连接中"
              : connection.error
                ? "状态读取失败"
                : "已连接"
          }}</span
        >
        <div ref="settingsElement" class="dashboard-popover-wrap">
          <button
            class="dashboard-primary dashboard-settings"
            :aria-expanded="settingsOpen"
            @click="settingsOpen = !settingsOpen"
          >
            设置<DashboardIcon name="chevronDown" :size="14" />
          </button>
          <section
            v-if="settingsOpen"
            class="dashboard-popover overview-settings"
            aria-label="总览设置"
          >
            <label
              >统计周期<select v-model="period" aria-label="统计周期">
                <option
                  v-for="item in PERIODS"
                  :key="item.value"
                  :value="item.value"
                >
                  {{ item.label }}
                </option>
              </select></label
            ><label
              >订单开始日期<input
                v-model="dateFrom"
                type="date"
                aria-label="订单开始日期" /></label
            ><label
              >订单结束日期<input
                v-model="dateTo"
                type="date"
                aria-label="订单结束日期" /></label
            ><button
              @click="
                refresh();
                settingsOpen = false;
              "
            >
              <DashboardIcon name="refresh" />刷新总览</button
            ><button @click="openDialog('create')">
              <DashboardIcon name="plus" />新增演示订单</button
            ><button @click="setView('dashboard')">
              <DashboardIcon name="gauge" />查看真实运行监控
            </button>
          </section>
        </div>
      </div>
    </header>
    <div v-if="error" class="overview-page-error" role="alert">
      <DashboardIcon name="info" :size="32" />
      <h2>经营总览读取失败</h2>
      <p>{{ error }}</p>
      <button class="dashboard-primary" @click="loadOverview">重新读取</button>
    </div>
    <div v-else-if="!data" class="overview-page-loading" role="status">
      正在读取经营总览…
    </div>
    <div v-else class="overview-content" :aria-busy="loading">
      <div class="overview-top-row">
        <article class="overview-card overview-welcome">
          <p>{{ periodLabel }}经营表现</p>
          <span>{{ data.welcome.description }}</span>
          <div class="overview-welcome__bottom">
            <strong>{{ formatMoney(data.welcome.amount) }}</strong>
            <p>
              {{
                data.welcome.targetRate == null
                  ? "销售目标尚未设置"
                  : "销售目标已完成 " + data.welcome.targetRate + "%"
              }}
            </p>
            <button
              class="dashboard-primary overview-pill"
              @click="generateInsight"
            >
              AI 经营分析
            </button>
          </div>
          <img
            class="overview-welcome__art"
            :src="dashboardAsset('celebration.png')"
            alt=""
          />
        </article>
        <OverviewStat
          v-for="metric in data.metrics"
          :key="metric.id"
          :metric="metric"
        />
      </div>
      <div class="overview-middle-row">
        <article class="overview-card overview-growth">
          <div class="overview-growth__chart">
            <OverviewChart :option="growthOption" label="访客增长演示趋势" />
          </div>
          <div class="overview-growth__value">
            <strong>{{
              data.growth.rate == null ? "待接入" : data.growth.rate + "%"
            }}</strong
            ><span class="overview-change"
              ><DashboardIcon name="trendUp" :size="16" />{{
                data.growth.change == null ? "待接入" : data.growth.change + "%"
              }}</span
            >
          </div>
          <p>访客增长</p>
          <div class="overview-progress">
            <div>
              <span>点击量</span
              ><span>{{ data.growth.clicks ?? "待接入" }}</span>
            </div>
            <progress
              class="overview-progress--amber"
              :value="data.growth.clicks"
              :max="data.growth.clickTarget"
              :aria-label="'点击量 ' + data.growth.clicks"
            ></progress>
          </div>
          <div class="overview-progress">
            <div>
              <span>互动量</span
              ><span>{{ data.growth.engagement ?? "待接入" }}</span>
            </div>
            <progress
              class="overview-progress--pink"
              :value="data.growth.engagement"
              :max="data.growth.engagementTarget"
              :aria-label="'互动量 ' + data.growth.engagement"
            ></progress>
          </div>
        </article>
        <article class="overview-card overview-sales">
          <header class="overview-card__heading">
            <h2>销售额与访问量</h2>
            <div class="overview-legend">
              <span><i class="legend-sales"></i>销售额</span
              ><span><i class="legend-views"></i>访问量</span>
            </div>
          </header>
          <div class="overview-sales__chart">
            <OverviewChart
              :option="salesOption"
              label="销售额与访问量对比演示柱状图"
            />
          </div>
        </article>
      </div>
      <div class="overview-bottom-row">
        <OverviewOrders
          :result="orders"
          :loading="ordersLoading"
          :error="ordersError"
          :status="status"
          :query="query"
          :page="page"
          :show-filters="showFilters"
          @select="openOrder"
          @create="openDialog('create')"
          @filter="filterOrders"
          @page="changePage"
          @retry="loadOrders"
          @export="exportOrders"
          @toggle-filters="showFilters = !showFilters"
        />
        <div class="overview-summary-column">
          <article class="overview-card overview-reach">
            <div>
              <p>营销触达</p>
              <strong>{{ data.reach.value ?? "待接入" }}</strong>
            </div>
            <button
              class="overview-reach__icon"
              aria-label="查看演示经营分析"
              @click="generateInsight"
            >
              <DashboardIcon name="cart" :size="23" /></button
            ><progress
              :value="data.reach.progress"
              max="100"
              aria-label="演示触达进度"
            ></progress>
            <p class="overview-summary-change">
              <span
                >+{{
                  data.reach.change == null ? "待接入" : data.reach.change + "%"
                }}</span
              >
              较上月
            </p>
          </article>
          <article class="overview-card overview-profit">
            <header>
              <div>
                <strong>{{ formatMoney(data.profit.amount) }}</strong>
                <p>{{ data.source === "api" ? "记录利润" : "总利润" }}</p>
              </div>
              <button
                class="dashboard-icon-button"
                aria-label="查看利润分析"
                @click="generateInsight"
              >
                <DashboardIcon name="more" :size="20" />
              </button>
            </header>
            <div class="overview-profit__chart">
              <OverviewChart :option="profitOption" label="利润演示柱状图" />
            </div>
            <p>
              <span>{{
                data.profit.change == null ? "待接入" : data.profit.change + "%"
              }}</span>
              较上月
            </p>
          </article>
        </div>
        <article class="overview-card overview-budget">
          <header class="overview-card__heading">
            <h2>月度预算</h2>
            <button
              class="dashboard-icon-button"
              aria-label="月度预算操作"
              @click="openDialog('budget')"
            >
              <DashboardIcon name="more" :size="20" />
            </button>
          </header>
          <div class="overview-budget__chart">
            <OverviewChart
              :option="budgetOption"
              :label="
                '已使用月度预算占比 ' +
                (data.budget.planned
                  ? Math.round((data.budget.spent / data.budget.planned) * 100)
                  : 0) +
                '%'
              "
            />
          </div>
          <strong>{{ formatMoney(data.budget.spent) }}</strong>
          <p>掌握预算使用进度，<br />让下一步经营决策更清晰。</p>
          <button
            class="dashboard-primary overview-pill"
            @click="openDialog('budget')"
          >
            调整预算
          </button>
        </article>
      </div>
    </div>
    <OverviewDialogs
      :source="data?.source || 'demo'"
      :kind="dialog"
      :order="selectedOrder"
      :budget="data?.budget"
      :insight="insight"
      :busy="busy"
      :error="mutationError"
      @close="dialog = ''"
      @edit="openDialog('edit')"
      @save-order="saveOrder"
      @save-budget="saveBudget"
      @follow-up="followUp"
    />
  </div>
</template>
