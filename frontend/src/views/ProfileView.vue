<!--
  QA Core 模块说明：frontend/src/views/ProfileView.vue
  模块职责：展示当前账号的安全资料摘要、界面偏好与会话安全操作。
  主要流程：登录后读取本人资料；主题和语言偏好经 CSRF 保护接口保存。
  使用边界：不展示或采集密码、令牌、邮箱、手机号、微信与业务正文。
-->
<script setup>
/** 个人中心：采用“二级导航 + 单一主内容区”，降低账号设置的信息密度。 */
import { computed, onMounted, ref, watch } from "vue";

import { api } from "../api/client.js";
import AppButton from "../components/ui/AppButton.vue";
import AppCard from "../components/ui/AppCard.vue";
import AppEmpty from "../components/ui/AppEmpty.vue";
import AppIcon from "../components/ui/AppIcon.vue";
import AppTag from "../components/ui/AppTag.vue";
import { applyThemePreference } from "../state/account-preferences.js";
import { isSignedIn, notify, openLogin, performLogout, setView } from "../state/app.js";

const sections = [
  { key: "profile", label: "个人信息", icon: "user", hint: "账号与联系状态" },
  { key: "preferences", label: "界面偏好", icon: "sliders", hint: "语言与色彩主题" },
  { key: "security", label: "账号安全", icon: "shield", hint: "会话与退出操作" },
];
const languageOptions = [
  { value: "system", label: "跟随系统" },
  { value: "zh-CN", label: "简体中文" },
];
const themeOptions = [
  { value: "system", label: "跟随系统" },
  { value: "light", label: "浅色" },
  { value: "dark", label: "深色" },
];

const activeSection = ref("profile");
const profile = ref(null);
const loading = ref(false);
const saving = ref(false);
const leaving = ref(false);
const error = ref("");
const draftLanguage = ref("system");
const draftTheme = ref("system");

const accountState = computed(() => (profile.value?.account_state === "active" ? "正常" : "需处理"));
const accountTone = computed(() => (profile.value?.account_state === "active" ? "olive" : "amber"));
const identityLabel = computed(() =>
  profile.value?.identity_state === "mock_local_experience" ? "本地体验账号" : "负责人账号",
);
const createdAt = computed(() => {
  if (!profile.value?.created_at) return "当前资料未提供创建时间";
  const date = new Date(profile.value.created_at);
  return Number.isNaN(date.getTime()) ? "时间不可用" : date.toLocaleDateString("zh-CN");
});
const profileIsPersistent = computed(
  () => profile.value?.preference_persistence === "postgresql_persisted",
);

function syncDrafts(body) {
  draftLanguage.value = body.language || "system";
  draftTheme.value = body.theme || "system";
  applyThemePreference(draftTheme.value);
}

async function load() {
  error.value = "";
  if (!isSignedIn.value) {
    profile.value = null;
    return;
  }
  loading.value = true;
  try {
    const body = await api.accountProfile();
    profile.value = body;
    syncDrafts(body);
  } catch (failure) {
    profile.value = null;
    error.value = failure.message;
  } finally {
    loading.value = false;
  }
}

function chooseTheme(theme) {
  draftTheme.value = theme;
  applyThemePreference(theme);
}

async function savePreferences() {
  if (!profileIsPersistent.value) {
    notify("当前体验模式不会保存个人偏好。", "info");
    return;
  }
  saving.value = true;
  error.value = "";
  try {
    const body = await api.updateAccountPreferences({
      language: draftLanguage.value,
      theme: draftTheme.value,
    });
    profile.value = body;
    syncDrafts(body);
    notify("个人偏好已保存。", "success");
  } catch (failure) {
    error.value = failure.message;
    applyThemePreference(profile.value?.theme || "system");
  } finally {
    saving.value = false;
  }
}

async function logout() {
  leaving.value = true;
  try {
    await performLogout();
    profile.value = null;
    setView("question");
    notify("已退出登录。", "info");
  } catch (failure) {
    error.value = failure.message;
  } finally {
    leaving.value = false;
  }
}

watch(isSignedIn, () => load());
onMounted(load);
defineExpose({ refresh: load });
</script>

