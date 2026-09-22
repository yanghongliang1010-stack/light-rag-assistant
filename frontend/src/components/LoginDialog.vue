<!--
  QA Core 模块说明：frontend/src/components/LoginDialog.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 管理员登录：受控初始化创建账号；登录失败保留服务端请求编号。 */
import { ref, watch } from "vue";

import { appState, closeLogin, notify, performLogin } from "../state/app.js";
import AppButton from "./ui/AppButton.vue";
import AppDialog from "./ui/AppDialog.vue";
import AppField from "./ui/AppField.vue";

const loginName = ref("");
const password = ref("");
const busy = ref(false);
const error = ref("");

watch(
  () => appState.loginOpen,
  (open) => {
    error.value = open ? appState.loginMessage : "";
    if (!open) password.value = "";
  },
);

async function submit() {
  if (busy.value) return;
  if (!loginName.value.trim() || !password.value) {
    error.value = "请填写用户名与密码。";
    return;
  }
  busy.value = true;
  error.value = "";
  try {
    const body = await performLogin(loginName.value.trim(), password.value);
    notify(`已登录：${body.user_id}`, "success");
    closeLogin();
    loginName.value = "";
    password.value = "";
    window.dispatchEvent(new CustomEvent("qa-core:signed-in"));
  } catch (failure) {
    error.value = failure.message;
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <AppDialog
    :open="appState.loginOpen"
    eyebrow="管理员入口"
    title="登录 QA Core"
    description="管理员账号通过受控初始化创建；登录仅用于本机受控操作，不会写入页面日志。"
    @close="closeLogin"
  >
    <AppField label="用户名" required>
      <template #default="{ id }">
        <input
          :id="id"
          v-model="loginName"
          autocomplete="username"
          minlength="3"
          maxlength="64"
          :disabled="busy"
          @keydown.enter.prevent="submit"
        />
      </template>
    </AppField>
    <AppField label="密码" required :error="error">
      <template #default="{ id }">
        <input
          :id="id"
          v-model="password"
          type="password"
          autocomplete="current-password"
          minlength="12"
          maxlength="256"
          :disabled="busy"
          @keydown.enter.prevent="submit"
        />
      </template>
    </AppField>
    <template #footer>
      <AppButton variant="ghost" size="sm" @click="closeLogin">取消</AppButton>
      <AppButton variant="primary" :busy="busy" @click="submit">登录</AppButton>
    </template>
  </AppDialog>
</template>
