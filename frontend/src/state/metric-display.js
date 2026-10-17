/** A zero rate with zero observations is an empty sample, not a measured result. */
export function observedRate(value, count) {
  if (!Number.isFinite(count) || count < 0) return "—";
  if (count === 0) return "暂无样本";
  if (!Number.isFinite(value) || value < 0 || value > 1) return "—";
  return `${(value * 100).toFixed(1)}%`;
}
