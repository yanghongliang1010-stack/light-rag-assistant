<!-- 旧邮箱注册与C展示实现，按要求注释保存。
〈!--
  QA Core 模块说明：frontend/src/components/AuthPage.vue
  模块职责：提供现有账号登录、新用户注册、邮箱验证码和提交前表单验证。
  主要流程：密码登录或分步校验注册；注册必须通过邮箱验证并明确同意说明。
  使用边界：依赖后端同源认证 API，不保存密码、验证码或邮箱到本地存储。
--〉
<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";

import { api } from "../api/client.js";
import { appState, enterMockExperience, performLogin, performRegistration } from "../state/app.js";
import {
  validateLogin,
  validateRegistration,
  validateRegistrationBasics,
} from "../state/auth-validation.js";
import AppButton from "./ui/AppButton.vue";
import AppField from "./ui/AppField.vue";
import { PhUserCircle, PhLockKey, PhEye, PhEyeSlash, PhEnvelope, PhShieldCheck, PhArrowRight, PhChatCircleDots, PhBooks, PhFlowArrow, PhSparkle, PhInfo } from '@phosphor-icons/vue';
import AuthBackdrop from './auth/AuthBackdrop.vue';
import AgentOrbit from './auth/AgentOrbit.vue';
import './auth/auth-entry.css';
// 仅控制密码字段的可见性，不改变字段值、验证或提交合同。
const passwordVisibility = reactive({ login: false, registration: false, confirmation: false });


defineProps({ message: { type: String, default: "" } });

const activeMode = ref("login");
const step = ref(1);
const busy = ref(false);
const sendingCode = ref(false);
const statusLoaded = ref(false);
// 登录不依赖注册状态接口；旧版后端没有该接口时仍应显示账号密码表单。
const loginAvailable = ref(true);
const mockExperienceAvailable = ref(false);
const registrationAvailable = ref(true);
const registrationStatusError = ref(false);
const registrationMessage = ref("");
const termsVersion = ref("");
const serverError = ref("");
const sentNotice = ref("");
const retryAfter = ref(0);
const loginAttempted = ref(false);
const registrationAttempted = ref(false);
const basicsAttempted = ref(false);
const loginTouched = reactive({ loginName: false, password: false });
const basicTouched = reactive({ loginName: false, email: false, password: false, passwordConfirmation: false });
const loginNameInput = ref(null);
const loginPasswordInput = ref(null);
const accountNameInput = ref(null);
const accountEmailInput = ref(null);
const accountPasswordInput = ref(null);
const confirmationInput = ref(null);
const codeInput = ref(null);
let countdownTimer = null;

const loginForm = reactive({ loginName: "", password: "" });
const registration = reactive({
  loginName: "",
  email: "",
  password: "",
  passwordConfirmation: "",
  code: "",
  termsAccepted: false,
});
const loginErrors = computed(() => validateLogin(loginForm));
const basicsErrors = computed(() => validateRegistrationBasics(registration));
const registrationErrors = computed(() => validateRegistration(registration));
const loginReady = computed(() => Object.keys(loginErrors.value).length === 0);
const basicsReady = computed(() => Object.keys(basicsErrors.value).length === 0);
const registrationReady = computed(() => Object.keys(registrationErrors.value).length === 0);

function showLoginError(field) {
  return (loginAttempted.value || loginTouched[field]) ? loginErrors.value[field] || "" : "";
}
function showBasicsError(field) {
  return (basicsAttempted.value || registrationAttempted.value || basicTouched[field])
    ? basicsErrors.value[field] || ""
    : "";
}
function showRegistrationError(field) {
  return registrationAttempted.value ? registrationErrors.value[field] || "" : "";
}
function focusFirstError(errors, refs) {
  const first = Object.keys(errors)[0];
  const input = refs[first]?.value;
  input?.focus();
}
function clearMessages() {
  serverError.value = "";
  appState.loginMessage = "";
}

async function loadRegistrationStatus() {
  statusLoaded.value = false;
  try {
    const result = await api.registrationStatus();
    registrationAvailable.value = result.available === true;
    registrationStatusError.value = false;
    loginAvailable.value = result.login_available !== false;
    mockExperienceAvailable.value = result.mock_experience_available === true;
    registrationMessage.value = result.message || "";
    termsVersion.value = result.terms_version || "";
  } catch {
    // 状态读取失败时仍调用验证码/注册 API，由服务端返回最终结果。
    registrationAvailable.value = true;
    registrationStatusError.value = true;
    loginAvailable.value = true;
    mockExperienceAvailable.value = false;
    registrationMessage.value = "暂时无法读取注册状态；将直接请求验证码和创建账号接口，是否开放以服务端响应为准。";
  } finally {
    statusLoaded.value = true;
  }
}

async function submitLogin() {
  if (busy.value) return;
  loginAttempted.value = true;
  clearMessages();
  if (!loginReady.value) {
    focusFirstError(loginErrors.value, { loginName: loginNameInput, password: loginPasswordInput });
    return;
  }
  busy.value = true;
  try {
    await performLogin(loginForm.loginName.trim().toLowerCase(), loginForm.password);
    loginForm.loginName = "";
    loginForm.password = "";
    window.dispatchEvent(new CustomEvent("qa-core:signed-in"));
  } catch (error) {
    serverError.value = error.message;
  } finally {
    busy.value = false;
  }
}

function continueRegistration() {
  if (busy.value) return;
  basicsAttempted.value = true;
  registrationAttempted.value = false;
  clearMessages();
  if (!basicsReady.value) {
    focusFirstError(basicsErrors.value, {
      loginName: accountNameInput,
      email: accountEmailInput,
      password: accountPasswordInput,
      passwordConfirmation: confirmationInput,
    });
    return;
  }
  registration.loginName = registration.loginName.trim().toLowerCase();
  registration.email = registration.email.trim().toLowerCase();
  step.value = 2;
}

async function sendCode() {
  if (sendingCode.value || retryAfter.value > 0 || !statusLoaded.value) return;
  basicTouched.email = true;
  const emailError = validateRegistrationBasics(registration).email;
  if (emailError) {
    serverError.value = emailError;
    accountEmailInput.value?.focus();
    return;
  }
  if (!registrationAvailable.value) {
    serverError.value = registrationMessage.value || "邮箱验证码注册暂未开放。";
    return;
  }
  sendingCode.value = true;
  serverError.value = "";
  sentNotice.value = "";
  try {
    const result = await api.sendRegistrationCode(registration.email.trim().toLowerCase());
    sentNotice.value = result.message || "如果此邮箱可以注册，验证码已发送。";
    retryAfter.value = Math.max(0, Number(result.retry_after_seconds) || 0);
    if (retryAfter.value > 0) {
      clearInterval(countdownTimer);
      countdownTimer = window.setInterval(() => {
        retryAfter.value = Math.max(0, retryAfter.value - 1);
        if (!retryAfter.value) {
          clearInterval(countdownTimer);
          countdownTimer = null;
        }
      }, 1000);
    }
    await codeInput.value?.focus();
  } catch (error) {
    serverError.value = error.message;
  } finally {
    sendingCode.value = false;
  }
}

