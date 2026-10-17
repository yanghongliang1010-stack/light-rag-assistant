<script setup>
import { computed } from "vue";
import { setView } from "../../state/app.js";
import AppButton from "../ui/AppButton.vue";
const props = defineProps({ workspace: { type: Object, required: true } });
const models = computed(() => props.workspace.models || []);
</script>
<template>
  <section class="creative-section service-connections">
    <header>
      <h2>服务与数据连接</h2>
      <span class="creative-muted">共用登录、商品目录和任务中心</span>
    </header>
    <p>
      素材、模板、流程与任务保存在服务端。模型密钥由管理员在本机配置，这里只显示连接状态。
    </p>
    <div class="connection-list">
      <article v-for="model in models" :key="model.id">
        <div>
          <strong>{{ model.name }}</strong>
          <p>
            {{
              model.id === "local"
                ? "使用实际上传图片生成拼接视频，无外部模型费用。"
                : model.id === "demo"
                  ? "使用自制示例图与短片；用于体验流程。"
                  : "仅在连接开放、费用上限已配置且本次外发确认后受理。"
            }}
          </p>
        </div>
        <span
          :class="model.configured ? 'connection-ready' : 'creative-muted'"
          >{{ model.configured ? "可使用" : "待配置" }}</span
        >
      </article>
    </div>
    <details>
      <summary>模型配置说明</summary>
      <p>
        火山方舟配置 QA_CORE_CREATIVE_SEEDANCE_API_KEY、IMAGE_MODEL、VIDEO_MODEL
        和两类 COST_CENTS；阿里云使用 QA_CORE_CREATIVE_WAN_
        同名字段。管理员确认外发范围与费用后开启
        QA_CORE_CREATIVE_EXTERNAL_ENABLED。配置不会在页面显示密钥。
      </p>
      <p>
        模型未开放时不能生成真实成品，接口错误会直接显示。已受理任务取消后，平台已产生费用可能仍计费。
      </p>
    </details>
    <div class="creative-actions">
      <AppButton variant="outline" @click="setView('catalog')"
        >管理商品与手工上传</AppButton
      ><AppButton variant="outline" @click="setView('import')"
        >外部数据接入</AppButton
      ><AppButton variant="outline" @click="setView('tasks')"
        >查看全部任务</AppButton
      >
    </div>
  </section>
</template>
<style scoped>
.connection-list article {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  padding: 16px 0;
  border-bottom: 1px solid var(--line-soft);
}
.connection-list p {
  margin: 5px 0 0;
  color: var(--ink-muted);
}
.connection-ready {
  color: var(--green);
  white-space: nowrap;
}
details {
  margin: 18px 0;
  max-width: 75ch;
}
details p {
  overflow-wrap: anywhere;
}
summary {
  cursor: pointer;
}
</style>
