<!--
  QA Core 模块说明：frontend/src/views/FeedbackView.vue
  模块职责：承载运营控制台的独立业务页面与用户操作流程。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 反馈与设置：只提交受控分类与当前会话引用，不保存问题、回答或自由文本。 */
import { ref } from "vue";

import { api } from "../api/client.js";
import { isSignedIn, notify, openLogin } from "../state/app.js";
import { FEEDBACK_CATEGORIES } from "../state/labels.js";
import { loadSessionId } from "../state/session.js";
import AppButton from "../components/ui/AppButton.vue";
import AppCard from "../components/ui/AppCard.vue";
import AppField from "../components/ui/AppField.vue";
import AppTag from "../components/ui/AppTag.vue";

const category = ref("answer_quality");
const busy = ref(false);
const result = ref("");
const error = ref("");

async function submit() {
  error.value = "";
  result.value = "";
  if (!isSignedIn.value) {
    openLogin("请先登录管理员账号，再提交反馈。");
    return;
  }
  busy.value = true;
  try {
    const body = await api.feedback({
      session_id: loadSessionId(),
      feedback_kind: "needs_improvement",
      category: category.value,
    });
    result.value =
      body.persistence === "postgresql_persisted"
        ? "反馈已持久化并进入管理员处理队列。"
        : "反馈已在本地 Mock 队列登记（进程重启后清空）。";
    notify("反馈已提交。", "success");
  } catch (failure) {
    error.value = failure.message;
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div class="view-root feedback">
    <AppCard
      eyebrow="反馈"
      title="帮助 QA Core 持续改进"
      description="反馈只保存受控分类与当前会话/运行引用，不会保存问题、回答或自由文本；管理员可在处理队列中关联评测与修复。"
    >
      <div class="feedback__form">
        <AppField label="问题分类" required hint="按最接近的类别选择，便于管理员分派处理。">
          <template #default="{ id }">
            <select :id="id" v-model="category">
              <option v-for="item in FEEDBACK_CATEGORIES" :key="item.value" :value="item.value">
                {{ item.label }}
              </option>
            </select>
          </template>
        </AppField>

        <div class="feedback__actions">
          <AppButton variant="primary" :busy="busy" @click="submit">提交“需改进”反馈</AppButton>
          <span v-if="error" class="feedback__note feedback__note--error" role="alert">{{ error }}</span>
          <span v-else-if="result" class="feedback__note feedback__note--ok">{{ result }}</span>
        </div>
      </div>

      <template #footer>
        <div class="feedback__boundary">
          <AppTag tone="outline">取证边界</AppTag>
          <p class="helper-text">
            反馈与运行记录都不包含问题、回答或业务正文；如需排查具体问答，请提交反馈后在会话中说明大致时间与页面路径。
          </p>
        </div>
      </template>
    </AppCard>
  </div>
</template>

<style scoped>
.feedback {
  max-width: 760px;
}

.feedback__form {
  display: grid;
  gap: var(--space-4);
}

.feedback__actions {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex-wrap: wrap;
  padding-top: var(--space-3);
  border-top: 1px solid var(--line-soft);
}

.feedback__note {
  flex: 1 1 220px;
  color: var(--ink-muted);
  font-size: var(--text-sm);
}

.feedback__note--ok {
  color: var(--olive);
}

.feedback__note--error {
  color: var(--brick);
}

.feedback__boundary {
  display: flex;
  align-items: flex-start;
  gap: var(--space-3);
}
</style>
