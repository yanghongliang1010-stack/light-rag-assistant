/** History uses calendar days in the browser's local timezone. */
export function groupConversations(sessions, query = "", now = new Date()) {
  const search = query.trim().toLocaleLowerCase("zh-CN");
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const yesterday = new Date(today); yesterday.setDate(yesterday.getDate() - 1);
  const week = new Date(today); week.setDate(week.getDate() - 7);
  const groups = [
    { id: "today", label: "今天", sessions: [] },
    { id: "yesterday", label: "昨天", sessions: [] },
    { id: "week", label: "近 7 天", sessions: [] },
    { id: "earlier", label: "更早", sessions: [] },
  ];
  const ordered = [...sessions].sort((a, b) => String(b.updatedAt).localeCompare(String(a.updatedAt)));
  for (const session of ordered) {
    const content = [session.title, ...(session.turns || []).flatMap(turn => [turn.question, turn.answer])].join(" ").toLocaleLowerCase("zh-CN");
    if (search && !content.includes(search)) continue;
    const date = new Date(session.updatedAt);
    const index = date >= today ? 0 : date >= yesterday ? 1 : date >= week ? 2 : 3;
    groups[index].sessions.push(session);
  }
  return groups.filter(group => group.sessions.length);
}
