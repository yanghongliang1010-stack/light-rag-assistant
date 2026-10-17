<script setup>
import { ref } from "vue";
import DashboardIcon from "../ui/DashboardIcon.vue";
import DashboardTable from "../ui/DashboardTable.vue";
import {
  ORDER_STATUSES,
  formatMoney,
} from "../../services/overview/contract.js";
import { usePopoverDismiss } from "../../state/popover.js";
const props = defineProps({
  result: { type: Object, default: null },
  loading: Boolean,
  error: { type: String, default: "" },
  status: { type: String, default: "" },
  query: { type: String, default: "" },
  page: { type: Number, default: 1 },
  showFilters: Boolean,
});
const emit = defineEmits([
  "select",
  "create",
  "filter",
  "page",
  "retry",
  "export",
  "toggleFilters",
]);
const menuOpen = ref(false);
const menuElement = ref(null);
usePopoverDismiss(menuElement, () => (menuOpen.value = false));
const columns = [
  { key: "date", label: "日期" },
  { key: "channel", label: "订单渠道" },
  { key: "status", label: "状态" },
  { key: "amount", label: "金额", align: "right" },
];
const statusLabel = (value) =>
  ORDER_STATUSES.find((item) => item.value === value)?.label || value;
</script>
<!-- 原模板已按要求注释保留；新模板支持服务端来源与缺失值。
<template>
  <section class="overview-card overview-orders" aria-label="近期演示订单">
    <header class="overview-card__heading"><h2>近期订单</h2><div ref="menuElement" class="dashboard-popover-wrap"><button class="dashboard-icon-button" aria-label="订单操作" :aria-expanded="menuOpen" @click="menuOpen=!menuOpen"><DashboardIcon name="more" :size="20" /></button><div v-if="menuOpen" class="dashboard-popover"><button @click="emit('create');menuOpen=false"><DashboardIcon name="plus" />新增演示订单</button><button @click="emit('toggleFilters');menuOpen=false"><DashboardIcon name="filter" />搜索与筛选</button><button @click="emit('export');menuOpen=false"><DashboardIcon name="download" />导出演示列表</button></div></div></header>
    <div v-if="showFilters" class="overview-orders__filters"><label><span class="sr-only">付款状态</span><select aria-label="付款状态" :value="status" @change="emit('filter',$event.target.value)"><option value="">全部状态</option><option v-for="item in ORDER_STATUSES" :key="item.value" :value="item.value">{{item.label}}</option></select></label><p>{{query?'搜索：'+query:'通过顶部搜索框搜索订单'}}</p></div>
    <div v-if="error" class="overview-inline-state" role="alert"><p>{{error}}</p><button class="dashboard-text-button" @click="emit('retry')">重新读取</button></div>
    <div v-else-if="!result&&loading" class="overview-inline-state" role="status">正在读取订单…</div>
    <div v-else-if="!result?.items.length" class="overview-inline-state" role="status"><DashboardIcon name="search" :size="32" /><p>没有匹配的订单</p><button v-if="status||query" class="dashboard-text-button" @click="emit('filter','')">清除筛选</button></div>
    <DashboardTable v-else :columns="columns" :rows="result.items" caption="近期演示订单" @select="emit('select',$event)">
      <template #cell-date="{row}"><span class="overview-orders__date">{{new Date(row.createdAt).toLocaleDateString('zh-CN',{month:'2-digit',day:'2-digit'})}}, {{new Date(row.createdAt).getFullYear()}}</span><small>{{new Date(row.createdAt).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit',hour12:false})}}</small></template>
      <template #cell-channel="{row}"><div class="overview-orders__channel"><span class="channel-icon" :data-color="row.color"><DashboardIcon :name="row.icon" :size="23" weight="fill" /></span><div><span>{{row.channel}}</span><small>{{row.product}}</small></div></div></template>
      <template #cell-status="{row}"><span class="overview-status" :data-status="row.status">{{statusLabel(row.status)}}</span></template>
      <template #cell-amount="{row}"><strong>{{formatMoney(row.amount)}}</strong></template>
    </DashboardTable>
    <footer v-if="result" class="overview-orders__pagination"><span>{{loading?'更新中…':`共 ${result.total} 笔 · ${page} / ${Math.max(1,Math.ceil(result.total/result.pageSize))} 页`}}</span><div><button class="dashboard-icon-button" aria-label="订单上一页" :disabled="page<=1||loading" @click="emit('page',page-1)"><DashboardIcon name="chevronLeft" :size="15" /></button><button class="dashboard-icon-button" aria-label="订单下一页" :disabled="page>=Math.ceil(result.total/result.pageSize)||loading" @click="emit('page',page+1)"><DashboardIcon name="chevronRight" :size="15" /></button></div></footer>
  </section>
