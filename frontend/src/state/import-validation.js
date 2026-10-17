/** Client checks mirror admission metadata; only the server preflight validates file contents. */
export function inspectImportMetadata(form) {
  const issues = [];
  const required = [
    ["source_system", "来源系统", 64],
    ["source_export_id", "来源导出编号", 128],
    ["authorization_scope_ref", "授权登记编号", 128],
  ];
  for (const [field, label, maximum] of required) {
    const value = String(form[field] ?? "").trim();
    if (!value) issues.push({ field, message: `填写${label}。` });
    else if (value.length > maximum) issues.push({ field, message: `${label}最多 ${maximum} 字符。` });
  }
  if (!["DAILY_PARTITION_SNAPSHOT", "HISTORICAL_FULL"].includes(form.batch_type)) {
    issues.push({ field: "batch_type", message: "选择导入方式。" });
  }
  const start = form.business_date_start || "";
  const end = form.business_date_end || "";
  const validDate = value => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith("0000")) return false;
    const parsed = new Date(`${value}T00:00:00Z`);
    return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
  };
  for (const [field, value] of [["business_date_start", start], ["business_date_end", end]]) {
    if (value && !validDate(value)) issues.push({ field, message: "填写有效业务日期。" });
  }
  if (form.batch_type === "DAILY_PARTITION_SNAPSHOT") {
    if (!start) issues.push({ field: "business_date_start", message: "填写快照业务日期。" });
    if (!end) issues.push({ field: "business_date_end", message: "填写快照业务日期。" });
    if (start && end && start !== end) issues.push({ field: "business_date_end", message: "每日完整快照的开始与结束日期必须相同。" });
  } else if (start && end && validDate(start) && validDate(end) && end < start) {
    issues.push({ field: "business_date_end", message: "结束日期不能早于开始日期。" });
  }
  return issues;
}
