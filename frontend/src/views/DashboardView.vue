<!--
  QA Core 模块说明：frontend/src/views/DashboardView.vue
  模块职责：承载运营控制台的独立业务页面与用户操作流程。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
import DemoDataPanel from "../components/ui/DemoDataPanel.vue";
/** 运行监控：服务、导入与问答质量三组聚合指标；不可用时如实降级显示。 */
import { computed, onBeforeUnmount, onMounted, ref } from "vue";

import { api } from "../api/client.js";
import { appState, setView } from "../state/app.js";
import { observedRate } from "../state/metric-display.js";
import { formatTime } from "../state/session.js";
import { dependencyRows } from "../state/readiness.js";
import AppButton from "../components/ui/AppButton.vue";
import AppCard from "../components/ui/AppCard.vue";
import AppMetric from "../components/ui/AppMetric.vue";
import AppSection from "../components/ui/AppSection.vue";
import AppTag from "../components/ui/AppTag.vue";

const loading = ref(false);
const windowLabel = ref("尚未读取指标");

const service = ref({ readiness: null, api: null, error: "" });
const imports = ref({ data: null, error: "" });
const ai = ref({ data: null, error: "" });
const cache = ref({ data: null, error: "" });
let disposed = false;

const isReady = computed(() => service.value.readiness?.status === "ready");
const dependencies = computed(() => dependencyRows(service.value.readiness));

function displayNumber(value) {
  return Number.isFinite(value) ? new Intl.NumberFormat("zh-CN").format(value) : "—";
}

function displayRate(value) {
  return Number.isFinite(value) ? `${(value * 100).toFixed(1)}%` : "—";
}

function displaySeconds(value) {
  if (!Number.isFinite(value)) return "—";
  if (value < 60) return `${value} 秒`;
  if (value < 3600) return `${Math.floor(value / 60)} 分 ${value % 60} 秒`;
  return `${Math.floor(value / 3600)} 小时 ${Math.floor((value % 3600) / 60)} 分`;
}

async function refresh() {
  if (loading.value) return;
  loading.value = true;
  const epoch = appState.authEpoch;
  const [readyResult, apiResult, importResult, aiResult, cacheResult] = await Promise.allSettled([
    api.readiness(),
    api.apiMetrics(),
    api.importMetrics(),
    api.aiMetrics(),
    api.cacheObservability?.() ?? Promise.reject(new Error("缓存状态读取失败。")),
  ]);
  if (disposed || epoch !== appState.authEpoch) return;

  service.value = {
    readiness: readyResult.status === "fulfilled" ? readyResult.value : null,
    api: apiResult.status === "fulfilled" ? apiResult.value : null,
    error: [readyResult, apiResult].filter(item => item.status === "rejected")
      .map(item => item.reason.message || "服务指标读取失败。请刷新监控。").join(" "),
  };

  imports.value =
    importResult.status === "fulfilled"
      ? { data: importResult.value, error: "" }
      : { data: null, error: importResult.reason.message || "导入指标读取失败。请刷新监控。" };

  ai.value =
    aiResult.status === "fulfilled"
      ? { data: aiResult.value, error: "" }
      : { data: null, error: aiResult.reason.message || "问答指标读取失败。请刷新监控。" };
  cache.value = cacheResult.status === "fulfilled" && cacheResult.value?.query_response
    ? {data: cacheResult.value.query_response, error: ""}
    : {data: null, error: cacheResult.reason?.message || "缓存状态返回格式错误。"};

  const startedAt = service.value.api?.window_started_at;
  windowLabel.value = startedAt
    ? `统计开始 ${formatTime(startedAt)} · 更新 ${formatTime(new Date().toISOString())}`
    : `更新 ${formatTime(new Date().toISOString())}`;
  loading.value = false;
}

onMounted(refresh);
onBeforeUnmount(() => { disposed = true; });

defineExpose({ refresh });
</script>

