<!--
  QA Core 模块说明：frontend/src/views/ProfileView.vue
  模块职责：展示当前账号的安全资料摘要、界面偏好与会话安全操作。
  主要流程：登录后读取本人资料；主题和语言偏好经 CSRF 保护接口保存。
  使用边界：不展示或采集密码、令牌、邮箱、手机号、微信与业务正文。
-->
<script setup>
/** 个人中心：采用“二级导航 + 单一主内容区”，降低账号设置的信息密度。 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { api } from "../api/client.js";
import AppButton from "../components/ui/AppButton.vue";
import AppCard from "../components/ui/AppCard.vue";
import AppEmpty from "../components/ui/AppEmpty.vue";
import AppIcon from "../components/ui/AppIcon.vue";
import AppTag from "../components/ui/AppTag.vue";
import { applyInterfaceLanguage, applyThemePreference, restoreThemePreference } from "../state/account-preferences.js";
import { activeAppearanceMedia, appearanceState, openAppearance } from "../state/appearance.js";
import { appState, isSignedIn, notify, openLogin, performLogout } from "../state/app.js";

const sections = [
  { key: "profile", label: "个人信息", icon: "user", hint: "账号资料" },
  { key: "preferences", label: "界面偏好", icon: "sliders", hint: "语言与色彩主题" },
  { key: "security", label: "账号安全", icon: "shield", hint: "会话与退出操作" },
];
const languageOptions = [
  { value: "system", label: "跟随系统" },
  { value: "zh-CN", label: "简体中文" },
];
const themeOptions = [
  { value: "system", label: "跟随系统" },
  { value: "light", label: "日光 · 暖色" },
  { value: "dark", label: "暮色 · 铜与玉" },
];
const activeSection = ref("profile");
const profile = ref(null);
const loading = ref(false);
const saving = ref(false);
const leaving = ref(false);
const error = ref("");
const draftLanguage = ref("system");
const draftTheme = ref("system");
const preferencesDirty = computed(() => Boolean(profile.value && (
  draftTheme.value !== (profile.value.theme || "system") || draftLanguage.value !== (profile.value.language || "system")
)));
let disposed = false;

function operationOwner() { return { userId: appState.signedInUserId, epoch: appState.authEpoch }; }
function belongsToCurrentOwner(owner) {
  return !disposed && owner.userId === appState.signedInUserId && owner.epoch === appState.authEpoch;
}

const accountState = computed(() => (profile.value?.account_state === "active" ? "正常" : "需处理"));
const accountTone = computed(() => (profile.value?.account_state === "active" ? "olive" : "amber"));
const identityLabel = computed(() => {
  if (profile.value?.identity_state === "mock_local_experience") return "本地体验账号";
  // 原身份标签仅区分注册／负责人。
  return profile.value?.role === "admin" ? "管理员" : "普通用户";
});
const createdAt = computed(() => {
  if (!profile.value?.created_at) return "未记录";
  const date = new Date(profile.value.created_at);
  return Number.isNaN(date.getTime()) ? "未记录" : date.toLocaleDateString("zh-CN");
});
const profileIsPersistent = computed(
  () => profile.value?.preference_persistence === "postgresql_persisted",
);

function syncDrafts(body) {
  draftLanguage.value = body.language || "system";
  draftTheme.value = restoreThemePreference(body.theme || "system");
  applyThemePreference(draftTheme.value);
  applyInterfaceLanguage(draftLanguage.value);
}

async function load({ restore = true } = {}) {
  if (disposed || loading.value || saving.value || leaving.value) return;
  error.value = "";
  if (!isSignedIn.value) {
    profile.value = null;
    return;
  }
  loading.value = true;
  const owner = operationOwner();
  try {
    const body = await api.accountProfile();
    if (!belongsToCurrentOwner(owner)) return;
    const preserveDraft = preferencesDirty.value;
    profile.value = body;
    if (restore && !preserveDraft) syncDrafts(body);
  } catch (failure) {
    if (!belongsToCurrentOwner(owner)) return;
    error.value = failure.message;
  } finally {
    loading.value = false;
  }
}

/**
 * 主题与语言都是本机即时生效的界面偏好：无论账号偏好能否写回后端，
 * 选择都应立刻可见；能否长期保存另行提示。
 */
function chooseTheme(theme) {
  if (saving.value || leaving.value || draftTheme.value === theme) return;
  draftTheme.value = theme;
  applyThemePreference(theme, { persist: true });
}

function chooseLanguage(language) {
  if (saving.value || leaving.value || draftLanguage.value === language) return;
  draftLanguage.value = language;
  applyInterfaceLanguage(language);
}

