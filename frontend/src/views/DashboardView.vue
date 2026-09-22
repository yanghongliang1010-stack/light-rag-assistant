<!--
  QA Core 模块说明：frontend/src/views/DashboardView.vue
  模块职责：承载运营控制台的独立业务页面与用户操作流程。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 运行监控：服务、导入与问答质量三组聚合指标；不可用时如实降级显示。 */
import { computed, onMounted, ref } from "vue";

import { api } from "../api/client.js";
import { formatTime } from "../state/session.js";
import AppButton from "../components/ui/AppButton.vue";
import AppCard from "../components/ui/AppCard.vue";
import AppMetric from "../components/ui/AppMetric.vue";
import AppSection from "../components/ui/AppSection.vue";

const loading = ref(false);
const windowLabel = ref("尚未读取指标");

const service = ref({ readiness: null, api: null, error: "" });
const imports = ref({ data: null, error: "" });
const ai = ref({ data: null, error: "" });

const isReady = computed(() => service.value.readiness?.status === "ready");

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
  loading.value = true;
  const [readyResult, apiResult, importResult, aiResult] = await Promise.allSettled([
    api.readiness(),
    api.apiMetrics(),
    api.importMetrics(),
    api.aiMetrics(),
  ]);

  service.value =
    readyResult.status === "fulfilled" && apiResult.status === "fulfilled"
      ? { readiness: readyResult.value, api: apiResult.value, error: "" }
      : {
          readiness: null,
          api: null,
          error:
            (readyResult.status === "rejected" && readyResult.reason.message) ||
            (apiResult.status === "rejected" && apiResult.reason.message) ||
            "服务指标暂时无法读取。",
        };

  imports.value =
    importResult.status === "fulfilled"
      ? { data: importResult.value, error: "" }
      : { data: null, error: importResult.reason.message || "正式导入指标尚未配置。" };

  ai.value =
    aiResult.status === "fulfilled"
      ? { data: aiResult.value, error: "" }
      : { data: null, error: aiResult.reason.message || "AI 指标暂时无法读取。" };

  const startedAt = service.value.api?.window_started_at;
  windowLabel.value = startedAt
    ? `进程指标窗口开始于 ${formatTime(startedAt)}；刷新于 ${formatTime(new Date().toISOString())}`
    : `刷新于 ${formatTime(new Date().toISOString())}`;
  loading.value = false;
}

onMounted(refresh);

defineExpose({ refresh });
</script>

