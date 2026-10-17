import test from 'node:test';
import assert from 'node:assert/strict';
import {restoreLocalDrafts} from '../src/state/account-history-sync.js';
const row=(id,draft='',turns=[])=>({id,draft,turns});
test('刷新恢复本机草稿与选中会话，服务端回答不被旧缓存覆盖',()=>{const server={currentSessionId:'a',sessions:[row('a','',[{answer:'新回答'}]),row('b')]};const local={currentSessionId:'b',sessions:[row('a','',[{answer:'旧回答'}]),row('b','未提交草稿')]};const result=restoreLocalDrafts(server,local);assert.equal(result.currentSessionId,'b');assert.equal(result.sessions[1].draft,'未提交草稿');assert.equal(result.sessions[0].turns[0].answer,'新回答');assert.equal(server.sessions[1].draft,'');});
test('不复活服务端已删除的回答或历史会话',()=>{const result=restoreLocalDrafts({currentSessionId:'a',sessions:[row('a')]},{currentSessionId:'deleted',sessions:[row('deleted','缓存草稿',[{answer:'旧回答'}])]});assert.equal(result.sessions.length,1);assert.equal(result.currentSessionId,'a');});
test('新建的空会话草稿可恢复，但不能突破24会话上限',()=>{const server={currentSessionId:'a',sessions:[row('a')]};const local={currentSessionId:'new',sessions:[row('new','新草稿')]};assert.equal(restoreLocalDrafts(server,local).currentSessionId,'new');const full={currentSessionId:'a0',sessions:Array.from({length:24},(_,i)=>row('a'+i))};assert.equal(restoreLocalDrafts(full,local).sessions.length,24);});
