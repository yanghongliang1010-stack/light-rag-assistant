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

import { api, onAuthenticationRequired, advanceAuthenticationRevision, ApiError } from "../api/client.js";
import { VIEW_TITLES } from "./labels.js";
import { clearConversationWorkspace, bindConversationOwner } from "./session.js";

import { canAccessView } from "./account-access.js";
import { flushAccountHistory, discardAccountHistorySync } from "./account-history-sync.js";

const MOCK_EXPERIENCE_USER_ID = "mock-local-experience";
const MOCK_DEMO_STORAGE_KEY = "qa-core-mock-demo-entered";
function mockExperienceEntered(){try{return globalThis.sessionStorage?.getItem(MOCK_DEMO_STORAGE_KEY)==='true';}catch{return false;}}

const VALID_VIEWS = Object.keys(VIEW_TITLES);

export const appState = reactive({
  view: "overview",
  studioSection: "agents",
  railCompact: false,
  mobileRailOpen:false,
  signedInUserId: null,
  accountRole: "user",
  loginName: "",
  authEpoch: 0,
  authResolved: false,
  authLoading: false,
  authError: "",
  loginOpen: false,
  loginMessage: "",
  paletteOpen: false,
  toasts: [],
});

export const currentView = computed(() => appState.view);
export const pageTitle = computed(() => appState.view === "studio" ? ({ agents: "智能体", workflows: "工作流", runs: "运行记录", releases: "发布管理", eval: "评测中心" }[appState.studioSection]) : VIEW_TITLES[appState.view] || VIEW_TITLES.question);
export const isAdmin = computed(() => appState.accountRole === "admin");
export const isSignedIn = computed(() => Boolean(appState.signedInUserId));
export const isMockExperience = computed(
  () => appState.signedInUserId === MOCK_EXPERIENCE_USER_ID,
);
export const authLabel = computed(() => {
  if (isMockExperience.value) return "退出体验";
  return isSignedIn.value ? "退出登录" : "管理员登录";
});

let toastSeq = 0;
let authSequence = 0;

export function notify(message, tone = "info", timeout = 4200) {
  if (!message) return;
  const id = ++toastSeq;
  appState.toasts.push({ id, message: String(message), tone });
  if (appState.toasts.length > 3) appState.toasts.splice(0, appState.toasts.length - 3);
  if (timeout > 0) {
    window.setTimeout(() => dismissToast(id), timeout);
  }
}

export function dismissToast(id) {
  const index = appState.toasts.findIndex((toast) => toast.id === id);
  if (index >= 0) appState.toasts.splice(index, 1);
}

