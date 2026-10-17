/** Explicit demonstration service. State is scoped to one mounted, authenticated overview. */
import {DEMO_PRODUCTS} from '../creative/data.js';
import { OVERVIEW_FIXTURE, ORDER_FIXTURES, NOTIFICATION_FIXTURES } from './data.js';
import { validateOrder,validateBudget,editableOrderFields } from './contract.js';
const copy=value=>structuredClone(value);
export function createMockOverviewService({latency=100,showcase=false}={}) {
  let orders=copy(ORDER_FIXTURES), budget=copy(OVERVIEW_FIXTURE.budget), sequence=0;
  if(showcase)orders=orders.map((order,index)=>({...order,product:DEMO_PRODUCTS[index%3].name,customer:'演示访客'+(index+1)}));
  let notifications=copy(NOTIFICATION_FIXTURES);
  const notificationRows=()=>notifications.map(row=>row.id==='n2'?{...row,title:`有 ${orders.filter(order=>order.status==='unpaid').length} 笔演示订单等待付款`}:row.id==='n3'?{...row,title:`月度预算使用率达到 ${Math.round(budget.spent/budget.planned*100)}%`}:row);
  const wait=async value=>{if(latency)await new Promise(resolve=>setTimeout(resolve,latency));return copy(value);};
  const matching=({query='',status='',from='',to=''}={})=>orders.filter(order=>{
    const needle=query.trim().toLocaleLowerCase();
    return (!needle||[order.id,order.product,order.customer,order.channel].some(v=>v.toLocaleLowerCase().includes(needle)))
      &&(!status||order.status===status)&&(!from||order.createdAt.slice(0,10)>=from)&&(!to||order.createdAt.slice(0,10)<=to);
  });
  const getOrderRecord=id=>{const order=orders.find(item=>item.id===id);if(!order)throw new Error('演示订单不存在，请刷新列表。');return order;};
  return {
    source:'mock',
    async getOverview({period='month'}={}) {
      if(!['month','week','year'].includes(period))throw new Error('统计周期无效。');
      const factor={month:1,week:.24,year:8.6}[period];
      const snapshot=copy(OVERVIEW_FIXTURE);
      snapshot.source='mock';snapshot.period=period;snapshot.budget=copy(budget);
      const extraSales=orders.filter(row=>row.status==='paid').reduce((sum,row)=>sum+row.amount,0)-ORDER_FIXTURES.filter(row=>row.status==='paid').reduce((sum,row)=>sum+row.amount,0);
      snapshot.metrics=snapshot.metrics.map(item=>({...item,value:item.format==='percent'?item.value:Math.max(0,Math.round(item.value*factor+(item.id==='sales'?extraSales:item.id==='orders'?orders.length-ORDER_FIXTURES.length:0))),trend:item.trend.map(v=>Math.round(v*factor))}));
      snapshot.welcome.amount=Math.max(0,Math.round(snapshot.welcome.amount*factor+extraSales));
      if(period==='week')snapshot.salesViews={labels:['周一','周二','周三','周四','周五','周六','周日'],sales:[140,500,230,580,410,890,625],views:[370,800,640,910,740,1020,980]};
      if(period==='year')snapshot.salesViews={...snapshot.salesViews,labels:snapshot.salesViews.labels.map(label=>'2026年'+label)};
      snapshot.growth.clicks=Math.round(snapshot.growth.clicks*factor);snapshot.growth.engagement=Math.round(snapshot.growth.engagement*factor);
      snapshot.reach.value=Math.round(snapshot.reach.value*factor);snapshot.profit.amount=Math.round(snapshot.profit.amount*factor);
      return wait(snapshot);
    },
    async listOrders(options={}) {
      const {page=1,pageSize=6,sort='date-desc'}=options;
      if(options.from&&options.to&&options.from>options.to)throw new Error('开始日期不能晚于结束日期。');
      if(!Number.isInteger(page)||page<1||!Number.isInteger(pageSize)||pageSize<1||pageSize>100)throw new Error('分页参数无效。');
      const rows=matching(options).slice().sort((a,b)=>sort==='amount-desc'?b.amount-a.amount:b.createdAt.localeCompare(a.createdAt)||b.id.localeCompare(a.id));
      return wait({source:'mock',items:rows.slice((page-1)*pageSize,page*pageSize),total:rows.length,page,pageSize});
    },
    async getOrder(id){return wait({...getOrderRecord(id),source:'mock'});},
    async createOrder(input) {
      const errors=validateOrder(input);if(Object.keys(errors).length)throw new Error(Object.values(errors)[0]);
      const order={...copy(editableOrderFields(input)),product:input.product.trim(),customer:input.customer.trim(),channel:input.channel.trim(),amount:Number(input.amount),quantity:Number(input.quantity),id:`DEMO-${String(++sequence).padStart(4,'0')}`,icon:'bag',color:'violet',createdAt:'2026-10-11T21:00:00+08:00',note:'通过模拟服务新增的演示订单。'};
      orders.unshift(order);return wait({...order,source:'mock'});
    },
    async updateOrder(id,input) {
      const existing=getOrderRecord(id),patch={...existing,...editableOrderFields(input)};
      const errors=validateOrder(patch);if(Object.keys(errors).length)throw new Error(Object.values(errors)[0]);
      const updated={...patch,id:existing.id,createdAt:existing.createdAt,product:patch.product.trim(),customer:patch.customer.trim(),channel:patch.channel.trim(),amount:Number(patch.amount),quantity:Number(patch.quantity)};
      orders=orders.map(row=>row.id===id?updated:row);return wait({...updated,source:'mock'});
    },
    async updateBudget({planned}) {
      const error=validateBudget(planned,budget.spent);if(error)throw new Error(error);
      budget={...budget,planned:Number(planned)};return wait({...budget,source:'mock'});
    },
    async generateInsight({period='month'}={}) {
      const pending=orders.filter(item=>item.status==='unpaid');
      return wait({source:'mock',title:'经营趋势分析',period,summary:'销售额保持增长，访问量出现小幅回落。建议优先检查高转化渠道的访问质量，并跟进待付款订单。',points:[{title:'销售增长',detail:'总销售额环比增长 14%，订单量增长 24%。销售额增速低于订单增速，建议结合客单价与渠道结构评估增长质量。'},{title:'订单跟进',detail:`当前演示列表中有 ${pending.length} 笔待付款订单，合计 ¥${pending.reduce((sum,item)=>sum+item.amount,0).toLocaleString('zh-CN')}。可筛选待付款订单查看详情。`},{title:'预算控制',detail:`演示预算使用率为 ${(budget.spent/budget.planned*100).toFixed(1)}%。调整预算会同步更新环形图，不会触发实际经营动作。`}]});
    },
    async listNotifications(){return wait({source:'mock',items:notificationRows()});},
    async markNotificationRead(id){notifications=notifications.map(n=>n.id===id?{...n,read:true}:n);return wait({source:'mock',items:notificationRows()});},
  };
}