async function submitRegistration() {
  if (busy.value) return;
  registrationAttempted.value = true;
  clearMessages();
  if (!registrationReady.value) {
    focusFirstError(registrationErrors.value, {
      loginName: accountNameInput,
      email: accountEmailInput,
      password: accountPasswordInput,
      passwordConfirmation: confirmationInput,
      code: codeInput,
    });
    return;
  }
  if (!registrationAvailable.value) {
    serverError.value = registrationMessage.value || "邮箱验证码注册暂未开放。";
    return;
  }
  busy.value = true;
  try {
    await performRegistration({
      login_name: registration.loginName.trim().toLowerCase(),
      email: registration.email.trim().toLowerCase(),
      password: registration.password,
      password_confirmation: registration.passwordConfirmation,
      code: registration.code,
      terms_accepted: registration.termsAccepted,
      terms_version: termsVersion.value,
    });
    Object.assign(registration, {
      loginName: "",
      email: "",
      password: "",
      passwordConfirmation: "",
      code: "",
      termsAccepted: false,
    });
    window.dispatchEvent(new CustomEvent("qa-core:signed-in"));
  } catch (error) {
    serverError.value = error.message;
  } finally {
    busy.value = false;
  }
}

function backToAccountDetails() {
  if (busy.value) return;
  step.value = 1;
  registrationAttempted.value = false;
  serverError.value = "";
}

watch(activeMode, () => {
  serverError.value = "";
  sentNotice.value = "";
  loginAttempted.value = false;
  basicsAttempted.value = false;
  registrationAttempted.value = false;
});
watch(() => registration.email, (email, previousEmail) => {
  if (email.trim().toLowerCase() === previousEmail.trim().toLowerCase()) return;
  retryAfter.value = 0;
  registration.code = "";
  sentNotice.value = "";
  if (countdownTimer) clearInterval(countdownTimer);
  countdownTimer = null;
});

onMounted(loadRegistrationStatus);
onBeforeUnmount(() => {
  if (countdownTimer) clearInterval(countdownTimer);
});
</script>