<template>
  <div class="view-root profile-view">
    <AppCard
      eyebrow="账号设置"
      title="个人中心"
      description="集中查看当前账号资料、界面偏好与安全会话。联系方式和身份绑定尚未纳入当前账号模型，因此只展示是否已登记的状态。"
      padding="lg"
    >
      <AppEmpty
        v-if="!isSignedIn"
        title="登录后查看个人中心"
        description="个人资料和偏好仅对当前登录账号可见。"
        icon="lock"
      >
        <div class="profile__empty-action">
          <AppButton variant="primary" @click="openLogin()">管理员登录</AppButton>
        </div>
      </AppEmpty>

      <div v-else class="profile__layout">
        <nav class="profile__nav" aria-label="个人中心设置">
          <button
            v-for="section in sections"
            :key="section.key"
            class="profile__nav-item"
            :class="{ 'is-active': activeSection === section.key }"
            type="button"
            :aria-current="activeSection === section.key ? 'page' : undefined"
            @click="activeSection = section.key"
          >
            <AppIcon :name="section.icon" :size="17" />
            <span>
              <strong>{{ section.label }}</strong>
              <small>{{ section.hint }}</small>
            </span>
          </button>
        </nav>

        <div class="profile__content" :aria-busy="loading ? 'true' : 'false'">
          <AppEmpty
            v-if="loading"
            title="正在读取个人资料"
            description="仅获取当前会话的账号摘要与偏好。"
            icon="clock"
          />
          <AppEmpty v-else-if="error && !profile" title="个人中心暂时不可用" :description="error" tone="error" />

          <template v-else-if="profile">
            <section v-if="activeSection === 'profile'" class="profile__panel">
              <div class="profile__panel-heading">
                <p class="eyebrow">账号资料</p>
                <h2>个人信息</h2>
                <p class="helper-text">资料只读取当前会话所属账号，页面不显示密码、会话令牌或联系方式正文。</p>
              </div>

              <dl class="profile__details">
                <div class="profile__detail profile__detail--primary">
                  <dt>登录账号</dt>
                  <dd>{{ profile.login_name }}</dd>
                </div>
                <div class="profile__detail">
                  <dt>账号状态</dt>
                  <dd><AppTag :tone="accountTone">{{ accountState }}</AppTag></dd>
                </div>
                <div class="profile__detail">
                  <dt>账号身份</dt>
                  <dd>{{ identityLabel }}</dd>
                </div>
                <div class="profile__detail">
                  <dt>创建时间</dt>
                  <dd>{{ createdAt }}</dd>
                </div>
              </dl>

              <div class="profile__subsection">
                <div class="profile__subsection-head">
                  <h3>联系与认证</h3>
                  <p>当前版本不采集联系方式，避免把未验证信息写入账号库。</p>
                </div>
                <dl class="profile__contact-list">
                  <div>
                    <dt>邮箱</dt>
                    <dd>{{ profile.email_configured ? "已登记" : "未设置" }}</dd>
                  </div>
                  <div>
                    <dt>微信</dt>
                    <dd>{{ profile.wechat_bound ? "已绑定" : "未绑定" }}</dd>
                  </div>
                  <div>
                    <dt>手机号码</dt>
                    <dd>{{ profile.phone_configured ? "已登记" : "未设置" }}</dd>
                  </div>
                </dl>
              </div>
            </section>

            <section v-else-if="activeSection === 'preferences'" class="profile__panel">
              <div class="profile__panel-heading">
                <p class="eyebrow">本机界面</p>
                <h2>界面偏好</h2>
                <p class="helper-text">语言与主题仅作为账号级界面偏好保存，不包含任何业务内容。</p>
              </div>

              <div class="profile__preferences">
                <label class="profile__control">
                  <span>语言</span>
                  <select v-model="draftLanguage" :disabled="saving || !profileIsPersistent">
                    <option v-for="option in languageOptions" :key="option.value" :value="option.value">
                      {{ option.label }}
                    </option>
                  </select>
                </label>
                <fieldset class="profile__theme-control" :disabled="saving || !profileIsPersistent">
                  <legend>色彩主题</legend>
                  <div class="profile__theme-options">
                    <button
                      v-for="option in themeOptions"
                      :key="option.value"
                      type="button"
                      class="profile__theme-option"
                      :class="{ 'is-active': draftTheme === option.value }"
                      :aria-pressed="draftTheme === option.value"
                      :disabled="saving || !profileIsPersistent"
                      @click="chooseTheme(option.value)"
                    >
                      {{ option.label }}
                    </button>
                  </div>
                </fieldset>
              </div>

              <div class="profile__panel-actions">
                <AppButton variant="primary" :busy="saving" :disabled="!profileIsPersistent" @click="savePreferences">
                  保存偏好
                </AppButton>
                <span v-if="profileIsPersistent" class="helper-text">保存后会在下次登录时自动恢复。</span>
                <span v-else class="helper-text">本地体验模式不保存个人偏好。</span>
              </div>
            </section>

            <section v-else class="profile__panel">
              <div class="profile__panel-heading">
                <p class="eyebrow">安全会话</p>
                <h2>账号安全</h2>
                <p class="helper-text">安全设置只显示当前实现已支持的会话能力，避免提供无法完成的绑定或注销操作。</p>
              </div>

              <dl class="profile__security-list">
                <div>
                  <dt>登录保护</dt>
                  <dd>管理员密码与 HttpOnly 安全会话</dd>
                </div>
                <div>
                  <dt>会话范围</dt>
                  <dd>仅限本机受控工作台</dd>
                </div>
                <div>
                  <dt>偏好保存</dt>
                  <dd>{{ profileIsPersistent ? "已保存到账号偏好表" : "体验模式临时生效" }}</dd>
                </div>
              </dl>

              <div class="profile__panel-actions profile__panel-actions--danger">
                <AppButton variant="danger" :busy="leaving" @click="logout">
                  <AppIcon name="lock" :size="15" />
                  退出登录
                </AppButton>
                <span class="helper-text">退出会撤销当前会话，并返回智能问答页面。</span>
              </div>
            </section>
          </template>
        </div>
      </div>
    </AppCard>
  </div>