async function savePreferences() {
  if (saving.value || loading.value || leaving.value || !preferencesDirty.value) return;
  if (!profileIsPersistent.value) {
    notify("当前体验模式不会保存个人偏好。", "info");
    return;
  }
  saving.value = true;
  error.value = "";
  const owner = operationOwner();
  try {
    const body = await api.updateAccountPreferences({
      language: draftLanguage.value,
      theme: draftTheme.value,
    });
    if (!belongsToCurrentOwner(owner)) return;
    profile.value = body;
    syncDrafts(body);
    notify("个人偏好已保存。", "success");
  } catch (failure) {
    if (!belongsToCurrentOwner(owner)) return;
    error.value = failure.message;
    // Keep the visible choice and draft available for retry after a failed save.
  } finally {
    saving.value = false;
  }
}

async function logout() {
  if (leaving.value || saving.value) return;
  leaving.value = true;
  try {
    await performLogout();
  } catch (failure) {
    if (!disposed) error.value = failure.message;
  } finally {
    leaving.value = false;
  }
}

watch(isSignedIn, () => load());
onMounted(load);
onBeforeUnmount(() => { disposed = true; });
defineExpose({ refresh: load });
</script>

<template>
  <div class="view-root profile-view">
    <AppCard
      class="profile__surface"
      title="账号资料"
      padding="lg"
    >
      <template #actions><AppButton variant="outline" size="sm" :busy="loading" :disabled="saving || leaving" @click="load({ restore: false })">刷新资料</AppButton></template>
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

      <template v-else>
        <div class="profile__layout">
        <nav class="profile__nav" aria-label="个人中心设置">
          <button
            v-for="section in sections"
            :key="section.key"
            class="profile__nav-item"
            :class="{ 'is-active': activeSection === section.key }"
            type="button"
            :aria-label="section.label"
            :title="`${section.label}：${section.hint}`"
            :aria-current="activeSection === section.key ? 'page' : undefined"
            @click="activeSection = section.key"
          >
            <AppIcon :name="section.icon" :size="17" />
            <span>
              <strong>{{ section.label }}</strong>
            </span>
          </button>
        </nav>

        <div class="profile__content" :aria-busy="loading ? 'true' : 'false'">
          <p v-if="error && profile" class="profile__error" role="alert">{{ error }}</p>
          <AppEmpty
            v-if="loading"
            title="正在读取个人资料"
            icon="clock"
          />
          <AppEmpty v-else-if="error && !profile" title="资料读取失败" :description="error" tone="error" />

          <template v-else-if="profile">
            <section v-if="activeSection === 'profile'" class="profile__panel">
              <div class="profile__panel-heading">
                <h2>个人信息</h2>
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

              <details v-if="profile.email_configured || profile.wechat_bound || profile.phone_configured" class="profile__subsection">
                <summary>联系方式登记状态</summary>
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
              </details>
            </section>

            <section v-else-if="activeSection === 'preferences'" class="profile__panel">
              <div class="profile__panel-heading">
                <h2>界面偏好</h2>
                <p v-if="!profileIsPersistent" class="helper-text">当前体验模式只在本浏览器生效，不保存到账号。</p>
              </div>

              <div class="profile__preferences">
                <label class="profile__control">
                  <span>语言</span>
                  <select aria-label="语言" :value="draftLanguage" :disabled="saving || leaving" @change="chooseLanguage($event.target.value)">
                    <option v-for="option in languageOptions" :key="option.value" :value="option.value">
                      {{ option.label }}
                    </option>
                  </select>
                </label>
                <fieldset class="profile__theme-control">
                  <legend class="sr-only">色彩主题</legend>
                  <p class="profile__control-label" aria-hidden="true">色彩主题</p>
                  <div class="profile__theme-options">
                    <button
                      v-for="option in themeOptions"
                      :key="option.value"
                      type="button"
                      class="profile__theme-option"
                      :class="{ 'is-active': draftTheme === option.value }"
                      :aria-pressed="draftTheme === option.value"
                      :disabled="saving || leaving"
                      @click="chooseTheme(option.value)"
                    >
                      {{ option.label }}
                    </button>
                  </div>
                </fieldset>

                <fieldset class="profile__media-control">
                  <legend class="sr-only">全局外观</legend>
                  <p class="profile__control-label" aria-hidden="true">全局外观</p>
                  <div class="profile__global-appearance">
                    <img v-if="activeAppearanceMedia.type === 'image'" :src="activeAppearanceMedia.src" :alt="activeAppearanceMedia.label" />
                    <video v-else-if="activeAppearanceMedia.type === 'video'" :src="activeAppearanceMedia.src" autoplay muted loop playsinline />
                    <div v-else class="profile__background-swatch" :style="{ background: activeAppearanceMedia.color }"></div>
                    <div>
                      <strong>{{ activeAppearanceMedia.label }}</strong>
                      <span>界面底板 {{ appearanceState.surfaceOpacity }}% · 背景图片 {{ appearanceState.backgroundOpacity }}%</span>
                    </div>
                    <AppButton variant="outline" size="sm" @click="openAppearance">打开全局外观</AppButton>
                  </div>
                </fieldset>
              </div>

              <div class="profile__panel-actions">
                <AppButton variant="primary" :busy="saving" :disabled="!profileIsPersistent || !preferencesDirty || loading || leaving" @click="savePreferences">
                  保存偏好
                </AppButton>
                <span v-if="preferencesDirty && profileIsPersistent" class="helper-text" role="status">有未保存的更改</span>
              </div>
            </section>

            <section v-else class="profile__panel">
              <div class="profile__panel-heading">
                <h2>账号安全</h2>
              </div>

              <dl class="profile__security-list">
                <div>
                  <dt>登录保护</dt>
                  <dd>密码登录</dd>
                </div>
                <div>
                  <dt>会话范围</dt>
                  <dd>本机工作台</dd>
                </div>
                <div>
                  <dt>偏好保存</dt>
                  <dd>{{ profileIsPersistent ? "保存到账号" : "仅当前浏览器" }}</dd>
                </div>
              </dl>

              <div class="profile__panel-actions profile__panel-actions--danger">
                <AppButton variant="danger" :busy="leaving" :disabled="saving" @click="logout">
                  <AppIcon name="lock" :size="15" />
                  退出登录
                </AppButton>
                <span class="helper-text">结束当前登录会话。</span>
              </div>
            </section>
          </template>
        </div>
        </div>
      </template>
    </AppCard>
  </div>
