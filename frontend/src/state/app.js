/**
 * QA Core 模块说明：frontend/src/state/app.js
 * 模块职责：承载运营控制台的应用装配、状态或样式逻辑。
 * 主要流程：由前端或本地运行时装配并完成受控交互。
 * 使用边界：不承载未授权的数据访问或业务决策。
 */
/**
 * 应用级共享状态：当前视图、登录状态、轻提示与登录弹窗。
 *
 * 保持极简：不使用外部状态库，只用响应式对象 + 组合式函数，
 * 与“零依赖运行时”的部署约束一致。
 */

import { computed, reactive, readonly } from "vue";

import { api, onAuthenticationRequired } from "../api/client.js";
import { VIEW_TITLES } from "./labels.js";

const MOCK_EXPERIENCE_USER_ID = "mock-local-experience";

const VALID_VIEWS = Object.keys(VIEW_TITLES);

export const appState = reactive({
  view: "question",
  railCompact: false,
  signedInUserId: null,
  loginOpen: false,
  loginMessage: "",
  paletteOpen: false,
  toasts: [],
});

export const currentView = computed(() => appState.view);
export const pageTitle = computed(() => VIEW_TITLES[appState.view] || VIEW_TITLES.question);
export const isSignedIn = computed(() => Boolean(appState.signedInUserId));
export const isMockExperience = computed(
  () => appState.signedInUserId === MOCK_EXPERIENCE_USER_ID,
);
export const authLabel = computed(() => {
  if (isMockExperience.value) return "Mock 体验中";
  return isSignedIn.value ? "退出登录" : "管理员登录";
});

let toastSeq = 0;

export function notify(message, tone = "info", timeout = 4200) {
  if (!message) return;
  const id = ++toastSeq;
  appState.toasts.push({ id, message: String(message), tone });
  if (timeout > 0) {
    window.setTimeout(() => dismissToast(id), timeout);
  }
}

export function dismissToast(id) {
  const index = appState.toasts.findIndex((toast) => toast.id === id);
  if (index >= 0) appState.toasts.splice(index, 1);
}

export function setView(view) {
  const next = VALID_VIEWS.includes(view) ? view : "question";
  if (appState.view === next) return;
  appState.view = next;
  if (window.location.hash !== `#${next}`) {
    window.location.hash = next;
  }
}

export function syncViewFromHash() {
  const hash = window.location.hash.replace("#", "");
  setView(VALID_VIEWS.includes(hash) ? hash : "question");
}

export function toggleRail() {
  appState.railCompact = !appState.railCompact;
}

export function openLogin(message = "") {
  appState.loginMessage = message;
  appState.loginOpen = true;
}

export function closeLogin() {
  appState.loginOpen = false;
}

export function setSignedIn(userId) {
  appState.signedInUserId = userId;
}

export function setSignedOut() {
  appState.signedInUserId = null;
}

/** 401 统一处理：退出态 + 弹出登录框并说明原因。 */
export function registerAuthHandler() {
  onAuthenticationRequired(() => {
    setSignedOut();
    openLogin("登录状态已失效，请重新登录后继续。");
  });
}

export async function refreshLoginState() {
  try {
    const body = await api.me();
    setSignedIn(body.user_id);
  } catch {
    setSignedOut();
  }
}

export async function performLogin(loginName, password) {
  const body = await api.login(loginName, password);
  setSignedIn(body.user_id);
  return body;
}

export async function performLogout() {
  await api.logout();
  setSignedOut();
}

export { MOCK_EXPERIENCE_USER_ID, readonly };
