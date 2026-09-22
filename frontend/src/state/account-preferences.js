/**
 * QA Core 模块说明：frontend/src/state/account-preferences.js
 * 模块职责：在不记录账号或业务数据的前提下应用个人中心的外观偏好。
 * 主要流程：个人中心读取或保存主题后，由本模块同步到页面根节点。
 * 使用边界：仅处理主题展示；语言、账号资料和安全会话仍以服务端接口为准。
 */

/** 将已验证的主题枚举映射到根节点，不保存在浏览器存储中。 */
export function applyThemePreference(theme = "system") {
  if (typeof document === "undefined") return;
  if (theme === "light" || theme === "dark") {
    document.documentElement.dataset.theme = theme;
    return;
  }
  delete document.documentElement.dataset.theme;
}
