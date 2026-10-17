/** Keep contextual actions inside the viewport, outside the history scroller. */
export function conversationMenuPosition(anchor, viewport, size = { width: 128, height: 88 }) {
  const edge = 8;
  const left = Math.max(edge, Math.min(anchor.right - size.width, viewport.width - size.width - edge));
  const below = anchor.bottom + 4;
  const top = below + size.height <= viewport.height - edge ? below : Math.max(edge, anchor.top - size.height - 4);
  return { left, top };
}

/** Examples use the published coverage date and only supported question scopes. */
export function questionSuggestions(status = {}) {
  const candidates = String(status.data_date || "").match(/\d{4}-\d{2}-\d{2}/g) || [];
  const date = candidates.reverse().find(value => {
    const parsed = new Date(`${value}T00:00:00Z`);
    return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value;
  }) || "2026-01-15";
  return [
    { label: "经营指标", question: `查询 ${date} 的销售额` },
    { label: "商品资料", question: "查询商品 P1001 的价格和在售状态" },
    { label: "知识问答", question: "按已发布的发货规则，标准配送时限是多少？" },
  ];
}
