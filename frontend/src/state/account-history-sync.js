/** 本人历史的串行同步；密码与用户名不进入存储键或历史请求。 */
let active;
export function createAccountHistorySync({ api, owns, onError }) {
  let revision = 0, ready = false, pending = null, timer, sending = null, stopped = false, lastError;
  const sync = {
    async load() {
      const body = await api.personalHistory();
      if (!owns()) return null;
      revision = body.revision; ready = true; stopped = false;
      return body.workspace;
    },
    save(workspace) {
      if (!ready || stopped || !owns()) return;
      pending = JSON.parse(JSON.stringify(workspace));
      clearTimeout(timer); timer = setTimeout(() => sync.flush().catch(() => {}), 350);
    },
    async flush() {
      clearTimeout(timer);
      if (sending) { await sending; return sync.flush(); }
      if (stopped && owns()) throw lastError;
      if (!pending || !ready || !owns()) return;
      const workspace = pending; pending = null;
      sending = api.savePersonalHistory({ workspace, revision }).then(body => {
        if (owns()) revision = body.revision;
      }).catch(error => {
        stopped = true; lastError = error; pending = workspace;
        if (owns()) onError(error);
        throw error;
      }).finally(() => { sending = null; });
      await sending;
      if (pending) await sync.flush();
    },
    retry() { stopped = false; return sync.flush(); },
    dispose() { clearTimeout(timer); return sync.flush(); },
  };
  active = sync;
  return sync;
}
export async function flushAccountHistory() { await active?.flush(); }
export function discardAccountHistorySync() { active = null; }

/** 服务端问答保持权威；仅恢复当前已认证账号、本机尚未同步的输入草稿与浏览位置。 */
export function restoreLocalDrafts(server,local){
 const sessions=server.sessions.map(row=>{const cached=local.sessions.find(item=>item.id===row.id);return cached&&typeof cached.draft==='string'?{...row,draft:cached.draft}:row;});
 const current=local.sessions.find(row=>row.id===local.currentSessionId);
 // 已从服务器删除的回答不重新带回；新建但未提交的空会话可恢复草稿。
 if(current&&current.draft&&current.turns.length===0&&!sessions.some(row=>row.id===current.id)&&sessions.length<24)sessions.push(current);
 return{sessions,currentSessionId:sessions.some(row=>row.id===local.currentSessionId)?local.currentSessionId:server.currentSessionId};
}