</template>

<style scoped>
.profile-view {
  max-width: 1160px;
}

.profile__layout {
  display: grid;
  grid-template-columns: minmax(190px, 0.55fr) minmax(0, 1.45fr);
  gap: var(--space-7);
  min-height: 440px;
}

.profile__nav {
  display: grid;
  align-content: start;
  gap: var(--space-2);
  padding-right: var(--space-5);
  border-right: 1px solid var(--line-soft);
}

.profile__nav-item {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  width: 100%;
  padding: var(--space-3);
  border: 1px solid transparent;
  border-radius: var(--radius);
  color: var(--ink-soft);
  text-align: left;
}

.profile__nav-item:hover {
  background: var(--surface-hover);
  color: var(--ink);
}

.profile__nav-item.is-active {
  border-color: var(--clay-line);
  background: var(--clay-soft);
  color: var(--clay-deep);
}

.profile__nav-item > span {
  display: grid;
  gap: 2px;
}

.profile__nav-item strong {
  font-size: var(--text-base);
  font-weight: 600;
}

.profile__nav-item small {
  color: var(--ink-muted);
  font-size: var(--text-xs);
}

.profile__content {
  min-width: 0;
}

.profile__panel {
  display: grid;
  gap: var(--space-6);
}

.profile__panel-heading h2 {
  font-family: var(--font-serif);
  font-size: var(--text-2xl);
}

.profile__panel-heading .helper-text {
  max-width: 64ch;
  margin: var(--space-2) 0 0;
}

.profile__details {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  border-top: 1px solid var(--line);
  border-left: 1px solid var(--line);
}

.profile__detail {
  min-height: 94px;
  padding: var(--space-4);
  border-right: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
}

.profile__detail--primary {
  background: var(--surface-warm);
}

.profile__detail dt,
.profile__contact-list dt,
.profile__security-list dt {
  color: var(--ink-muted);
  font-size: var(--text-sm);
}

.profile__detail dd {
  margin: var(--space-2) 0 0;
  color: var(--ink);
  font-size: var(--text-lg);
  font-weight: 550;
}

.profile__subsection {
  display: grid;
  gap: var(--space-4);
  padding-top: var(--space-5);
  border-top: 1px solid var(--line-soft);
}

.profile__subsection-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--space-4);
}

.profile__subsection-head h3 {
  font-size: var(--text-md);
}

.profile__subsection-head p {
  max-width: 52ch;
  color: var(--ink-muted);
  font-size: var(--text-sm);
  text-align: right;
}

.profile__contact-list,
.profile__security-list {
  display: grid;
  gap: var(--space-3);
}

.profile__contact-list {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.profile__contact-list > div,
.profile__security-list > div {
  padding: var(--space-3) 0;
  border-bottom: 1px solid var(--line-soft);
}

.profile__contact-list dd,
.profile__security-list dd {
  margin: var(--space-1) 0 0;
  color: var(--ink-soft);
  font-size: var(--text-base);
  font-weight: 550;
}

.profile__preferences {
  display: grid;
  gap: var(--space-5);
  max-width: 560px;
}

.profile__control,
.profile__theme-control {
  display: grid;
  gap: var(--space-2);
  padding: 0;
  border: 0;
}

.profile__control > span,
.profile__theme-control legend {
  color: var(--ink-soft);
  font-size: var(--text-base);
  font-weight: 600;
}

.profile__control select {
  width: min(260px, 100%);
  min-height: 42px;
  padding: 0 var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface);
}

.profile__theme-options {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.profile__theme-option {
  min-height: 38px;
  padding: 0 var(--space-4);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius);
  background: var(--surface);
  color: var(--ink-soft);
  font-size: var(--text-sm);
  font-weight: 550;
}

.profile__theme-option:hover:not(:disabled) {
  background: var(--surface-hover);
  color: var(--ink);
}

.profile__theme-option.is-active {
  border-color: var(--clay-line);
  background: var(--clay-soft);
  color: var(--clay-deep);
}

.profile__panel-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-3);
  padding-top: var(--space-5);
  border-top: 1px solid var(--line-soft);
}

.profile__panel-actions--danger {
  margin-top: var(--space-2);
}

.profile__empty-action {
  margin-top: var(--space-3);
}

@media (max-width: 820px) {
  .profile__layout {
    grid-template-columns: minmax(0, 1fr);
    gap: var(--space-5);
  }

  .profile__nav {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    padding: 0 0 var(--space-4);
    border-right: 0;
    border-bottom: 1px solid var(--line-soft);
  }

  .profile__nav-item {
    justify-content: center;
    padding: var(--space-2);
  }

  .profile__nav-item small {
    display: none;
  }
}

@media (max-width: 580px) {
  .profile__details,
  .profile__contact-list {
    grid-template-columns: minmax(0, 1fr);
  }

  .profile__subsection-head {
    display: grid;
    gap: var(--space-1);
  }

  .profile__subsection-head p {
    text-align: left;
  }

  .profile__nav-item span {
    display: none;
  }
}
</style>
