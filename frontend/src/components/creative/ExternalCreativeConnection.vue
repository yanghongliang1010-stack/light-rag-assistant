<script setup>
import { onMounted, onBeforeUnmount, ref } from "vue";
import { appState, notify } from "../../state/app.js";
import { getCreativeService } from "../../services/creative/index.js";
import AppButton from "../ui/AppButton.vue";
const state = ref(null),
  error = ref(""),
  busy = ref(false);
let disposed = false;
async function refresh() {
  const epoch = appState.authEpoch;
  try {
    const service = await getCreativeService();
    // 原仅HTTP来源可读取连接配置；明确展示模式也提供同合同capabilities。
    if (!service.capabilities) return;
    const result = await service.capabilities();
    if (!disposed && epoch === appState.authEpoch) {
      state.value = result;
      error.value = "";
    }
  } catch (e) {
    if (!disposed) error.value = e.message;
  }
}
async function sync() {
  if (busy.value) return;
  const epoch = appState.authEpoch;
  busy.value = true;
  error.value = "";
  try {
    const service = await getCreativeService();
    const result = await service.syncReports();
    if (disposed || epoch !== appState.authEpoch) return;
    notify(
      `已更新 ${result.campaigns} 个计划／${result.rows} 条报表。`,
      "success",
    );
    await refresh();
  } catch (e) {
    if (!disposed && epoch === appState.authEpoch) error.value = e.message;
  } finally {
    busy.value = false;
  }
}
onMounted(refresh);
onBeforeUnmount(() => {
  disposed = true;
});
defineExpose({ refresh });
</script>
<template>
  <section class="creative-section external-creative-connection">
    <header>
      <h2>广告报表只读接入</h2>
      <span class="creative-muted">同步后自动用于智能投放诊断</span>
    </header>
    <p>
      {{ state?.ads_connection?.name || "广告报表连接" }} ·
      {{ state?.ads_connection?.configured ? "已配置，只读同步" : "尚未配置" }}
    </p>
    <p class="creative-muted">
      本页负责外部接口。手工投放报表在“智能投放”导入，商品文件在“商品”上传。
    </p>
    <AppButton
      variant="outline"
      :disabled="!state?.ads_connection?.configured"
      :busy="busy"
      @click="sync"
      >同步广告报表</AppButton
    >
    <p v-if="error" role="alert" class="creative-error">
      {{ error }}
      <button class="creative-link" @click="refresh">重新读取</button>
    </p>
    <details>
      <summary>查看连接配置要求</summary>
      <p>
        管理员配置只读规范化接口
        QA_CORE_CREATIVE_ADS_REPORT_URL、ADS_ALLOWED_HOST、ADS_TOKEN，核对账号、字段与用途后启用
        ADS_READ_ENABLED。接口返回 campaigns 和
        rows；系统完整校验后替换快照。千川等平台原生格式需映射到此合同，不会自动执行投放。
      </p>
    </details>
  </section>
</template>
<style scoped>
.external-creative-connection {
  margin-top: 20px;
}
.external-creative-connection p {
  line-height: 1.7;
}
details {
  margin-top: 14px;
}
details p {
  max-width: 75ch;
  overflow-wrap: anywhere;
}
summary {
  cursor: pointer;
}
</style>
