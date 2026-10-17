import test from 'node:test';
import assert from 'node:assert/strict';
import {DEMO_SECTIONS,demoSnapshot} from '../src/services/demo/data.js';
test('演示样本覆盖空业务板块，标识与字段完整且不生成账号身份',()=>{
 for(const scope of ['catalog','assets','ads','tasks','creative','knowledge','import','dashboard','feedback','studio']){
  const section=demoSnapshot(scope);assert.ok(section.title);assert.equal(section.rows.length,3);assert.equal(new Set(section.rows.map(r=>r.id)).size,3);
  for(const row of section.rows)for(const field of ['id','name','status','value','detail'])assert.ok(row[field]);
 }
 assert.equal(demoSnapshot('accounts'),null);assert.equal(demoSnapshot('profile'),null);
});
test('修改演示副本不污染初始样本或其他会话',()=>{
 const a=demoSnapshot('tasks');a.rows[0].name='修改';a.rows[0].status='处理中';
 assert.notEqual(a.rows[0].name,DEMO_SECTIONS.tasks.rows[0].name);assert.notEqual(a.rows[0].name,demoSnapshot('tasks').rows[0].name);
});
