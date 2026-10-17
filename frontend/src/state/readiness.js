/** Translate dependency metadata consistently in monitoring and task views. */
const names = { database: "数据库", redis: "导入队列", worker: "导入 Worker", external_ai: "模型", public_demo: "本地演示", environment: "运行配置" };
const states = { READY: "已就绪", UNAVAILABLE: "不可用", NOT_VERIFIED: "待验证", CONFIGURED_NOT_VERIFIED: "待验证", NOT_REQUIRED: "无需启用", DISABLED_BY_POLICY: "未启用" };

export function isReadinessReport(body) {
  return body && ["ready", "not_ready"].includes(body.status)
    && typeof body.environment === "string" && typeof body.profile === "string"
    && Array.isArray(body.components) && body.components.length > 0
    && body.components.every(item => item && typeof item.name === "string" && typeof item.state === "string"
      && typeof item.reason === "string" && typeof item.required === "boolean");
}

export function dependencyRows(report) {
  return (report?.components || []).map(item => ({ ...item, label: names[item.name] || item.name,
    stateLabel: states[item.state] || "未知状态", tone: item.state === "READY" ? "olive" : item.required ? "brick" : "neutral" }));
}

export function readinessSummary(report) {
  const rows = dependencyRows(report);
  const blocker = rows.find(item => item.required && item.state !== "READY");
  return blocker ? `${blocker.label}：${blocker.reason}` : rows.find(item => item.required)?.reason || "未提供原因";
}
