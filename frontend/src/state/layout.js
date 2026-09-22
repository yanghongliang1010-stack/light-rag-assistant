/**
 * QA Core 模块说明：frontend/src/state/layout.js
 * 模块职责：承载运营控制台的应用装配、状态或样式逻辑。
 * 主要流程：由前端或本地运行时装配并完成受控交互。
 * 使用边界：不承载未授权的数据访问或业务决策。
 */
/**
 * 布局偏好持久化：面板折叠状态与分栏尺寸只存在本机浏览器。
 *
 * 只保存界面尺寸与开关，不保存任何业务内容；存储不可用（隐私模式等）
 * 时静默降级为当前会话内生效。
 */

const PREFIX = "qa-core-layout-v1";

function read(key, fallback) {
  try {
    const raw = window.localStorage.getItem(`${PREFIX}:${key}`);
    if (raw === null) return fallback;
    return JSON.parse(raw);
  } catch {
    return fallback;
  }
}

function write(key, value) {
  try {
    window.localStorage.setItem(`${PREFIX}:${key}`, JSON.stringify(value));
  } catch {
    /* 存储不可用时不影响使用。 */
  }
}

export function loadFlag(key, fallback = true) {
  const value = read(key, fallback);
  return typeof value === "boolean" ? value : fallback;
}

export function saveFlag(key, value) {
  write(key, Boolean(value));
}

export function loadSize(key, fallback) {
  const value = read(key, fallback);
  return Number.isFinite(value) ? value : fallback;
}

export function saveSize(key, value) {
  if (Number.isFinite(value)) write(key, Math.round(value));
}

export function clearLayoutPreferences() {
  try {
    const keys = [];
    for (let index = 0; index < window.localStorage.length; index += 1) {
      const key = window.localStorage.key(index);
      if (key && key.startsWith(`${PREFIX}:`)) keys.push(key);
    }
    keys.forEach((key) => window.localStorage.removeItem(key));
  } catch {
    /* 同上。 */
  }
}