〈!-- 原登录/注册展示模板：保留供对照。内部旧注释转为展示文本。
<template>
  <section class="auth-layout" aria-label="账号登录与注册">
    <aside class="auth-aside">
      <div class="auth-aside__identity">
        <span class="auth-mark" aria-hidden="true"><span>Q</span></span>
        <span class="auth-brand">优点智能 <i>·</i> QA Core</span>
      </div>
      <p class="auth-eyebrow">QA CORE WORKSPACE</p>
      <h1>让业务流程，<br />清晰地向前。</h1>
      <p class="auth-aside__description">安全登录工作台，继续处理问答、知识与执行流程。</p>
      <div class="auth-aside__capabilities" aria-label="工作台能力">
        <div><span>01</span><p><strong>结构化问答</strong><small>用证据回答业务问题</small></p></div>
        <div><span>02</span><p><strong>授权知识</strong><small>资料版本与来源可追溯</small></p></div>
        <div><span>03</span><p><strong>固定工作流</strong><small>步骤清楚，过程可检查</small></p></div>
      </div>
      <div class="auth-orbit" aria-hidden="true"><span></span><i></i><b></b></div>
      <p class="auth-aside__foot"> 请使用本人账号</p>
    </aside>

    <div class="auth-card">
      <header class="auth-card__heading">
        <p class="auth-eyebrow">ACCOUNT ACCESS</p>
        <h2>{{ activeMode === "login" ? "欢迎回来" : "创建账号" }}</h2>
        <p>{{ activeMode === "login" ? "登录后继续使用你的 QA Core 工作台。" : "完成账号信息和邮箱验证，即可进入工作台。" }}</p>
      </header>

      <div class="auth-tabs" role="tablist" aria-label="登录方式">
        <button
          id="auth-tab-login"
          type="button"
          role="tab"
          :aria-selected="activeMode === 'login'"
          aria-controls="auth-panel-login"
          @click="activeMode = 'login'"
        >已有账号</button>
        <button
          id="auth-tab-register"
          type="button"
          role="tab"
          :aria-selected="activeMode === 'register'"
          aria-controls="auth-panel-register"
          @click="activeMode = 'register'"
        >新用户注册</button>
      </div>

      <p v-if="message" class="auth-alert auth-alert--notice" role="status">{{ message }}</p>
      <p v-if="serverError" class="auth-alert" role="alert">{{ serverError }}</p>

      <section
        v-show="activeMode === 'login'"
        id="auth-panel-login"
        class="auth-form"
        role="tabpanel"
        aria-labelledby="auth-tab-login"
      >
        <form v-if="loginAvailable" novalidate @submit.prevent="submitLogin">
          <AppField label="用户名" hint="输入管理员或工作区账号名。" :error="showLoginError('loginName')" required>
            <template #default="{ id, invalid, describedBy }">
              <input
                :id="id"
                ref="loginNameInput"
                v-model="loginForm.loginName"
                autocomplete="username"
                autocapitalize="none"
                spellcheck="false"
                minlength="3"
                maxlength="64"
                :aria-invalid="invalid"
                :aria-describedby="describedBy"
                :disabled="busy"
                @blur="loginTouched.loginName = true"
                @input="loginForm.loginName = loginForm.loginName.toLowerCase()"
              />
            </template>
          </AppField>
          <AppField label="密码" hint="至少 12 个字符。" :error="showLoginError('password')" required>
            <template #default="{ id, invalid, describedBy }">
              <input
                :id="id"
                ref="loginPasswordInput"
                v-model="loginForm.password"
                type="password"
                autocomplete="current-password"
                minlength="12"
                maxlength="256"
                :aria-invalid="invalid"
                :aria-describedby="describedBy"
                :disabled="busy"
                @blur="loginTouched.password = true"
              />
            </template>
          </AppField>
          <AppButton class="auth-submit" variant="primary" type="submit" :busy="busy" block>
            登录工作台
          </AppButton>
        </form>
        <div v-else-if="mockExperienceAvailable" class="auth-demo-entry">
          <span class="auth-demo-entry__mark" aria-hidden="true">◎</span>
          <div>
            <strong>公开合成演示</strong>
            <p>进入使用合成数据的体验工作区，不连接真实账号或业务系统。</p>
            <AppButton class="auth-submit" variant="primary" block @click="enterMockExperience">进入合成演示</AppButton>
          </div>
        </div>
        <div v-else-if="statusLoaded" class="auth-unavailable" role="status">
          <span aria-hidden="true">✳</span>
          <div>
            <strong>登录服务暂不可用</strong>
            <p>{{ registrationMessage || "请联系管理员检查认证服务配置。" }}</p>
          </div>
        </div>
        <p v-if="loginAvailable" class="auth-footnote">如果你还没有账号，请切换到“新用户注册”。</p>
      </section>

      <section
        v-show="activeMode === 'register'"
        id="auth-panel-register"
        class="auth-form auth-form--register"
        role="tabpanel"
        aria-labelledby="auth-tab-register"
      >
        <div v-if="registrationStatusError" class="auth-unavailable auth-unavailable--register" role="status">
          <span aria-hidden="true">✳</span>
          <div>
            <strong>注册状态暂时无法读取</strong>
            <p>{{ registrationMessage }}</p>
          </div>
        </div>
        <div v-else-if="!registrationAvailable" class="auth-unavailable auth-unavailable--register" role="status">
          <span aria-hidden="true">✳</span>
          <div>
            <strong>{{ statusLoaded ? "注册暂未开放" : "正在读取注册状态" }}</strong>
            <p>{{ statusLoaded ? (registrationMessage || "邮箱验证码服务尚未配置。") : "请稍候片刻。" }}</p>
          </div>
        </div>

        <ol class="auth-progress" aria-label="注册步骤">
            <li :class="{ 'is-current': step === 1, 'is-complete': step > 1 }"><span>1</span>账号信息</li>
            <li :class="{ 'is-current': step === 2 }"><span>2</span>邮箱验证与同意</li>
          </ol>

          <form v-if="step === 1" novalidate @submit.prevent="continueRegistration">
            <AppField label="用户名" hint="3–64 位，小写字母开头，可使用数字、点、下划线和连字符。" :error="showBasicsError('loginName')" required>
              <template #default="{ id, invalid, describedBy }">
                <input
                  :id="id"
                  ref="accountNameInput"
                  v-model="registration.loginName"
                  autocomplete="username"
                  autocapitalize="none"
                  spellcheck="false"
                  minlength="3"
                  maxlength="64"
                  :aria-invalid="invalid"
                  :aria-describedby="describedBy"
                  :disabled="busy"
                  @input="registration.loginName = registration.loginName.toLowerCase()"
                  @blur="basicTouched.loginName = true"
                />
              </template>
            </AppField>
            <AppField label="邮箱" hint="用于注册验证码和账号识别，不会显示在个人资料中。" :error="showBasicsError('email')" required>
              <template #default="{ id, invalid, describedBy }">
                <input
                  :id="id"
                  ref="accountEmailInput"
                  v-model="registration.email"
                  type="email"
                  inputmode="email"
                  autocomplete="email"
                  autocapitalize="none"
                  maxlength="320"
                  :aria-invalid="invalid"
                  :aria-describedby="describedBy"
                  :disabled="busy"
                  @input="registration.email = registration.email.toLowerCase()"
                  @blur="basicTouched.email = true"
                />
              </template>
            </AppField>
            <AppField label="设置密码" hint="至少 12 个字符。" :error="showBasicsError('password')" required>
              <template #default="{ id, invalid, describedBy }">
                <input
                  :id="id"
                  ref="accountPasswordInput"
                  v-model="registration.password"
                  type="password"
                  autocomplete="new-password"
                  minlength="12"
                  maxlength="256"
                  :aria-invalid="invalid"
                  :aria-describedby="describedBy"
                  :disabled="busy"
                  @blur="basicTouched.password = true"
                />
              </template>
            </AppField>
            <AppField label="确认密码" :error="showBasicsError('passwordConfirmation')" required>
              <template #default="{ id, invalid, describedBy }">
                <input
                  :id="id"
                  ref="confirmationInput"
                  v-model="registration.passwordConfirmation"
                  type="password"
                  autocomplete="new-password"
                  minlength="12"
                  maxlength="256"
                  :aria-invalid="invalid"
                  :aria-describedby="describedBy"
                  :disabled="busy"
                  @blur="basicTouched.passwordConfirmation = true"
                  @keydown.enter.prevent="continueRegistration"
                />
              </template>
            </AppField>
            <AppButton class="auth-submit" variant="primary" type="submit" :disabled="busy" block>
              下一步：邮箱验证
            </AppButton>
          </form>

          <form v-else novalidate @submit.prevent="submitRegistration">
            <div class="auth-email-destination">
              <span aria-hidden="true">✉</span>
              <p>验证码将发送至 <strong>{{ registration.email }}</strong><small>如果邮箱已注册，请返回“已有账号”使用密码登录。</small></p>
            </div>

            <AppField label="邮箱验证码" hint="输入收到的 6 位数字验证码，10 分钟内有效。" :error="showRegistrationError('code')" required>
              <template #default="{ id, invalid, describedBy }">
                <div class="auth-code-row">
                  <input
                    :id="id"
                    ref="codeInput"
                    v-model="registration.code"
                    inputmode="numeric"
                    autocomplete="one-time-code"
                    pattern="[0-9]{6}"
                    maxlength="6"
                    :aria-invalid="invalid"
                    :aria-describedby="describedBy"
                    :disabled="busy"
                    @input="registration.code = registration.code.replace(/[^0-9]/g, '').slice(0, 6)"
                  />
                  <AppButton
                    variant="outline"
                    size="sm"
                    :busy="sendingCode"
                    :disabled="!statusLoaded || !registrationAvailable || retryAfter > 0 || busy"
                    @click="sendCode"
                  >{{ retryAfter > 0 ? retryAfter + " 秒后重发" : "发送验证码" }}</AppButton>
                </div>
              </template>
            </AppField>
            <p v-if="sentNotice" class="auth-alert auth-alert--notice" role="status">{{ sentNotice }}</p>

            <div class="auth-terms" :class="{ 'is-invalid': showRegistrationError('termsAccepted') }">
              <label class="auth-consent">
                <input v-model="registration.termsAccepted" type="checkbox" :disabled="busy" />
                <span>我已阅读并同意条款与隐私说明。</span>
              </label>
              <p v-if="showRegistrationError('termsAccepted')" class="auth-field-error" role="alert">
                {{ showRegistrationError("termsAccepted") }}
              </p>
              <details class="auth-terms__details">
                <summary>阅读服务条款与隐私说明</summary>
                <div>
                  <h3>服务条款</h3>
                  <p>账号仅用于经授权的 QA Core 工作台操作。新注册账号与现有管理员账号共用同一工作区，并拥有相同的工作台访问权限；工作区数据不是账号私有空间。请勿访问或提交你无权处理的数据。</p>
                  <h3>隐私说明</h3>
                  <p>注册邮箱用于验证码和账号唯一识别，验证后会保存在本项目认证数据库中，不在个人资料页面回显。密码以 Argon2 哈希保存；验证码只保存摘要，10 分钟后失效。验证码发送仅在管理员配置邮件服务后启用。</p>
                </div>
              </details>
            </div>

            <div class="auth-actions">
              <AppButton variant="outline" :disabled="busy" @click="backToAccountDetails">上一步</AppButton>
              〈!-- 原按钮只在提交时校验：<AppButton :busy="busy" type="submit">同意并创建账号</AppButton> --〉
              <AppButton variant="primary" :busy="busy" type="submit" :disabled="busy || sendingCode || !registrationReady || !registrationAvailable">同意并创建账号</AppButton>
            </div>
          </form>
      </section>

      <footer class="auth-card__footer">
        <span class="auth-status-dot" aria-hidden="true"></span>
        本机受控工作区
        <span>·</span>
        登录连接使用加密会话
      </footer>
    </div>
  </section>
</template>

--〉
<template>
  <section class="auth-layout auth-entry" :class="{ 'auth-entry--register': activeMode === 'register' }" aria-label="账号登录与注册">
    <AuthBackdrop />
    <aside class="auth-aside">
      <div class="auth-aside__identity"><span class="auth-mark" aria-hidden="true">Q<span></span></span><span class="auth-brand">优点智能 <i>·</i> QA Core</span></div>
〈!-- 旧版展示代码，按要求注释保留。
      <div class="auth-hero-copy"><h1>让业务流程，<br /><span>清晰地向前。</span></h1><p class="auth-aside__description">安全登录工作台，<br class="auth-mobile-break" />继续处理问答、知识与执行流程。</p></div>
      <AgentOrbit />
      <div class="auth-aside__capabilities" aria-label="工作台能力">
        <div class="auth-feature"><PhChatCircleDots :size="21" aria-hidden="true"/><p><strong>结构化问答</strong><small>AI 驱动的业务问答</small></p></div>
        <div class="auth-feature"><PhBooks :size="21" aria-hidden="true"/><p><strong>授权知识</strong><small>来源可信 · 版本可追踪</small></p></div>
        <div class="auth-feature"><PhFlowArrow :size="21" aria-hidden="true"/><p><strong>固定工作流</strong><small>步骤清晰 · 全程可检查</small></p></div>
      </div>
      <p class="auth-aside__foot"><span></span>从可信的知识，到清晰的行动。</p>

