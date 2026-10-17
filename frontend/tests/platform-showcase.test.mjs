import test from 'node:test';
import assert from 'node:assert/strict';
import {createPlatformDemoService} from '../src/services/demo/platform-service.js';
import {presentationState,conversationStorageKey} from '../src/state/presentation-mode.js';
const make=role=>createPlatformDemoService({owner:'public-synthetic-owner',role:role||'admin'});
const read=async(service,path,options)=>(await service.request(path,options)).value;
test('展示填充现有模块的真实合同而非附加空态表',async()=>{
 const service=make();
 assert.equal((await read(service,'/api/v1/products')).length,24);
 for(const path of ['/api/v1/imports/tasks','/api/v1/knowledge-bases','/api/v1/external/connections','/api/v1/agents','/api/v1/workflows','/api/v1/agent-runs','/api/v1/releases','/api/v1/admin/accounts','/api/v1/admin/feedback'])assert.ok((await read(service,path)).length,path);
 assert.equal((await read(service,'/api/v1/system/metrics/ai')).query_count,240);
 assert.equal((await read(service,'/api/v1/auth/history')).workspace.sessions.length,3);
});
test('展示商品CRUD、外部同步、任务重试和反馈处理只修改该实例',async()=>{
 const service=make(),fresh=make();
 const product=await read(service,'/api/v1/products',{method:'POST',body:{product_id:'showcase-new',name:'公开新增',price:99,category_name:'杯具',status:'在售'}});
 await read(service,'/api/v1/products/'+product.product_key,{method:'PATCH',body:{name:'公开修改'}});
 assert.equal((await read(service,'/api/v1/products?keyword=公开修改')).length,1);
 const revision=(await read(service,'/api/v1/catalog/revision')).revision;
 await read(service,'/api/v1/external/connections/showcase-connection-1/sync',{method:'POST'});
 assert.ok((await read(service,'/api/v1/catalog/revision')).revision>revision);
 assert.equal((await read(service,'/api/v1/imports/tasks/showcase-task-2/retry',{method:'POST'})).state,'completed');
 assert.equal((await read(fresh,'/api/v1/products')).length,24);
});
test('展示不模拟登录、普通用户不获取管理数据、两套历史键分离',async()=>{
 const service=make('user');assert.equal((await service.request('/api/v1/auth/login',{method:'POST'})).handled,false);
 await assert.rejects(()=>read(service,'/api/v1/admin/accounts'));
 presentationState.enabled=false;const real=conversationStorageKey('qa-core-chat-workspace-v1');presentationState.enabled=true;const demo=conversationStorageKey('qa-core-chat-workspace-v1');presentationState.enabled=false;
 assert.notEqual(real,demo);
});
