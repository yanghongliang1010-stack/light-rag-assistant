<script setup>
import { computed } from "vue";
import DashboardIcon from "../ui/DashboardIcon.vue";
import OverviewChart from "./OverviewChart.vue";
import { formatMetric } from "../../services/overview/contract.js";
import { sparkline } from "../../state/overview-charts.js";
const props = defineProps({ metric: { type: Object, required: true } });
const option = computed(() => sparkline(props.metric));
</script>
<!-- 原模板已按要求注释保留；新模板支持服务端来源与缺失值。
<template><article class="overview-stat overview-card" :data-color="metric.color"><div class="overview-stat__head"><span class="overview-stat__icon"><DashboardIcon :name="metric.icon" :size="22" /></span><span class="overview-change" :class="{'is-negative':metric.change<0}">{{metric.change>0?'+':''}}{{metric.change}}%<DashboardIcon name="chevronUp" :size="12" /></span></div><strong class="overview-stat__value">{{formatMetric(metric)}}</strong><p>{{metric.label}}</p><div class="overview-stat__chart"><OverviewChart :option="option" :label="metric.label+'演示趋势'" /></div></article></template>
-->
<template>
  <article class="overview-stat overview-card" :data-color="metric.color">
    <div class="overview-stat__head">
      <span class="overview-stat__icon"
        ><DashboardIcon :name="metric.icon" :size="22" /></span
      ><span
        class="overview-change"
        :class="{ 'is-negative': metric.change < 0 }"
        >{{
          metric.change == null
            ? "待对照"
            : (metric.change > 0 ? "+" : "") + metric.change + "%"
        }}<DashboardIcon name="chevronUp" :size="12"
      /></span>
    </div>
    <strong class="overview-stat__value">{{ formatMetric(metric) }}</strong>
    <p>{{ metric.label }}</p>
    <div class="overview-stat__chart">
      <OverviewChart :option="option" :label="metric.label + '演示趋势'" />
    </div>
  </article>
</template>