<template>
  <div class="view-root dashboard-page">
    <section class="dash__head" aria-label="监控操作">
      <div>
        <p class="helper-text" role="status">{{ windowLabel }}</p>
      </div>
      <div class="dash__head-actions">
        <AppButton variant="outline" size="sm" :busy="loading" @click="refresh">刷新监控</AppButton>
      </div>
    </section>

    <AppCard class="dash__section" tone="surface" padding="sm">
      <AppSection
        title="服务状态"
        :status="loading ? '读取中' : service.error ? '读取失败' : isReady ? '' : '未就绪'"
        :status-tone="service.error ? 'brick' : isReady ? 'olive' : 'amber'"
      >
        <div class="dash__grid">
          <AppMetric
            label="服务就绪"
            :value="!service.readiness ? '—' : isReady ? '已就绪' : '未就绪'"
            :tone="isReady ? 'olive' : 'amber'"
          />
          <AppMetric
            label="API 请求量"
            :value="displayNumber(service.api?.total_requests)"
            detail="当前运行周期"
          />
          <AppMetric
            label="API 5xx 比例"
            :value="observedRate(service.api?.server_error_rate, service.api?.total_requests)"
            :tone="(service.api?.server_error_rate || 0) > 0 ? 'brick' : 'ink'"
            :detail="`5xx：${displayNumber(service.api?.server_error_requests)} / ${displayNumber(service.api?.total_requests)} 次 API 请求`"
          />
          <AppMetric
            label="API P95 延迟"
            :value="!service.api ? '—' : service.api.latency?.p95_upper_bound_ms == null ? '暂无样本' : `≤ ${displayNumber(service.api.latency.p95_upper_bound_ms)}`"
            :unit="service.api?.latency?.p95_upper_bound_ms == null ? '' : 'ms'"
            detail="95% 请求的延迟桶上界"
          />
        </div>
        <div v-if="dependencies.length" class="dash__dependencies" aria-label="运行依赖状态">
          <article v-for="item in dependencies" :key="item.name" class="dash__dependency">
            <div><strong>{{ item.label }}</strong><AppTag :tone="item.tone">{{ item.stateLabel }}</AppTag></div>
            <p class="helper-text">{{ item.reason }}</p>
          </article>
        </div>
        <p v-if="service.error" class="dash__note" role="alert">{{ service.error }}</p>
      </AppSection>
    </AppCard>

    <AppCard class="dash__section" tone="surface" padding="sm">
      <AppSection
        title="数据导入"
        :status="loading ? '读取中' : imports.error ? '读取失败' : ''"
        :status-tone="imports.error ? 'amber' : 'olive'"
      >
        <template #actions><AppButton variant="quiet" size="sm" @click="setView('tasks')">查看任务</AppButton></template>
        <div class="dash__grid">
          <AppMetric
            label="终态成功率"
            :value="observedRate(imports.data?.success_rate, imports.data?.terminal_task_count)"
            :tone="imports.data?.terminal_task_count ? 'olive' : 'ink'"
            :detail="`终态：${displayNumber(imports.data?.completed_task_count)} 完成 / ${displayNumber(imports.data?.terminal_task_count)} 次尝试`"
          />
          <AppMetric
            label="等待队列深度"
            :value="displayNumber(imports.data?.queue_depth)"
            detail="当前等待处理的导入任务"
          />
          <AppMetric
            label="最老等待时间"
            :value="!imports.data ? '—' : imports.data.oldest_pending_seconds == null ? '暂无等待' : displaySeconds(imports.data.oldest_pending_seconds)"
            detail="从任务进入等待队列起计算"
          />
          <AppMetric
            label="活跃任务"
            :value="displayNumber(imports.data?.active_task_count)"
            detail="正在校验、处理或建立索引"
          />
        </div>
        <p v-if="imports.error" class="dash__note" role="alert">
          {{ imports.error }}
        </p>
      </AppSection>
    </AppCard>

    <AppCard class="dash__section" tone="surface" padding="sm">
      <AppSection
        title="问答质量"
        :status="loading ? '读取中' : ai.error ? '读取失败' : ''"
        :status-tone="ai.error ? 'amber' : 'olive'"
      >
        <div class="dash__grid dash__grid--wide">
          <AppMetric
            label="完成问答"
            :value="displayNumber(ai.data?.query_count)"
            :detail="`降级：${displayNumber(ai.data?.degraded_response_count)} 次（${displayRate(ai.data?.degraded_response_rate)}）`"
          />
          <AppMetric
            label="知识检索无结果"
            :value="displayNumber(ai.data?.rag_no_result_count)"
            unit="次"
            detail="已完成搜索中未找到资料的次数"
          />
          <AppMetric
            label="模型失败"
            :value="displayNumber(ai.data?.model_failure_count)"
            unit="次"
            :tone="(ai.data?.model_failure_count || 0) > 0 ? 'amber' : 'ink'"
            :detail="`未配置模型：${displayNumber(ai.data?.model_not_configured_count)} 次`"
          />
        </div>
        <details class="dash__details"><summary>用量与缓存</summary><div class="dash__grid dash__grid--details">
          <AppMetric
            label="Token"
            :value="`${displayNumber(ai.data?.model_prompt_tokens)} / ${displayNumber(ai.data?.model_completion_tokens)}`"
            :detail="`输入 / 输出 Token；有报告 ${displayNumber(ai.data?.model_usage_reported_count)} 次，未报告 ${displayNumber(ai.data?.model_usage_unreported_count)} 次`"
          />
          <AppMetric
            label="问答缓存命中率"
            :value="!ai.data ? '—' : ai.data.cache_hits + ai.data.cache_misses ? displayRate(ai.data.cache_hit_rate) : '暂无访问'"
            :detail="`问答缓存：命中 ${displayNumber(ai.data?.cache_by_kind?.query_response?.hits)} 次、未命中 ${displayNumber(ai.data?.cache_by_kind?.query_response?.misses)} 次`"
          />
        </div>
        </details>
        <DemoDataPanel v-if="!loading && !ai.error && ai.data && ai.data.query_count===0" scope="dashboard" />
        <p v-if="ai.error" class="dash__note" role="alert">{{ ai.error }}</p>
      </AppSection>
    </AppCard>
    <AppCard title="缓存保护">
      <p v-if="cache.error" role="alert">{{ cache.error }}</p>
      <div v-else-if="cache.data" class="dash__grid dash__grid--wide">
        <AppMetric label="缓存后端" :value="cache.data.backend === 'memory' ? '本机内存' : cache.data.redis_state === 'unverified' ? 'Redis 未连接' : cache.data.redis_online ? 'Redis 在线' : 'Redis 降级'" />
        <AppMetric label="空值命中" :value="displayNumber(cache.data.negative_hits)" unit="次" />
        <AppMetric label="锁等待 / 超时" :value="displayNumber(cache.data.lock_contentions) + ' / ' + displayNumber(cache.data.wait_timeouts)" />
        <AppMetric label="刷新失败" :value="displayNumber(cache.data.refresh_failures)" unit="次" />
        <AppMetric label="受控超载" :value="displayNumber(cache.data.overloads)" unit="次" />
        <AppMetric label="本机保留容量" :value="displayNumber(cache.data.bytes)" unit="字节" :detail="'上限 ' + displayNumber(cache.data.configuration?.max_bytes) + ' 字节'" />
      </div>
    </AppCard>
  </div>