<template>
  <div class="view-root">
    <div class="dash__head">
      <p class="helper-text" role="status">{{ windowLabel }}</p>
      <AppButton variant="outline" size="sm" :busy="loading" @click="refresh">刷新监控</AppButton>
    </div>

    <AppCard tone="plain" padding="sm">
      <AppSection
        eyebrow="服务总览"
        title="接口与就绪状态"
        :status="service.error ? '暂时不可用' : isReady ? '服务可响应' : '需要关注'"
        :status-tone="service.error ? 'brick' : isReady ? 'olive' : 'amber'"
      >
        <div class="dash__grid">
          <AppMetric
            label="服务就绪"
            :value="service.error ? '—' : isReady ? '已就绪' : '未就绪'"
            :tone="isReady ? 'olive' : 'amber'"
            :detail="service.error || service.readiness?.components?.[0]?.reason || '未提供原因'"
          />
          <AppMetric
            label="API 请求量"
            :value="displayNumber(service.api?.total_requests)"
            detail="当前进程窗口；不含页面和静态资源"
          />
          <AppMetric
            label="API 5xx 比例"
            :value="displayRate(service.api?.server_error_rate)"
            :tone="(service.api?.server_error_rate || 0) > 0 ? 'brick' : 'ink'"
            :detail="`5xx：${displayNumber(service.api?.server_error_requests)} / ${displayNumber(service.api?.total_requests)} 次 API 请求`"
          />
          <AppMetric
            label="API P95 延迟"
            :value="service.api?.latency?.p95_upper_bound_ms == null ? '暂无样本' : `≤ ${displayNumber(service.api.latency.p95_upper_bound_ms)}`"
            unit="ms"
            detail="延迟桶上界；无样本时不显示数值"
          />
        </div>
      </AppSection>
    </AppCard>

    <AppCard tone="plain" padding="sm">
      <AppSection
        eyebrow="数据导入"
        title="导入质量与等待状态"
        :status="imports.error ? '未配置' : '已读取'"
        :status-tone="imports.error ? 'amber' : 'olive'"
      >
        <div class="dash__grid">
          <AppMetric
            label="终态成功率"
            :value="displayRate(imports.data?.success_rate)"
            tone="olive"
            :detail="`终态：${displayNumber(imports.data?.completed_task_count)} 完成 / ${displayNumber(imports.data?.terminal_task_count)} 次尝试`"
          />
          <AppMetric
            label="等待队列深度"
            :value="displayNumber(imports.data?.queue_depth)"
            detail="当前等待处理的导入任务"
          />
          <AppMetric
            label="最老等待时间"
            :value="imports.data?.oldest_pending_seconds == null ? '暂无等待' : displaySeconds(imports.data.oldest_pending_seconds)"
            detail="从进入 pending 状态起计算"
          />
          <AppMetric
            label="活跃任务"
            :value="displayNumber(imports.data?.active_task_count)"
            detail="validating / processing / indexing"
          />
        </div>
        <p class="dash__note">
          {{
            imports.error ||
            "pending 只是数据库等待队列代理；本页不展示 Redis broker 深度、任务 ID、文件或业务数据。"
          }}
        </p>
      </AppSection>
    </AppCard>

    <AppCard tone="plain" padding="sm">
      <AppSection
        eyebrow="AI 质量"
        title="RAG、降级、模型与缓存"
        :status="ai.error ? '暂时不可用' : '已读取'"
        :status-tone="ai.error ? 'amber' : 'olive'"
      >
        <div class="dash__grid dash__grid--wide">
          <AppMetric
            label="完成问答"
            :value="displayNumber(ai.data?.query_count)"
            :detail="`降级：${displayNumber(ai.data?.degraded_response_count)} 次（${displayRate(ai.data?.degraded_response_rate)}）`"
          />
          <AppMetric
            label="RAG 无结果"
            :value="displayNumber(ai.data?.rag_no_result_count)"
            unit="次"
            detail="分母为已完成授权 RAG 搜索"
          />
          <AppMetric
            label="模型失败"
            :value="displayNumber(ai.data?.model_failure_count)"
            unit="次"
            :tone="(ai.data?.model_failure_count || 0) > 0 ? 'amber' : 'ink'"
            :detail="`未配置：${displayNumber(ai.data?.model_not_configured_count)} 次；各类失败均已分开聚合`"
          />
          <AppMetric
            label="Token"
            :value="`${displayNumber(ai.data?.model_prompt_tokens)} / ${displayNumber(ai.data?.model_completion_tokens)}`"
            :detail="`输入 / 输出 Token；有报告 ${displayNumber(ai.data?.model_usage_reported_count)} 次，未报告 ${displayNumber(ai.data?.model_usage_unreported_count)} 次`"
          />
          <AppMetric
            label="问答缓存命中率"
            :value="ai.data && ai.data.cache_hits + ai.data.cache_misses ? displayRate(ai.data.cache_hit_rate) : '暂无访问'"
            :detail="`问答缓存：命中 ${displayNumber(ai.data?.cache_by_kind?.query_response?.hits)} 次、未命中 ${displayNumber(ai.data?.cache_by_kind?.query_response?.misses)} 次`"
          />
        </div>
        <p class="dash__note">
          {{ ai.error || "AI 指标按当前运行周期聚合，用于观察检索、模型与缓存状态。" }}
        </p>
      </AppSection>
    </AppCard>
  </div>
</template>

<style scoped>
.dash__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4);
}

.dash__grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: var(--space-4);
}

.dash__grid--wide {
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
}

.dash__note {
  margin: var(--space-4) 0 0;
  color: var(--ink-muted);
  font-size: var(--text-sm);
  line-height: var(--leading-snug);
}
</style>
