/** 商品页、统一导入和任务中心共享导航与目录失效状态。 */
import {reactive, watch} from 'vue';
import {appState, setView} from './app.js';
export const catalogWorkspace = reactive({batchId:'', revision:0});
watch(()=>appState.authEpoch,()=>{catalogWorkspace.batchId='';catalogWorkspace.revision++;});
export function catalogChanged(){catalogWorkspace.revision++;}
export function openCatalogBatch(batchId=''){catalogWorkspace.batchId=batchId;catalogChanged();setView('catalog');}
export function productIssues(form){
  const issues={};
  if(!String(form.product_id||'').trim())issues.product_id='请填写商品编号。';
  if(!String(form.name||'').trim())issues.name='请填写商品名称。';
  if(!/^\d+(\.\d{1,4})?$/.test(String(form.price))||Number(form.price)>=100000000000000)issues.price='请填写非负价格，最多四位小数。';
  if(String(form.product_id||'').length>128)issues.product_id='商品编号不能超过 128 个字符。';
  if(String(form.name||'').length>256)issues.name='商品名称不能超过 256 个字符。';
  return issues;
}
export const catalogImportSchema='qa-core-product-catalog-v1';
