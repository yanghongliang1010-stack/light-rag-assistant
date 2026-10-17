import assert from 'node:assert/strict';
import {test} from 'node:test';
import {createMockOverviewService} from '../src/services/overview/mock-service.js';
import {createApiOverviewService} from '../src/services/overview/api-service.js';
import {createOverviewService,getSessionOverviewService} from '../src/services/overview/index.js';
import {ordersCsv,validateOrder} from '../src/services/overview/contract.js';
const fixture={product:'公开合成商品',customer:'演示客户',channel:'演示商城',amount:199,quantity:2,status:'paid'};
const mock=()=>createMockOverviewService({latency:0});
test('overview paging, search, status, date and sorting share one order contract',async()=>{
 const service=mock();const first=await service.listOrders();const second=await service.listOrders({page:2,pageSize:6});
 assert.equal(first.total,18);assert.equal(first.items.length,6);assert.equal(new Set([...first.items,...second.items].map(r=>r.id)).size,12);
 const pending=await service.listOrders({status:'unpaid',pageSize:100});assert.ok(pending.items.every(row=>row.status==='unpaid'));
 const search=await service.listOrders({query:'耳机'});assert.equal(search.total,1);
 const dated=await service.listOrders({from:'2026-10-10',to:'2026-10-11',pageSize:100});assert.equal(dated.total,4);
 const sorted=await service.listOrders({sort:'amount-desc'});assert.equal(sorted.items[0].amount,8794);
});
test('mock edits update returned records and invalid writes preserve state',async()=>{
 const service=mock();const before=await service.listOrders();
 await assert.rejects(service.createOrder({...fixture,amount:NaN}),/金额/);assert.equal((await service.listOrders()).total,before.total);
 const created=await service.createOrder(fixture);assert.equal((await service.listOrders({query:created.id})).total,1);
 const changed=await service.updateOrder(created.id,{amount:'388',status:'unpaid',id:'override',createdAt:'invalid'});
 assert.equal(changed.amount,388);assert.equal(changed.id,created.id);assert.equal(changed.createdAt,created.createdAt);assert.equal((await service.getOrder(created.id)).status,'unpaid');
 await assert.rejects(service.updateOrder(created.id,{quantity:1.2}),/整数/);assert.equal((await service.getOrder(created.id)).quantity,2);
});
test('budget and AI results reflect demonstration edits; returned data cannot mutate the store',async()=>{
 const service=mock();await assert.rejects(service.updateBudget({planned:1}),/已使用/);
 await service.updateBudget({planned:120000});assert.equal((await service.getOverview()).budget.planned,120000);
 const insight=await service.generateInsight();assert.match(insight.points[2].detail,/70.2%/);
 const row=(await service.listOrders()).items[0];row.amount=1;assert.notEqual((await service.getOrder(row.id)).amount,1);
});
test('period changes have usable, consistently shaped chart data',async()=>{
 const service=mock();const month=await service.getOverview();const week=await service.getOverview({period:'week'});
 assert.equal(month.metrics.length,4);assert.equal(week.salesViews.labels.length,7);assert.equal(week.salesViews.labels.length,week.salesViews.sales.length);assert.notEqual(week.metrics[1].value,month.metrics[1].value);
 await assert.rejects(service.getOverview({period:'invalid'}),/无效/);
});
test('mock stores are independent and auth epoch resets all demonstration writes',async()=>{
 const one=mock(),two=mock();await one.createOrder(fixture);assert.equal((await two.listOrders()).total,18);
 const session=getSessionOverviewService('account-a',{source:'mock'});await session.createOrder(fixture);assert.equal(getSessionOverviewService('account-a',{source:'mock'}),session);assert.equal((await getSessionOverviewService('account-b',{source:'mock'}).listOrders()).total,18);
});
test('API adapter preserves paths, query filters and write verbs',async()=>{
 const calls=[];const service=createApiOverviewService({transport:async(path,options)=>{calls.push({path,options});return {items:[]};}});
 await service.listOrders({query:'中文',status:'paid',page:2,pageSize:6});await service.updateOrder('ID/1',fixture);await service.updateBudget({planned:100000});
 assert.match(calls[0].path,/status=paid/);assert.match(calls[0].path,/page=2/);assert.equal(calls[1].path,'/api/v1/overview/orders/ID%2F1');assert.equal(calls[1].options.method,'PATCH');assert.equal(calls[2].options.method,'PUT');
});
test('real API errors propagate without silently switching to demonstrations',async()=>{
 const service=createOverviewService({source:'api',transport:async()=>{throw new Error('真实接口 503');}});
 assert.equal(service.source,'api');await assert.rejects(service.getOverview(),/真实接口 503/);await assert.rejects(service.listOrders(),/真实接口 503/);
 assert.throws(()=>createOverviewService({source:'unknown'}),/未知/);
});
test('all form inputs must pass validation and CSV text remains literal',()=>{
 assert.deepEqual(validateOrder(fixture),{});const errors=validateOrder({...fixture,product:'',customer:'',channel:'',quantity:0,amount:0,status:'bad'});assert.equal(Object.keys(errors).length,6);
 const csv=ordersCsv({items:[{...fixture,id:'DEMO-1',product:'=SUM(1,2)'}]});assert.match(csv,/演示数据/);assert.match(csv,/'=SUM/);
});