--〉
      <div class="auth-hero-copy"><h1>让业务流程<br /><span>清晰的向前</span></h1></div>
      <AgentOrbit />
    </aside>

    <div class="auth-card">
      <header class="auth-card__heading">
        〈!-- 旧版安全标签：<p class="auth-security"><PhShieldCheck :size="15" aria-hidden="true"/> SECURE WORKSPACE</p> --〉
        <h2>{{ activeMode === "login" ? "欢迎回来" : "创建账号" }}</h2>
        <p>{{ activeMode === "login" ? "登录 QA Core，继续你的工作。" : "完成账号信息和邮箱验证，即可进入工作台。" }}</p>
      </header>

      <div class="auth-tabs" role="tablist" aria-label="登录方式"><span class="auth-tabs__indicator" :class="{ 'is-register': activeMode === 'register' }" aria-hidden="true"></span>
        <button
          id="auth-tab-login"
          type="button"
          role="tab"
          :aria-selected="activeMode === 'login'"
          aria-controls="auth-panel-login"
          @click="activeMode = 'login'"
        >已有账号</button>
        <button
          id="auth-tab-register"
          type="button"
          role="tab"
          :aria-selected="activeMode === 'register'"
          aria-controls="auth-panel-register"
          @click="activeMode = 'register'"
        >新用户注册</button>
      </div>

      <p v-if="message" class="auth-alert auth-alert--notice" role="status">{{ message }}</p>
      <p v-if="serverError" class="auth-alert" role="alert">{{ serverError }}</p>

      <section
        v-show="activeMode === 'login'"
        id="auth-panel-login"
        class="auth-form"
        role="tabpanel"
        aria-labelledby="auth-tab-login"
      >
        <form v-if="loginAvailable" novalidate @submit.prevent="submitLogin">
          <AppField label="用户名" hint="输入管理员或工作区账号名。" :error="showLoginError('loginName')" required>
            <template #default="{ id, invalid, describedBy }">
              <div class="auth-input-wrap"><PhUserCircle class="auth-input-icon" :size="19" aria-hidden="true"/><input placeholder="输入你的账号"
                :id="id"
                ref="loginNameInput"
                v-model="loginForm.loginName"
                autocomplete="username"
                autocapitalize="none"
                spellcheck="false"
                minlength="3"
                maxlength="64"
                :aria-invalid="invalid"
                :aria-describedby="describedBy"
                :disabled="busy"
                @blur="loginTouched.loginName = true"
                @input="loginForm.loginName = loginForm.loginName.toLowerCase()"
              /></div>
            </template>
          </AppField>
          <AppField label="密码" hint="至少 12 个字符。" :error="showLoginError('password')" required>
            <template #default="{ id, invalid, describedBy }">
              <div class="auth-input-wrap"><PhLockKey class="auth-input-icon" :size="19" aria-hidden="true"/><input placeholder="输入你的密码"
                :id="id"
                ref="loginPasswordInput"
                v-model="loginForm.password"
                :type="passwordVisibility.login ? 'text' : 'password'"
                autocomplete="current-password"
                minlength="12"
                maxlength="256"
                :aria-invalid="invalid"
                :aria-describedby="describedBy"
                :disabled="busy"
                @blur="loginTouched.password = true"
              /><button type="button" class="auth-password-toggle" :aria-label="passwordVisibility.login ? '隐藏输入内容' : '显示输入内容'" :aria-pressed="passwordVisibility.login" :disabled="busy" @click="passwordVisibility.login = !passwordVisibility.login"><PhEyeSlash v-if="passwordVisibility.login" :size="19" aria-hidden="true"/><PhEye v-else :size="19" aria-hidden="true"/></button></div>
            </template>
          </AppField>
          <AppButton class="auth-submit" variant="primary" type="submit" :busy="busy" block>
            登录工作台 <PhArrowRight :size="18" aria-hidden="true"/>
          </AppButton>
        </form>
        <div v-else-if="mockExperienceAvailable" class="auth-demo-entry">
          <span class="auth-demo-entry__mark" aria-hidden="true"><PhSparkle :size="23"/></span>
          <div>
            <strong>公开合成演示</strong>
            <p>进入使用合成数据的体验工作区，不连接真实账号或业务系统。</p>
            <AppButton class="auth-submit" variant="primary" block @click="enterMockExperience">进入合成演示</AppButton>
          </div>
        </div>
        <div v-else-if="statusLoaded" class="auth-unavailable" role="status">
          <PhInfo :size="20" aria-hidden="true"/>
          <div>
            <strong>登录服务暂不可用</strong>
            <p>{{ registrationMessage || "请联系管理员检查认证服务配置。" }}</p>
          </div>
        </div>
        <p v-if="loginAvailable" class="auth-footnote">如果你还没有账号，请切换到“新用户注册”。</p>
      </section>

      <section
        v-show="activeMode === 'register'"
        id="auth-panel-register"
        class="auth-form auth-form--register"
        role="tabpanel"
        aria-labelledby="auth-tab-register"
      >
        <div v-if="registrationStatusError" class="auth-unavailable auth-unavailable--register" role="status">
          <PhInfo :size="20" aria-hidden="true"/>
          <div>
            <strong>注册状态暂时无法读取</strong>
            <p>{{ registrationMessage }}</p>
          </div>
        </div>
        <div v-else-if="!registrationAvailable" class="auth-unavailable auth-unavailable--register" role="status">
          <PhInfo :size="20" aria-hidden="true"/>
          <div>
            <strong>{{ statusLoaded ? "注册暂未开放" : "正在读取注册状态" }}</strong>
            <p>{{ statusLoaded ? (registrationMessage || "邮箱验证码服务尚未配置。") : "请稍候片刻。" }}</p>
          </div>
        </div>

        <ol class="auth-progress" aria-label="注册步骤">
            <li :class="{ 'is-current': step === 1, 'is-complete': step > 1 }"><span>1</span>账号信息</li>
            <li :class="{ 'is-current': step === 2 }"><span>2</span>邮箱验证与同意</li>
          </ol>

          <form v-if="step === 1" novalidate @submit.prevent="continueRegistration">
            <AppField label="用户名" hint="3–64 位，小写字母开头，可使用数字、点、下划线和连字符。" :error="showBasicsError('loginName')" required>
              <template #default="{ id, invalid, describedBy }">
                <div class="auth-input-wrap"><PhUserCircle class="auth-input-icon" :size="19" aria-hidden="true"/><input placeholder="设置工作区账号"
                  :id="id"
                  ref="accountNameInput"
                  v-model="registration.loginName"
                  autocomplete="username"
                  autocapitalize="none"
                  spellcheck="false"
                  minlength="3"
                  maxlength="64"
                  :aria-invalid="invalid"
                  :aria-describedby="describedBy"
                  :disabled="busy"
                  @input="registration.loginName = registration.loginName.toLowerCase()"
                  @blur="basicTouched.loginName = true"
                /></div>
              </template>
            </AppField>
            <AppField label="邮箱" hint="用于注册验证码和账号识别，不会显示在个人资料中。" :error="showBasicsError('email')" required>
              <template #default="{ id, invalid, describedBy }">
                <div class="auth-input-wrap"><PhEnvelope class="auth-input-icon" :size="19" aria-hidden="true"/><input placeholder="name@example.com"
                  :id="id"
                  ref="accountEmailInput"
                  v-model="registration.email"
                  type="email"
                  inputmode="email"
                  autocomplete="email"
                  autocapitalize="none"
                  maxlength="320"
                  :aria-invalid="invalid"
                  :aria-describedby="describedBy"
                  :disabled="busy"
                  @input="registration.email = registration.email.toLowerCase()"
                  @blur="basicTouched.email = true"
                /></div>
              </template>
            </AppField>
            <AppField label="设置密码" hint="至少 12 个字符。" :error="showBasicsError('password')" required>
              <template #default="{ id, invalid, describedBy }">
                <div class="auth-input-wrap"><PhLockKey class="auth-input-icon" :size="19" aria-hidden="true"/><input placeholder="至少 12 个字符"
                  :id="id"
                  ref="accountPasswordInput"
                  v-model="registration.password"
                  :type="passwordVisibility.registration ? 'text' : 'password'"
                  autocomplete="new-password"
                  minlength="12"
                  maxlength="256"
                  :aria-invalid="invalid"
                  :aria-describedby="describedBy"
                  :disabled="busy"
                  @blur="basicTouched.password = true"
                /><button type="button" class="auth-password-toggle" :aria-label="passwordVisibility.registration ? '隐藏输入内容' : '显示输入内容'" :aria-pressed="passwordVisibility.registration" :disabled="busy" @click="passwordVisibility.registration = !passwordVisibility.registration"><PhEyeSlash v-if="passwordVisibility.registration" :size="19" aria-hidden="true"/><PhEye v-else :size="19" aria-hidden="true"/></button></div>
              </template>
            </AppField>
            <AppField label="确认密码" :error="showBasicsError('passwordConfirmation')" required>
              <template #default="{ id, invalid, describedBy }">
                <div class="auth-input-wrap"><PhLockKey class="auth-input-icon" :size="19" aria-hidden="true"/><input placeholder="再次输入密码"
                  :id="id"
                  ref="confirmationInput"
                  v-model="registration.passwordConfirmation"
                  :type="passwordVisibility.confirmation ? 'text' : 'password'"
                  autocomplete="new-password"
                  minlength="12"
                  maxlength="256"
                  :aria-invalid="invalid"
                  :aria-describedby="describedBy"
                  :disabled="busy"
                  @blur="basicTouched.passwordConfirmation = true"
                  @keydown.enter.prevent="continueRegistration"
                /><button type="button" class="auth-password-toggle" :aria-label="passwordVisibility.confirmation ? '隐藏输入内容' : '显示输入内容'" :aria-pressed="passwordVisibility.confirmation" :disabled="busy" @click="passwordVisibility.confirmation = !passwordVisibility.confirmation"><PhEyeSlash v-if="passwordVisibility.confirmation" :size="19" aria-hidden="true"/><PhEye v-else :size="19" aria-hidden="true"/></button></div>
              </template>
            </AppField>
            <AppButton class="auth-submit" variant="primary" type="submit" :disabled="busy" block>
              下一步：邮箱验证
            </AppButton>
          </form>

          <form v-else novalidate @submit.prevent="submitRegistration">
            <div class="auth-email-destination">
              <PhEnvelope :size="20" aria-hidden="true"/>
              <p>验证码将发送至 <strong>{{ registration.email }}</strong><small>如果邮箱已注册，请返回“已有账号”使用密码登录。</small></p>
            </div>

            <AppField label="邮箱验证码" hint="输入收到的 6 位数字验证码，10 分钟内有效。" :error="showRegistrationError('code')" required>
              <template #default="{ id, invalid, describedBy }">
                <div class="auth-code-row">
                  <input
                    :id="id"
                    ref="codeInput"
                    v-model="registration.code"
                    inputmode="numeric"
                    autocomplete="one-time-code"
                    pattern="[0-9]{6}"
                    maxlength="6"
                    :aria-invalid="invalid"
                    :aria-describedby="describedBy"
                    :disabled="busy"
                    @input="registration.code = registration.code.replace(/[^0-9]/g, '').slice(0, 6)"
                  />
                  <AppButton
                    variant="outline"
                    size="sm"
                    :busy="sendingCode"
                    :disabled="!statusLoaded || !registrationAvailable || retryAfter > 0 || busy"
                    @click="sendCode"
                  >{{ retryAfter > 0 ? retryAfter + " 秒后重发" : "发送验证码" }}</AppButton>
                </div>
              </template>
            </AppField>
            <p v-if="sentNotice" class="auth-alert auth-alert--notice" role="status">{{ sentNotice }}</p>

            <div class="auth-terms" :class="{ 'is-invalid': showRegistrationError('termsAccepted') }">
              <label class="auth-consent">
                <input v-model="registration.termsAccepted" type="checkbox" :disabled="busy" />
                <span>我已阅读并同意条款与隐私说明。</span>
              </label>
              <p v-if="showRegistrationError('termsAccepted')" class="auth-field-error" role="alert">
                {{ showRegistrationError("termsAccepted") }}
              </p>
              <details class="auth-terms__details">
                <summary>阅读服务条款与隐私说明</summary>
                <div>
                  <h3>服务条款</h3>
                  <p>账号仅用于经授权的 QA Core 工作台操作。新注册账号与现有管理员账号共用同一工作区，并拥有相同的工作台访问权限；工作区数据不是账号私有空间。请勿访问或提交你无权处理的数据。</p>
                  <h3>隐私说明</h3>
                  <p>注册邮箱用于验证码和账号唯一识别，验证后会保存在本项目认证数据库中，不在个人资料页面回显。密码以 Argon2 哈希保存；验证码只保存摘要，10 分钟后失效。验证码发送仅在管理员配置邮件服务后启用。</p>
                </div>
              </details>
            </div>

            <div class="auth-actions">
              <AppButton variant="outline" :disabled="busy" @click="backToAccountDetails">上一步</AppButton>
              〈!-- 原按钮只在提交时校验：<AppButton :busy="busy" type="submit">同意并创建账号</AppButton> --〉
              <AppButton variant="primary" :busy="busy" type="submit" :disabled="busy || sendingCode || !registrationReady || !registrationAvailable">同意并创建账号</AppButton>
            </div>
          </form>
      </section>

      <footer class="auth-card__footer">
        <span class="auth-status-dot" aria-hidden="true"></span>
        本机受控工作区
        <span>·</span>
        请使用本人账号
      </footer>
    </div>
  </section>
