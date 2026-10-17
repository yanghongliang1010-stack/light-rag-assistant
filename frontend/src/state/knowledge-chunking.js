/** Keep the draft within the knowledge publisher's parent/child chunk contract. */
export function normalizeKnowledgeChunking(config) {
  const clamp = (value, fallback, min, max) => {
    const number = Number(value);
    return Math.min(max, Math.max(min, Math.round(Number.isFinite(number) ? number : fallback)));
  };
  const parent = clamp(config.parent_chunk_size, 800, 200, 4000);
  const child = clamp(config.child_chunk_size, 160, 80, Math.min(1000, parent));
  return {
    parent_chunk_size: parent,
    child_chunk_size: child,
    child_chunk_overlap: clamp(config.child_chunk_overlap, 24, 0, child - 1),
  };
}

export function knowledgeOverlapPercent(config) {
  const normalized = normalizeKnowledgeChunking(config);
  return Math.round((normalized.child_chunk_overlap / normalized.child_chunk_size) * 100);
}