</template>
-->
<template>
  <section class="overview-card overview-orders" aria-label="近期演示订单">
    <header class="overview-card__heading">
      <h2>近期订单</h2>
      <div ref="menuElement" class="dashboard-popover-wrap">
        <button
          class="dashboard-icon-button"
          aria-label="订单操作"
          :aria-expanded="menuOpen"
          @click="menuOpen = !menuOpen"
        >
          <DashboardIcon name="more" :size="20" />
        </button>
        <div v-if="menuOpen" class="dashboard-popover">
          <button
            v-if="result?.editable !== false"
            @click="
              emit('create');
              menuOpen = false;
            "
          >
            <DashboardIcon name="plus" />新增演示订单</button
          ><button
            @click="
              emit('toggleFilters');
              menuOpen = false;
            "
          >
            <DashboardIcon name="filter" />搜索与筛选</button
          ><button
            @click="
              emit('export');
              menuOpen = false;
            "
          >
            <DashboardIcon name="download" />导出演示列表
          </button>
        </div>
      </div>
    </header>
    <div v-if="showFilters" class="overview-orders__filters">
      <label
        ><span class="sr-only">付款状态</span
        ><select
          aria-label="付款状态"
          :value="status"
          @change="emit('filter', $event.target.value)"
        >
          <option value="">全部状态</option>
          <option
            v-for="item in ORDER_STATUSES"
            :key="item.value"
            :value="item.value"
          >
            {{ item.label }}
          </option>
        </select></label
      >
      <p>{{ query ? "搜索：" + query : "通过顶部搜索框搜索订单" }}</p>
    </div>
    <div v-if="error" class="overview-inline-state" role="alert">
      <p>{{ error }}</p>
      <button class="dashboard-text-button" @click="emit('retry')">
        重新读取
      </button>
    </div>
    <div
      v-else-if="!result && loading"
      class="overview-inline-state"
      role="status"
    >
      正在读取订单…
    </div>
    <div
      v-else-if="!result?.items.length"
      class="overview-inline-state"
      role="status"
    >
      <DashboardIcon name="search" :size="32" />
      <p>没有匹配的订单</p>
      <button
        v-if="status || query"
        class="dashboard-text-button"
        @click="emit('filter', '')"
      >
        清除筛选
      </button>
    </div>
    <DashboardTable
      v-else
      :columns="columns"
      :rows="result.items"
      caption="近期演示订单"
      @select="emit('select', $event)"
    >
      <template #cell-date="{ row }"
        ><span class="overview-orders__date"
          >{{
            new Date(row.createdAt).toLocaleDateString("zh-CN", {
              month: "2-digit",
              day: "2-digit",
            })
          }}, {{ new Date(row.createdAt).getFullYear() }}</span
        ><small>{{
          new Date(row.createdAt).toLocaleTimeString("zh-CN", {
            hour: "2-digit",
            minute: "2-digit",
            hour12: false,
          })
        }}</small></template
      >
      <template #cell-channel="{ row }"
        ><div class="overview-orders__channel">
          <span class="channel-icon" :data-color="row.color"
            ><DashboardIcon :name="row.icon" :size="23" weight="fill"
          /></span>
          <div>
            <span>{{ row.channel }}</span
            ><small>{{ row.product }}</small>
          </div>
        </div></template
      >
      <template #cell-status="{ row }"
        ><span class="overview-status" :data-status="row.status">{{
          statusLabel(row.status)
        }}</span></template
      >
      <template #cell-amount="{ row }"
        ><strong>{{ formatMoney(row.amount) }}</strong></template
      >
    </DashboardTable>
    <footer v-if="result" class="overview-orders__pagination">
      <span>{{
        loading
          ? "更新中…"
          : `共 ${result.total} 笔 · ${page} / ${Math.max(1, Math.ceil(result.total / result.pageSize))} 页`
      }}</span>
      <div>
        <button
          class="dashboard-icon-button"
          aria-label="订单上一页"
          :disabled="page <= 1 || loading"
          @click="emit('page', page - 1)"
        >
          <DashboardIcon name="chevronLeft" :size="15" /></button
        ><button
          class="dashboard-icon-button"
          aria-label="订单下一页"
          :disabled="
            page >= Math.ceil(result.total / result.pageSize) || loading
          "
          @click="emit('page', page + 1)"
        >
          <DashboardIcon name="chevronRight" :size="15" />
        </button>
      </div>
    </footer>
  </section>
</template>