</template>

<style scoped>
/* 原登录/注册样式，2026-10-13按指定Aurora方向替换。

.auth-layout { display: grid; grid-template-columns: minmax(280px,.88fr) minmax(420px,1.12fr); width: min(100%,1000px); min-height: 590px; margin: auto; overflow: hidden; border: 1px solid var(--line); border-radius: 18px; background: var(--surface); box-shadow: 0 22px 70px rgb(65 43 25 / .1); }
.auth-aside { position: relative; isolation: isolate; display: flex; flex-direction: column; overflow: hidden; padding: 38px clamp(26px,4vw,52px) 28px; background: var(--surface-warm); }
.auth-aside__identity { display: flex; align-items: center; gap: 11px; }
.auth-mark { display: grid; place-items: center; width: 36px; height: 36px; border-radius: 11px 11px 11px 4px; background: var(--seal-solid); color: var(--seal-ink); font-family: var(--font-serif); font-size: 19px; font-weight: 700; }
.auth-mark span { transform: translateY(-1px); }
.auth-brand { color: var(--ink); font-size: 14px; font-weight: 650; letter-spacing: .01em; }
.auth-brand i { color: var(--seal); font-style: normal; }
.auth-eyebrow { margin: 50px 0 12px; color: var(--seal-deep); font-family: var(--font-mono); font-size: 10px; font-weight: 600; letter-spacing: .16em; }
.auth-aside h1 { position: relative; z-index: 1; margin: 0; color: var(--ink); font-size: clamp(28px,3.1vw,39px); font-weight: 640; letter-spacing: -.035em; line-height: 1.33; }
.auth-aside__description { position: relative; z-index: 1; max-width: 290px; margin: 15px 0 0; color: var(--ink-muted); font-size: 13px; line-height: 1.8; }
.auth-aside__capabilities { position: relative; z-index: 1; display: grid; gap: 18px; margin-top: auto; padding-top: 38px; }
.auth-aside__capabilities > div { display: flex; align-items: center; gap: 13px; }
.auth-aside__capabilities > div > span { color: var(--seal); font-family: var(--font-mono); font-size: 11px; }
.auth-aside__capabilities p { display: grid; gap: 3px; margin: 0; }
.auth-aside__capabilities strong { color: var(--ink-soft); font-size: 12px; font-weight: 600; }
.auth-aside__capabilities small { color: var(--ink-muted); font-size: 11px; }
.auth-aside__foot { position: relative; z-index: 1; margin: 26px 0 0; color: var(--ink-faint); font-size: 10px; }
.auth-orbit { position: absolute; z-index: -1; top: 27%; right: -102px; width: 230px; height: 230px; border: 1px solid color-mix(in srgb,var(--seal-line) 72%,transparent); border-radius: 50%; opacity: .66; }
.auth-orbit::before,.auth-orbit::after { position: absolute; inset: 18px; border: 1px solid color-mix(in srgb,var(--seal-line) 52%,transparent); border-radius: 50%; content: ""; }
.auth-orbit::after { inset: 43px; }
.auth-orbit span,.auth-orbit i,.auth-orbit b { position: absolute; width: 7px; height: 7px; border-radius: 50%; background: var(--seal); }
.auth-orbit span { top: 42px; left: 35px; }
.auth-orbit i { right: 38px; bottom: 48px; width: 5px; height: 5px; background: var(--amber); }
.auth-orbit b { top: 50%; left: 50%; width: 12px; height: 12px; background: var(--coral); box-shadow: 0 0 0 10px color-mix(in srgb,var(--coral-soft) 70%,transparent); }
.auth-card { display: flex; flex-direction: column; align-self: stretch; min-width: 0; padding: 38px clamp(28px,5vw,60px) 22px; }
.auth-card__heading .auth-eyebrow { margin: 1px 0 13px; }
.auth-card__heading h2 { margin: 0; color: var(--ink); font-size: 27px; font-weight: 630; letter-spacing: -.025em; }
.auth-card__heading > p:last-child { margin: 8px 0 0; color: var(--ink-muted); font-size: 12px; line-height: 1.7; }
.auth-tabs { display: grid; grid-template-columns: 1fr 1fr; gap: 4px; margin: 26px 0 19px; padding: 4px; border-radius: 9px; background: var(--surface-sunk); }
.auth-tabs button { min-height: 36px; border-radius: 6px; color: var(--ink-muted); font-size: 12px; transition: color var(--dur) var(--ease), background var(--dur) var(--ease), box-shadow var(--dur) var(--ease); }
.auth-tabs button[aria-selected="true"] { background: var(--surface); color: var(--ink); box-shadow: 0 1px 3px rgb(52 44 39 / .09); font-weight: 650; }
.auth-form { flex: 1; }
.auth-form form { display: grid; gap: 15px; }
.auth-submit { margin-top: 5px; min-height: 43px; }
.auth-footnote { margin: 17px 0 0; color: var(--ink-faint); font-size: 11px; text-align: center; }
.auth-alert { margin: 0 0 14px; padding: 10px 12px; border: 1px solid var(--brick-line); border-radius: 7px; background: var(--brick-soft); color: var(--brick); font-size: 12px; line-height: 1.65; }
.auth-alert--notice { border-color: var(--olive-line); background: var(--olive-soft); color: var(--olive); }
.auth-unavailable { display: flex; gap: 13px; margin-top: 4px; padding: 18px 16px; border: 1px solid var(--line-soft); border-radius: 10px; background: var(--surface-warm); }
.auth-unavailable--register { margin: 0 0 14px; padding: 11px 14px; }
.auth-unavailable > span { color: var(--seal); font-size: 20px; }
.auth-unavailable strong { color: var(--ink); font-size: 13px; }
.auth-unavailable p { margin: 5px 0 0; color: var(--ink-muted); font-size: 11px; line-height: 1.7; }
.auth-progress { display: flex; gap: 20px; margin: -3px 0 18px; padding: 0; list-style: none; }
.auth-progress li { display: inline-flex; align-items: center; gap: 7px; color: var(--ink-faint); font-size: 11px; }
.auth-progress li span { display: grid; place-items: center; width: 21px; height: 21px; border: 1px solid var(--line); border-radius: 50%; font-family: var(--font-mono); font-size: 10px; }
.auth-progress li.is-current { color: var(--seal-deep); font-weight: 650; }
.auth-progress li.is-current span,.auth-progress li.is-complete span { border-color: var(--seal-line); background: var(--seal-wash); color: var(--seal-deep); }
.auth-code-row { display: flex; align-items: center; gap: 9px; }
.auth-code-row input { flex: 1; min-width: 0; letter-spacing: .18em; font-family: var(--font-mono); }
.auth-email-destination { display: flex; align-items: flex-start; gap: 12px; padding: 12px 13px; border: 1px solid var(--line-soft); border-radius: 8px; background: var(--surface-warm); color: var(--ink-muted); }
.auth-email-destination > span { color: var(--seal); }
.auth-email-destination p { display: grid; gap: 4px; margin: 0; font-size: 11px; line-height: 1.55; }
.auth-email-destination strong { overflow-wrap: anywhere; color: var(--ink); font-size: 12px; }
.auth-email-destination small { color: var(--ink-faint); font-size: 10px; }
.auth-terms { padding: 13px 14px; border: 1px solid var(--line-soft); border-radius: 8px; background: var(--surface-warm); }
.auth-terms.is-invalid { border-color: var(--brick-line); }
.auth-consent { display: flex; align-items: flex-start; gap: 9px; color: var(--ink-soft); font-size: 11px; line-height: 1.65; cursor: pointer; }
.auth-consent input { flex: none; width: 15px; height: 15px; margin: 1px 0 0; accent-color: var(--seal); }
.auth-field-error { margin: 7px 0 0 24px; color: var(--brick); font-size: 10px; }
.auth-demo-entry { display: flex; gap: 14px; margin-top: 4px; padding: 20px 17px; border: 1px solid var(--line-soft); border-radius: 10px; background: var(--surface-warm); }
.auth-demo-entry__mark { display: grid; flex: none; place-items: center; width: 38px; height: 38px; border-radius: 10px; background: var(--seal-wash); color: var(--seal-deep); font-size: 23px; }
.auth-demo-entry strong { color: var(--ink); font-size: 13px; }
.auth-demo-entry p { margin: 6px 0 15px; color: var(--ink-muted); font-size: 11px; line-height: 1.7; }
.auth-terms__details { margin: 9px 0 0 24px; color: var(--ink-muted); }
.auth-terms__details summary { width: fit-content; color: var(--seal-deep); font-size: 10px; cursor: pointer; }
.auth-terms__details > div { max-height: 150px; overflow: auto; padding: 5px 3px 1px 0; }
.auth-terms__details h3 { margin: 8px 0 3px; color: var(--ink-soft); font-size: 10px; }
.auth-terms__details p { margin: 0; font-size: 10px; line-height: 1.65; }
.auth-actions { display: flex; justify-content: space-between; gap: 12px; margin-top: 2px; }
.auth-card__footer { display: flex; align-items: center; justify-content: center; gap: 8px; margin-top: auto; padding-top: 20px; color: var(--ink-faint); font-size: 9px; }
.auth-status-dot { width: 6px; height: 6px; border-radius: 50%; background: var(--olive); box-shadow: 0 0 0 3px var(--olive-soft); }
@media (max-width: 820px) {
  .auth-layout { grid-template-columns: 1fr; width: min(100%,560px); min-height: 0; }
  .auth-aside { min-height: 185px; padding: 23px 27px 19px; }
  .auth-eyebrow { margin-top: 22px; }
  .auth-aside h1 { font-size: 25px; }
  .auth-aside__description { margin-top: 8px; }
  .auth-aside__capabilities,.auth-aside__foot { display: none; }
  .auth-orbit { top: 4px; right: -115px; }
  .auth-card { padding: 27px; }
  .auth-card__footer { padding-top: 22px; }
}
@media (max-height: 700px) {
  .auth-layout { min-height: 0; }
  .auth-card { padding-block: 22px 16px; }
  .auth-tabs { margin-block: 15px 12px; }
  .auth-form--register > .auth-unavailable { margin-bottom: 10px; }
  .auth-progress { margin-bottom: 12px; }
  .auth-card__footer { padding-top: 12px; }
}
@media (max-height: 700px) and (max-width: 820px) {
  .auth-aside { min-height: 140px; padding-block: 16px 14px; }
  .auth-eyebrow { margin-top: 14px; }
}
@media (max-width: 480px) {
  .auth-layout { border-radius: 13px; }
  .auth-card { padding: 24px 19px 19px; }
  .auth-code-row { align-items: stretch; flex-direction: column; }
  .auth-code-row :deep(.btn) { width: 100%; min-height: 36px; }
  .auth-actions :deep(.btn) { flex: 1; padding-inline: 9px; }
}
@media (prefers-reduced-motion: reduce) {
  .auth-tabs button { transition: none; }
}

*/
</style>

