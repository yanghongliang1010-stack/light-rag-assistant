/** Input rules shared by overview forms and the simulated service. */
export const ORDER_STATUSES = [
  { value: "paid", label: "已付款" },
  { value: "unpaid", label: "待付款" },
  { value: "cancelled", label: "已取消" },
];
export const PERIODS = [
  { value: "month", label: "本月" },
  { value: "week", label: "本周" },
  { value: "year", label: "本年" },
];
export function validateOrder(input) {
  const errors = {};
  if (
    typeof input.product !== "string" ||
    input.product.trim().length < 2 ||
    input.product.trim().length > 80
  )
    errors.product = "商品名称需要 2–80 个字符。";
  if (
    typeof input.customer !== "string" ||
    !input.customer.trim() ||
    input.customer.trim().length > 40
  )
    errors.customer = "请填写 1–40 个字符的演示客户名称。";
  if (
    !Number.isFinite(Number(input.amount)) ||
    Number(input.amount) <= 0 ||
    Number(input.amount) > 10000000
  )
    errors.amount = "金额需要大于 0，且不超过 10,000,000。";
  if (
    !Number.isInteger(Number(input.quantity)) ||
    Number(input.quantity) < 1 ||
    Number(input.quantity) > 10000
  )
    errors.quantity = "数量需要是 1–10,000 的整数。";
  if (!ORDER_STATUSES.some((item) => item.value === input.status))
    errors.status = "请选择有效的付款状态。";
  if (
    typeof input.channel !== "string" ||
    !input.channel.trim() ||
    input.channel.trim().length > 40
  )
    errors.channel = "请填写有效的渠道名称。";
  return errors;
}
export function validateBudget(amount, spent) {
  return !Number.isFinite(Number(amount)) ||
    Number(amount) < spent ||
    Number(amount) > 100000000
    ? `预算需要不低于已使用金额 ¥${spent.toLocaleString("zh-CN")}，且不超过 100,000,000。`
    : "";
}
export function formatMetric(metric) {
  if (metric.value == null) return "—";
  if (metric.format === "percent") return `${metric.value.toFixed(1)}%`;
  const prefix = metric.format === "currencyCompact" ? "¥" : "";
  return `${prefix}${metric.value >= 1000 ? Number((metric.value / 1000).toFixed(1)) + "k" : metric.value}`;
}
export function editableOrderFields(input) {
  return Object.fromEntries(
    ["product", "customer", "channel", "amount", "quantity", "status"]
      .filter((key) => Object.hasOwn(input, key))
      .map((key) => [key, input[key]]),
  );
}
export function formatMoney(value) {
  if (value == null) return "—";
  return new Intl.NumberFormat("zh-CN", {
    style: "currency",
    currency: "CNY",
    minimumFractionDigits: Number.isInteger(value) ? 0 : 2,
    maximumFractionDigits: 2,
  }).format(value);
}
export function ordersCsv(result, sourceLabel = "演示数据") {
  const cell = (value) => {
    let text = String(value);
    if (typeof value === "string" && /^[=+@-]/.test(text)) text = "'" + text;
    return '"' + text.replaceAll('"', '""') + '"';
  };
  const rows = [
    ["数据来源", "订单号", "商品", "演示客户", "渠道", "金额", "数量", "状态"],
    ...result.items.map((row) => [
      sourceLabel,
      row.id,
      row.product,
      row.customer,
      row.channel,
      row.amount,
      row.quantity,
      row.status,
    ]),
  ];
  return "\ufeff" + rows.map((row) => row.map(cell).join(",")).join("\n");
}
