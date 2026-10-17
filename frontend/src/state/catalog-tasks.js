/** Read-only presentation rules for loaded product and import-task records. */
const identifierOrder = new Intl.Collator("zh-CN", { numeric: true, sensitivity: "base" });
const activeTaskStates = new Set(["pending", "validating", "processing", "indexing"]);

export function numericValue(value) {
  if (typeof value !== "number" && typeof value !== "string") return null;
  if (typeof value === "string" && !value.trim()) return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

export function stockGroup(stock) {
  const value = numericValue(stock);
  if (value === null) return "unknown";
  if (value <= 0) return "out";
  return value < 10 ? "low" : "available";
}

export function stockLabel(stock) {
  return { available: "有货", low: "低库存", out: "缺货", unknown: "未提供库存" }[stockGroup(stock)];
}

export function stockTone(stock) {
  return { available: "olive", low: "amber", out: "brick", unknown: "neutral" }[stockGroup(stock)];
}

export function stockCounts(products) {
  const counts = { all: products.length, available: 0, low: 0, out: 0, unknown: 0 };
  for (const product of products) counts[stockGroup(product.stock)] += 1;
  return counts;
}

export function selectProducts(products, filter = "all", order = "source") {
  const group = ["available", "low", "out", "unknown"].includes(filter) ? filter : "all";
  const rows = products.filter(product => group === "all" || stockGroup(product.stock) === group);
  if (!["price-asc", "price-desc", "stock-asc", "stock-desc"].includes(order)) return rows;
  const field = order.startsWith("price-") ? "price" : "stock";
  const direction = order.endsWith("desc") ? -1 : 1;
  return rows.sort((left, right) => {
    const a = numericValue(left[field]);
    const b = numericValue(right[field]);
    if (a === null && b !== null) return 1;
    if (b === null && a !== null) return -1;
    if (a !== null && b !== null && a !== b) return (a - b) * direction;
    return identifierOrder.compare(String(left.product_id ?? ""), String(right.product_id ?? ""));
  });
}

export function priceLabel(price) {
  const value = numericValue(price);
  if (value === null) return '未提供';
  const [whole,fraction] = value.toFixed(4).split('.');
  return whole + '.' + fraction.replace(/0+$/, '').padEnd(2, '0');
}

export function taskGroup(task) {
  if (task.state_label === "已取消") return "cancelled";
  if (activeTaskStates.has(task.state)) return "active";
  if (task.state === "completed") return "completed";
  if (task.state === "failed") return "failed";
  return "unknown";
}

export function taskCounts(tasks) {
  const counts = { all: tasks.length, active: 0, completed: 0, failed: 0, cancelled: 0, unknown: 0 };
  for (const task of tasks) counts[taskGroup(task)] += 1;
  return counts;
}

export function selectTasks(tasks, filter = "all") {
  return tasks.filter(task => filter === "all" || taskGroup(task) === filter);
}

export function taskIdentifier(task, tasks) {
  const id = String(task.task_id ?? "");
  if (!id) return "编号未提供";
  let length = Math.min(8, id.length);
  while (length < id.length && tasks.some(other => {
    const otherId = String(other.task_id ?? "");
    return otherId !== id && otherId.startsWith(id.slice(0, length));
  })) length = Math.min(length + 4, id.length);
  return id.slice(0, length) + (length < id.length ? "…" : "");
}