-->
<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue';
import { PhUserCircle, PhLockKey, PhEye, PhEyeSlash, PhArrowRight, PhInfo } from '@phosphor-icons/vue';
import { api } from '../api/client.js';
import { appState, enterMockExperience, performLogin, performRegistration } from '../state/app.js';
import { validateLogin, validateAccountRegistration } from '../state/auth-validation.js';
import AppField from './ui/AppField.vue';
import AppButton from './ui/AppButton.vue';
import AuthBackdrop from './auth/AuthBackdrop.vue';
import AgentOrbit from './auth/AgentOrbit.vue';
import './auth/auth-entry.css';
defineProps({ message: { type: String, default: '' } });
const activeMode = ref('login'), busy = ref(false), serverError = ref('');
const loginAvailable = ref(true), mockExperienceAvailable = ref(false), registrationAvailable = ref(false);
const statusLoaded = ref(false), registrationStatusError = ref(false), registrationMessage = ref(''), termsVersion = ref('');
const loginForm = reactive({ loginName: '', password: '' });
const registration = reactive({ loginName: '', password: '', passwordConfirmation: '', termsAccepted: false });
const passwordVisibility = reactive({ login: false, registration: false, confirmation: false });
const loginAttempted = ref(false), registrationAttempted = ref(false);
const touched = reactive({ loginName: false, password: false, account: false, newPassword: false, confirmation: false });
const loginNameInput = ref(null), loginPasswordInput = ref(null), accountNameInput = ref(null), accountPasswordInput = ref(null), confirmationInput = ref(null);
const loginErrors = computed(() => validateLogin(loginForm));
const registrationErrors = computed(() => validateAccountRegistration(registration));
const registrationReady = computed(() => Object.keys(registrationErrors.value).length === 0);
function showLoginError(field) { return loginAttempted.value || touched[field] ? loginErrors.value[field] || '' : ''; }
function showAccountError(field) {
  const map = { loginName: 'account', password: 'newPassword', passwordConfirmation: 'confirmation' };
  return registrationAttempted.value || touched[map[field]] ? registrationErrors.value[field] || '' : '';
}
async function loadRegistrationStatus() {
  try {
    const result = await api.registrationStatus();
    loginAvailable.value = result.login_available !== false;
    mockExperienceAvailable.value = result.mock_experience_available === true;
    registrationAvailable.value = result.available === true;
    registrationMessage.value = result.message || '';
    termsVersion.value = result.terms_version || '';
    registrationStatusError.value = false;
  } catch (error) {
    registrationStatusError.value = true;
    registrationMessage.value = error.message;
  } finally { statusLoaded.value = true; }
}
async function submitLogin() {
  if (busy.value) return;
  loginAttempted.value = true; serverError.value = ''; appState.loginMessage = '';
  if (Object.keys(loginErrors.value).length) {
    (loginErrors.value.loginName ? loginNameInput : loginPasswordInput).value?.focus(); return;
  }
  busy.value = true;
  try {
    await performLogin(loginForm.loginName.trim().toLowerCase(), loginForm.password);
    loginForm.password = ''; window.dispatchEvent(new CustomEvent('qa-core:signed-in'));
  } catch (error) { serverError.value = error.message; }
  finally { busy.value = false; }
}
async function submitRegistration() {
  if (busy.value) return;
  registrationAttempted.value = true; serverError.value = ''; appState.loginMessage = '';
  if (!registrationReady.value) {
    const refs = { loginName: accountNameInput, password: accountPasswordInput, passwordConfirmation: confirmationInput };
    refs[Object.keys(registrationErrors.value)[0]]?.value?.focus(); return;
  }
  if (!registrationAvailable.value || !termsVersion.value) { serverError.value = registrationMessage.value || '账号注册暂未开放。'; return; }
  busy.value = true;
  try {
    await performRegistration({ login_name: registration.loginName.trim().toLowerCase(),
      password: registration.password, password_confirmation: registration.passwordConfirmation,
      terms_accepted: registration.termsAccepted, terms_version: termsVersion.value });
    registration.password = ''; registration.passwordConfirmation = '';
    window.dispatchEvent(new CustomEvent('qa-core:signed-in'));
  } catch (error) { serverError.value = error.message; }
  finally { busy.value = false; }
}
watch(activeMode, () => { serverError.value = ''; loginAttempted.value = false; registrationAttempted.value = false; });
onMounted(loadRegistrationStatus);
</script>
<template>
  <section class="auth-layout auth-entry auth-entry--adaptive" :class="{ 'auth-entry--register': activeMode === 'register' }" aria-label="账号登录与注册">
    <AuthBackdrop />
    <aside class="auth-aside">
      <div class="auth-aside__identity"><span class="auth-mark" aria-hidden="true">Q</span><span class="auth-brand">优点智能 <i>·</i> QA Core</span></div>
      <div class="auth-hero-copy"><h1>让业务流程<br /><span>清晰的向前</span></h1></div>
      <AgentOrbit />
    </aside>
    <div class="auth-card">
      <header class="auth-card__heading"><h2>{{ activeMode === 'login' ? '欢迎回来' : '创建账号' }}</h2><p>{{ activeMode === 'login' ? '登录 QA Core，继续你的工作。' : '设置账号和密码，即可进入工作台。' }}</p></header>
      <div class="auth-tabs" role="tablist" aria-label="登录方式"><span class="auth-tabs__indicator" :class="{ 'is-register': activeMode === 'register' }" aria-hidden="true"></span>
        <button id="auth-tab-login" type="button" role="tab" :aria-selected="activeMode === 'login'" aria-controls="auth-panel-login" :disabled="busy" @click="activeMode = 'login'">已有账号</button>
        <button id="auth-tab-register" type="button" role="tab" :aria-selected="activeMode === 'register'" aria-controls="auth-panel-register" :disabled="busy" @click="activeMode = 'register'">新用户注册</button>
      </div>
      <p v-if="serverError || message || appState.loginMessage" class="auth-alert" role="alert">{{ serverError || message || appState.loginMessage }}</p>
      <section v-show="activeMode === 'login'" id="auth-panel-login" class="auth-form" role="tabpanel" aria-labelledby="auth-tab-login">
        <div v-if="!loginAvailable" class="auth-unavailable"><PhInfo :size="22" aria-hidden="true"/><div><strong>登录服务暂不可用</strong><p>请重试连接或联系管理员。</p><AppButton @click="loadRegistrationStatus">重试连接</AppButton><AppButton v-if="mockExperienceAvailable" @click="enterMockExperience">进入演示工作台</AppButton></div></div>
        <form v-else novalidate @submit.prevent="submitLogin">
          <AppField label="用户名" required hint="输入你的工作区账号。" :error="showLoginError('loginName')"><template #default="{ id, invalid, describedBy }"><div class="auth-input-wrap"><PhUserCircle class="auth-input-icon" :size="19" aria-hidden="true"/><input :id="id" ref="loginNameInput" v-model="loginForm.loginName" autocomplete="username" maxlength="64" placeholder="输入你的账号" :aria-invalid="invalid" :aria-describedby="describedBy" :disabled="busy" @blur="touched.loginName = true" /></div></template></AppField>
          <AppField label="密码" required hint="至少 12 个字符。" :error="showLoginError('password')"><template #default="{ id, invalid, describedBy }"><div class="auth-input-wrap"><PhLockKey class="auth-input-icon" :size="19" aria-hidden="true"/><input :id="id" ref="loginPasswordInput" v-model="loginForm.password" :type="passwordVisibility.login ? 'text' : 'password'" autocomplete="current-password" maxlength="256" placeholder="输入你的密码" :aria-invalid="invalid" :aria-describedby="describedBy" :disabled="busy" @blur="touched.password = true"/><button type="button" class="auth-password-toggle" :aria-label="passwordVisibility.login ? '隐藏输入内容' : '显示输入内容'" :aria-pressed="passwordVisibility.login" :disabled="busy" @click="passwordVisibility.login = !passwordVisibility.login"><PhEyeSlash v-if="passwordVisibility.login" :size="19" aria-hidden="true"/><PhEye v-else :size="19" aria-hidden="true"/></button></div></template></AppField>
          <AppButton variant="primary" type="submit" class="auth-submit" block :busy="busy">登录工作台<PhArrowRight :size="18" aria-hidden="true"/></AppButton>
        </form>
        <p v-if="loginAvailable" class="auth-footnote">还没有账号？切换到“新用户注册”。</p>
      </section>
      <section v-show="activeMode === 'register'" id="auth-panel-register" class="auth-form auth-form--register" role="tabpanel" aria-labelledby="auth-tab-register">
        <p v-if="statusLoaded && !registrationAvailable" class="auth-alert" role="alert">{{ registrationMessage || '账号注册暂未开放。' }} <button v-if="registrationStatusError" @click="loadRegistrationStatus">重试读取</button></p>
        <form novalidate @submit.prevent="submitRegistration">
          <AppField label="用户名" required hint="3–64 位，小写字母开头，可含数字、点、下划线和连字符。" :error="showAccountError('loginName')"><template #default="{ id, invalid, describedBy }"><div class="auth-input-wrap"><PhUserCircle class="auth-input-icon" :size="19" aria-hidden="true"/><input :id="id" ref="accountNameInput" v-model="registration.loginName" autocomplete="username" maxlength="64" placeholder="3–64位，字母开头" :aria-invalid="invalid" :aria-describedby="describedBy" :disabled="busy" @blur="touched.account = true"/></div></template></AppField>
          <AppField label="设置密码" required hint="12–256 个字符。" :error="showAccountError('password')"><template #default="{ id, invalid, describedBy }"><div class="auth-input-wrap"><PhLockKey class="auth-input-icon" :size="19" aria-hidden="true"/><input :id="id" ref="accountPasswordInput" v-model="registration.password" :type="passwordVisibility.registration ? 'text' : 'password'" autocomplete="new-password" maxlength="256" placeholder="至少 12 个字符" :aria-invalid="invalid" :aria-describedby="describedBy" :disabled="busy" @blur="touched.newPassword = true"/><button type="button" class="auth-password-toggle" :aria-label="passwordVisibility.registration ? '隐藏输入内容' : '显示输入内容'" :aria-pressed="passwordVisibility.registration" :disabled="busy" @click="passwordVisibility.registration = !passwordVisibility.registration"><PhEyeSlash v-if="passwordVisibility.registration" :size="19" aria-hidden="true"/><PhEye v-else :size="19" aria-hidden="true"/></button></div></template></AppField>
          <AppField label="确认密码" required :error="showAccountError('passwordConfirmation')"><template #default="{ id, invalid, describedBy }"><div class="auth-input-wrap"><PhLockKey class="auth-input-icon" :size="19" aria-hidden="true"/><input :id="id" ref="confirmationInput" v-model="registration.passwordConfirmation" :type="passwordVisibility.confirmation ? 'text' : 'password'" autocomplete="new-password" maxlength="256" placeholder="再次输入密码" :aria-invalid="invalid" :aria-describedby="describedBy" :disabled="busy" @blur="touched.confirmation = true"/><button type="button" class="auth-password-toggle" :aria-label="passwordVisibility.confirmation ? '隐藏输入内容' : '显示输入内容'" :aria-pressed="passwordVisibility.confirmation" :disabled="busy" @click="passwordVisibility.confirmation = !passwordVisibility.confirmation"><PhEyeSlash v-if="passwordVisibility.confirmation" :size="19" aria-hidden="true"/><PhEye v-else :size="19" aria-hidden="true"/></button></div></template></AppField>
          <div class="auth-account-consent"><label class="auth-consent"><input v-model="registration.termsAccepted" type="checkbox" :disabled="busy"/><span>我已阅读并同意条款与隐私说明。</span></label><details class="auth-terms__details"><summary>阅读服务条款与隐私说明</summary><p>注册账号默认是普通用户。商品和素材属于共用业务工作区；你的问答历史和个人创作记录按用户ID隔离。账号长期保存于数据库，密码仅保存Argon2哈希，不保存明文。平台管理及权限调整仅管理员可操作。</p></details><p v-if="registrationAttempted && registrationErrors.termsAccepted" class="auth-field-error" role="alert">{{ registrationErrors.termsAccepted }}</p></div>
          <AppButton variant="primary" type="submit" class="auth-submit" block :busy="busy" :disabled="!registrationReady || !registrationAvailable || !statusLoaded">创建账号并登录<PhArrowRight :size="18" aria-hidden="true"/></AppButton>
        </form>
      </section>
      <footer class="auth-card__footer"><span class="auth-status-dot" aria-hidden="true"></span>你的工作，从这里继续</footer>
    </div>
  </section>
</template>