</template>

<style scoped>
.dashboard-page {
  gap: var(--space-5);
}

/* 监控抬头是一条报头，不是卡片：用发丝线与纸色区分，不借用"当前项"的朱砂条。 */
.dash__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4);
  padding: 0 0 var(--space-4);
  border-bottom: 1px solid var(--line);
}

.dash__head h2 {
  font-size: var(--text-xl);
}

.dash__head .helper-text { margin: 0; }

.dash__head-actions {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}


.dash__section {
  overflow: hidden;
}

.dash__section :deep(.section__head) {
  align-items: center;
  padding: var(--space-1) var(--space-1) var(--space-4);
}

.dash__section :deep(.section__heading h2) {
  font-size: var(--text-lg);
}

.dash__grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--space-4) 0;
}

.dash__grid--wide {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.dash__details { margin-top: var(--space-4); color: var(--ink-muted); font-size: var(--text-sm); }
.dash__details > summary { cursor: pointer; }
.dash__details[open] > summary { margin-bottom: var(--space-3); }
.dash__grid--details { grid-template-columns: repeat(2, minmax(0, 1fr)); }

.dash__grid :deep(.metric) {
  min-height: 100px;
  padding: var(--space-4);
  border: 0;
  border-inline-start: 1px solid var(--line-soft);
  border-radius: 0;
  background: transparent;
  box-shadow: none;
}
.dash__grid :deep(.metric:first-child) { border-inline-start: 0; }

.dash__grid :deep(.metric__number) {
  font-family: var(--font-sans);
  font-size: var(--text-xl);
  font-weight: 700;
}

.dash__note {
  margin: var(--space-4) 0 0;
  color: var(--ink-muted);
  font-size: var(--text-sm);
  line-height: var(--leading-snug);
}

.dash__dependencies {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: var(--space-3);
  margin-top: var(--space-4);
}

.dash__dependency {
  padding: var(--space-3);
  border-top: 1px solid var(--line-soft);
}

.dash__dependency > div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  margin-bottom: var(--space-2);
}

@media (max-width: 1180px) {
  .dash__grid,
  .dash__grid--wide {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .dash__grid :deep(.metric:nth-child(odd)) { border-inline-start: 0; }
}

@media (max-width: 620px) {
  .dash__head,
  .dash__head-actions {
    align-items: flex-start;
    flex-direction: column;
  }

  .dash__head {
    padding: var(--space-4);
  }

  .dash__grid,
  .dash__grid--wide {
    grid-template-columns: 1fr;
  }
}
</style>