export function parseWorkspaceHash(hash) {
  const [view, section] = String(hash).replace(/^#/, "").split("/");
  return {
    view: VALID_VIEWS.includes(view) ? view : "overview",
    section: ["agents", "workflows", "runs", "releases", "eval"].includes(section) ? section : "agents",
  };
}

function navigate(view, section = appState.studioSection, writeHash = true) {
  // 原导航只校验view目录，不区分角色。
  const next = VALID_VIEWS.includes(view) && (!appState.signedInUserId || canAccessView(view, appState.accountRole)) ? view : "overview";
  if (appState.view !== next || (next === "studio" && appState.studioSection !== section)) {
    window.dispatchEvent(new CustomEvent("qa-core:workspace-navigation"));
  }
  appState.studioSection = section;
  appState.view = next;
  appState.mobileRailOpen=false;
  const hash = next === "studio" ? `#studio/${section}` : `#${next}`;
  // 被角色拒绝的地址需要同步改写，避免页面与URL不一致。
  if ((writeHash || (appState.signedInUserId && !canAccessView(view, appState.accountRole))) && window.location.hash !== hash) window.location.hash = hash;
}

export function setView(view) { navigate(view); }
export function openStudioSection(section = "agents") {
  navigate("studio", parseWorkspaceHash(`#studio/${section}`).section);
}
export function syncViewFromHash() {
  const route = parseWorkspaceHash(window.location.hash);
  navigate(route.view, route.section, false);
}

export function toggleRail() {
  if(typeof window.matchMedia==='function'&&window.matchMedia('(max-width: 960px)').matches)appState.mobileRailOpen=!appState.mobileRailOpen;
  else appState.railCompact = !appState.railCompact;
}

export function openLogin(message = "") {
  appState.loginMessage = message;
  appState.loginOpen = true;
}

export function closeLogin() {
  appState.loginOpen = false;
  appState.mobileRailOpen=false;
}

// 原setSignedIn只绑定userId；新版同时绑定服务端验证的角色。
export function setSignedIn(userId, identity = {}) {
  if (typeof userId !== "string" || !userId.trim()) throw new ApiError("登录响应格式异常，请重新连接服务后重试。");
  ++authSequence;
  ++appState.authEpoch;
  if (appState.signedInUserId !== userId) appState.toasts = [];
  bindConversationOwner(userId);
  advanceAuthenticationRevision();
  appState.signedInUserId = userId;
  appState.accountRole = userId === MOCK_EXPERIENCE_USER_ID || identity.role === "admin" ? "admin" : "user";
  appState.loginName = identity.login_name || (userId === MOCK_EXPERIENCE_USER_ID ? "mock.local" : "");
  navigate(appState.view);
  appState.authResolved = true;
  appState.authError = "";
}

export function setSignedOut() {
  ++authSequence;
  ++appState.authEpoch;
  advanceAuthenticationRevision();
  appState.authError = "";
  appState.paletteOpen = false;
  appState.loginOpen = false;
  appState.toasts = [];
  window.dispatchEvent(new CustomEvent("qa-core:workspace-navigation"));
  appState.signedInUserId = null;
  appState.accountRole = "user"; appState.loginName = "";
  discardAccountHistorySync();
  appState.authResolved = true;
  clearConversationWorkspace();
  window.dispatchEvent(new CustomEvent("qa-core:signed-out"));
}

/** 401 统一处理：退出态 + 在登录页说明会话已失效。 */
export function registerAuthHandler() {
  onAuthenticationRequired(() => {
    setSignedOut();
    appState.loginMessage = "登录状态已失效，请重新登录后继续。";
  });
}

let loginRefresh = null;
export function refreshLoginState() {
  if (loginRefresh) return loginRefresh;
  const sequence = authSequence;
  appState.authLoading = true;
  appState.authError = "";
  loginRefresh = (async () => {
    try {
      const body = await api.me();
      if (sequence !== authSequence) return;
      const mockDemoEntered = mockExperienceEntered();
      if (body.status === "mock_login_required" && !mockDemoEntered) {
        setSignedOut();
        return;
      }
      setSignedIn(body.user_id, body);
    } catch (error) {
      if (sequence !== authSequence) return;
      if (error.status === 401) setSignedOut();
      else { appState.authError = error.message; appState.authResolved = true; }
    } finally {
      appState.authLoading = false;
      loginRefresh = null;
    }
  })();
  return loginRefresh;
}

export async function performLogin(loginName, password) {
  const body = await api.login(loginName, password);
  setSignedIn(body.user_id, body);
  return body;
}

export async function performRegistration(payload) {
  const body = await api.registerAccount(payload);
  setSignedIn(body.user_id, body);
  return body;
}

export function enterMockExperience() {
  try{globalThis.sessionStorage?.setItem(MOCK_DEMO_STORAGE_KEY, "true");}catch{/* The explicit experience can still run without persistent storage. */}
  setSignedIn(MOCK_EXPERIENCE_USER_ID);
  window.dispatchEvent(new CustomEvent("qa-core:signed-in"));
}

export async function performLogout() {
  if (isMockExperience.value) {
    try{globalThis.sessionStorage?.removeItem(MOCK_DEMO_STORAGE_KEY);}catch{/* In-memory sign-out still clears the experience identity. */}
    setSignedOut();
    return;
  }
  // 退出前等待本人历史的最后一笔数据库写入，失败时保留会话供备份。
  try { await flushAccountHistory(); } catch (failure) {
    if (!window.confirm?.("部分历史尚未保存到数据库。建议取消退出并先导出会话备份。仍要退出吗？")) throw failure;
  }
  await api.logout();
  setSignedOut();
}

export { MOCK_EXPERIENCE_USER_ID, readonly };