</template>

<style scoped>
.profile__error { color: var(--brick); padding: 12px; border: 1px solid var(--brick-line); background: var(--brick-soft); border-radius: 8px; font-size: 12px; overflow-wrap: anywhere; }
.profile__background-swatch { width: 90px; height: 64px; border-radius: 12px; }
.profile-view {
  position: relative;
  isolation: isolate;
  max-width: 1160px;
  align-content: start;
  overflow: visible;
  background: transparent;
}

.profile__surface {
  position: relative;
  z-index: 1;
}

.profile-view :deep(.profile__surface.card) {
  background: var(--surface);
  box-shadow: var(--shadow-card);
}

.profile__layout {
  display: grid;
  grid-template-columns: 180px minmax(0, 1fr);
  gap: var(--space-6);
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

/* 当前小节：与侧栏、会话列表同一枚朱砂书签。 */
.profile__nav-item.is-active {
  border-color: var(--seal-line);
  background: var(--seal-wash);
  color: var(--seal-deep);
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
  gap: var(--space-5);
}

.profile__panel-heading h2 {
  font-family: var(--font-serif);
  font-size: var(--text-lg);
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
  min-height: 84px;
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
  font-size: var(--text-base);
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
.profile__theme-control,
.profile__media-control {
  display: grid;
  min-inline-size: 0;
  gap: var(--space-2);
  padding: 0;
  border: 0;
}

.profile__control > span,
.profile__control-label {
  margin: 0;
  color: var(--ink-soft);
  font-size: var(--text-base);
  font-weight: 600;
}

.profile__media-control {
  gap: var(--space-3);
}

.profile__global-appearance {
  display: grid;
  grid-template-columns: 92px minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-3);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--surface-warm);
}

.profile__global-appearance img,
.profile__global-appearance video {
  width: 100%;
  height: 64px;
  border-radius: var(--radius);
  object-fit: cover;
}

.profile__global-appearance > div {
  display: grid;
  gap: 4px;
  min-width: 0;
}

.profile__global-appearance strong,
.profile__global-appearance span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.profile__global-appearance strong {
  color: var(--ink);
  font-size: var(--text-sm);
}

.profile__global-appearance span {
  color: var(--ink-muted);
  font-size: var(--text-xs);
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
  border-color: var(--seal-line);
  background: var(--seal-wash);
  color: var(--seal-deep);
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

  .profile__global-appearance {
    grid-template-columns: minmax(0, 1fr);
  }

  .profile__global-appearance img,
  .profile__global-appearance video {
    height: 140px;
  }
}
</style>
