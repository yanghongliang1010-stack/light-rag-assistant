/** Future HTTP adapter uses the same method signatures as the explicit mock service. */
import { request } from '../../api/client.js';
import {editableOrderFields} from './contract.js';
export function createApiOverviewService({transport=request}={}) {
  const query=options=>new URLSearchParams(Object.entries(options||{}).filter(([,value])=>value!==''&&value!=null)).toString();
  const base='/api/v1/overview';
  return {
    source:'api',
    getOverview:options=>transport(`${base}?${query(options)}`),
    listOrders:options=>transport(`${base}/orders?${query(options)}`),
    getOrder:id=>transport(`${base}/orders/${encodeURIComponent(id)}`),
    createOrder:input=>transport(`${base}/orders`,{method:'POST',body:editableOrderFields(input)}),
    updateOrder:(id,input)=>transport(`${base}/orders/${encodeURIComponent(id)}`,{method:'PATCH',body:editableOrderFields(input)}),
    updateBudget:input=>transport(`${base}/budget`,{method:'PUT',body:input}),
    generateInsight:input=>transport(`${base}/insights`,{method:'POST',body:input}),
    listNotifications:()=>transport(`${base}/notifications`),
    markNotificationRead:id=>transport(`${base}/notifications/${encodeURIComponent(id)}`,{method:'PATCH',body:{read:true}}),
  };
}
