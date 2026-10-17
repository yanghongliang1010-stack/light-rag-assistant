<script setup>
import {computed,onBeforeUnmount,ref,watch} from 'vue';
import {api} from '../../api/client.js';
import {appState} from '../../state/app.js';
import {priceLabel} from '../../state/catalog-tasks.js';
import {catalogChanged,openCatalogBatch,catalogImportSchema} from '../../state/catalog-workspace.js';
import AppDialog from '../ui/AppDialog.vue';
import AppButton from '../ui/AppButton.vue';
import AppFileDrop from '../ui/AppFileDrop.vue';
import AppTag from '../ui/AppTag.vue';
const props=defineProps({open:Boolean,source:String,taskId:String});
const emit=defineEmits(['close','published']);
const file=ref(null),config=ref(null),source=ref(''),preview=ref(null),error=ref(''),stage=ref(1),busy=ref(false),task=ref(null),waiting=ref(false),timedOut=ref(false);
const reused=ref(false);
let sequence=0,configurationSequence=0,timer,started=0;
const actions={created:'新增',updated:'更新',unchanged:'不变'};
const states={pending:'等待处理',validating:'校验文件',processing:'暂存商品资料',indexing:'核验发布条件',completed:'已发布',failed:'处理失败'};
const canPreview=computed(()=>Boolean(file.value&&config.value&&!busy.value));
function invalidate(){sequence++;preview.value=null;error.value='';busy.value=false;}
/* 原初始化与文件共用代次；配置未返回前选文件会丢弃配置响应。
async function initialize(){
  clearTimeout(timer);const current=++sequence,epoch=appState.authEpoch;
  file.value=null;preview.value=null;error.value='';stage.value=1;task.value=null;waiting.value=false;timedOut.value=false;reused.value=false;config.value=null;busy.value=true;
  try{const result=await api.catalogConfig();if(current!==sequence||epoch!==appState.authEpoch)return;config.value=result;source.value=props.source||result.default_source_system;
    if(props.taskId){stage.value=3;task.value={task_id:props.taskId,state:'pending'};started=Date.now();await poll(current,epoch);}
  }catch(failure){if(current===sequence&&epoch===appState.authEpoch)error.value=failure.message;}
  finally{if(current===sequence&&epoch===appState.authEpoch)busy.value=false;}
}
*/
async function initialize(){
  clearTimeout(timer);const current=++sequence,configuration=++configurationSequence,epoch=appState.authEpoch;
  file.value=null;preview.value=null;error.value='';stage.value=props.taskId?3:1;task.value=props.taskId?{task_id:props.taskId,state:'pending'}:null;waiting.value=false;timedOut.value=false;reused.value=false;config.value=null;busy.value=true;
  try{const result=await api.catalogConfig();if(configuration!==configurationSequence||epoch!==appState.authEpoch||!props.open)return;config.value=result;source.value=props.source||result.default_source_system;
    if(props.taskId){started=Date.now();await poll(current,epoch);}
  }catch(failure){if(configuration===configurationSequence&&epoch===appState.authEpoch)error.value=failure.message;}
  finally{if(configuration===configurationSequence&&epoch===appState.authEpoch)busy.value=false;}
}

watch(()=>props.open,open=>{if(open)initialize();else{clearTimeout(timer);sequence++;configurationSequence++;}});
watch(()=>appState.authEpoch,()=>{clearTimeout(timer);sequence++;configurationSequence++;emit('close');});
onBeforeUnmount(()=>{clearTimeout(timer);sequence++;configurationSequence++;});
function selectFile(value,fileError){invalidate();file.value=value;error.value=fileError||'';}
function formData(){const body=new FormData();body.append('files',file.value);body.append('entity_kinds','PRODUCT_MASTER');body.append('schema_version',catalogImportSchema);body.append('source_system',source.value);return body;}
async function inspectFile(){
  if(!canPreview.value)return;
  const current=++sequence,epoch=appState.authEpoch;busy.value=true;error.value='';
  try{const result=await api.previewImport(formData());if(current!==sequence||epoch!==appState.authEpoch)return;preview.value=result;stage.value=2;}
  catch(failure){if(current===sequence&&epoch===appState.authEpoch)error.value=failure.message;}
  finally{if(current===sequence&&epoch===appState.authEpoch)busy.value=false;}
}
async function submit(){
  if(!preview.value?.valid||!preview.value.preview_id||busy.value)return;
  const current=++sequence,epoch=appState.authEpoch;busy.value=true;error.value='';
  const body=formData();body.append('catalog_preview_id',preview.value.preview_id);body.append('source_export_id',preview.value.source_export_id);body.append('authorization_scope_ref','workspace-products');body.append('batch_type','HISTORICAL_FULL');
  try{const admitted=await api.submitImport(body);if(current!==sequence||epoch!==appState.authEpoch)return;reused.value=admitted.reused;task.value=admitted;stage.value=3;started=Date.now();await poll(current,epoch);}
  catch(failure){if(current===sequence&&epoch===appState.authEpoch)error.value=failure.message;}
  finally{if(current===sequence&&epoch===appState.authEpoch)busy.value=false;}
}
async function poll(current=sequence,epoch=appState.authEpoch){
  if(current!==sequence||epoch!==appState.authEpoch||!props.open)return;
  waiting.value=true;
  try{const rows=await api.catalogImports(task.value.task_id);if(current!==sequence||epoch!==appState.authEpoch)return;
    if(!Array.isArray(rows)||!rows[0])throw new Error('暂未查到导入任务，请稍后重新查看。');
    task.value=rows[0];error.value='';
    if(task.value.state==='completed'){waiting.value=false;catalogChanged();emit('published',task.value);return;}
    if(task.value.state==='failed'){waiting.value=false;error.value=task.value.failure_code==='CATALOG_CONFLICT_REQUIRES_PREVIEW'?'目录在处理期间已更新。请重新上传、校验并确认；本次未修改目录。':'导入处理失败，商品目录未更新。请到任务中心查看原因。';return;}
    if(Date.now()-started>120000){waiting.value=false;timedOut.value=true;return;}
    timer=setTimeout(()=>poll(current,epoch),document.hidden?5000:1500);
  }catch(failure){if(current===sequence&&epoch===appState.authEpoch){waiting.value=false;error.value=failure.message;}}
}
function resume(){started=Date.now();timedOut.value=false;poll();}
function downloadTemplate(){const body='\uFEFF商品编号,商品名称,类别,售价\r\nG007,便携咖啡杯,居家日用,69.00\r\n';const url=URL.createObjectURL(new Blob([body],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='商品主表模板.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function viewProducts(){const batchId=task.value.batch_id;emit('close');openCatalogBatch(batchId);}
</script>
<template>
 <AppDialog :open="open" placement="side" width="560px" title="批量导入商品" description="上传商品主表，校验并确认后自动更新商品目录。" :dismissible="!busy" @close="emit('close')">
  <div class="catalog-import">
   <div class="catalog-import__steps" aria-label="导入步骤"><span v-for="(label,index) in ['上传文件','校验与预览','导入结果']" :key="label" :class="{'is-current':stage===index+1,'is-done':stage>index+1}"><i>{{index+1}}</i>{{label}}</span></div>
   <AppTag v-if="config?.mode==='demo'" tone="amber" style="justify-self:start">演示数据</AppTag>
   <template v-if="stage===1">
    <div class="catalog-import__label"><strong>商品主表</strong><button type="button" @click="downloadTemplate">下载 CSV 模板</button></div>
    <AppFileDrop label="商品主表 CSV" accept=".csv,text/csv" :file="file" hint="UTF-8 CSV，最多 100 MiB / 100,000 条商品" @select="selectFile"/>
    <p class="catalog-import__note">只上传商品即可录入，无需订单明细。按编号新增或更新，文件中未包含的商品保持原样。</p>
    <details v-if="config?.sources.length>1"><summary>商品来源</summary><select v-model="source" aria-label="导入商品来源" @change="invalidate"><option v-for="s in config.sources" :key="s" :value="s">{{s===config.default_source_system?'当前工作区':s}}</option></select></details>
   </template>
   <template v-else-if="stage===2&&preview">
    <div class="catalog-import__label"><span>{{file?.name}}</span><button type="button" :disabled="busy" @click="stage=1;preview=null">更换文件</button></div>
    <div class="catalog-import__counts"><span v-for="(label,key) in {created:'新增商品',updated:'更新商品',unchanged:'保持不变',errors:'校验错误'}" :key="key"><strong :class="{'has-errors':key==='errors'&&preview.counts.errors}">{{preview.counts[key]}}</strong>{{label}}</span></div>
    <p class="catalog-import__verdict" :class="{'has-errors':!preview.valid}" role="status">{{preview.valid?'校验通过，可以确认导入。原有商品不会被删除。':'暂时不能导入，请先修正文件中的全部错误。'}}</p>
    <div class="catalog-import__table"><table v-if="!preview.valid"><thead><tr><th>行号</th><th>字段</th><th>问题</th></tr></thead><tbody><tr v-for="(issue,i) in preview.errors" :key="i"><td>第 {{issue.row}} 行</td><td>{{issue.field}}</td><td>{{issue.message}}</td></tr></tbody></table><table v-else><thead><tr><th>操作</th><th>商品</th><th>售价</th></tr></thead><tbody><tr v-for="(item,i) in preview.items" :key="i"><td><AppTag :tone="item.action==='created'?'olive':'slate'">{{actions[item.action]}}</AppTag></td><td>{{item.name}}<small>{{item.product_id}}</small></td><td><del v-if="item.action==='updated'&&item.previous_price!==item.price">¥{{priceLabel(item.previous_price)}}</del> ¥{{priceLabel(item.price)}}</td></tr></tbody></table></div>
    <p class="helper-text">{{preview.valid?'预览最多展示 20 条，完整文件已校验。只更新提供的商品字段，库存与销量保持原样。':'最多展示 50 条错误。修正后请重新校验；本次尚未修改商品。'}}</p>
   </template>
   <template v-else-if="stage===3&&task">
    <p v-if="reused" class="catalog-import__note">该文件已处理，目录内容一致；复用原任务，不重复更新。下面显示原任务的处理结果。</p>
    <div class="catalog-import__result"><AppTag :tone="task.state==='completed'?'olive':task.state==='failed'?'brick':'amber'">{{states[task.state]||task.state}}</AppTag><h3>{{task.state==='completed'?'商品导入完成':task.state==='failed'?'本次导入未发布':'正在处理导入任务'}}</h3><p v-if="task.state==='completed'">新增 {{task.counts?.created||0}} 个，更新 {{task.counts?.updated||0}} 个，不变 {{task.counts?.unchanged||0}} 个。商品目录已更新。</p><p v-else>发布成功前，原有商品目录保持可用。可以关闭面板，稍后从商品导入记录或任务中心继续查看。</p><dl><dt>任务编号</dt><dd>{{task.task_id}}</dd><dt>目标区域</dt><dd>商品</dd></dl></div>
    <p v-if="timedOut" class="helper-text">任务仍在处理，请稍后查看。无需重复上传。</p>
   </template>
   <p v-if="error" class="form-note form-note--error" role="alert">{{error}}</p>
  </div>
  <template #footer>
   <span class="catalog-import__footer-note">{{stage===1?'先校验，再确认；上传不会直接修改目录':stage===2?'所有校验通过后才能确认':'任务记录会保留在系统中'}}</span>
   <AppButton v-if="stage===1" variant="primary" :disabled="!canPreview" :busy="busy" @click="inspectFile">校验并预览</AppButton>
   <AppButton v-else-if="stage===2" variant="primary" :disabled="!preview?.valid||busy" :busy="busy" @click="submit">确认导入</AppButton>
   <AppButton v-else-if="task?.state==='completed'" variant="primary" @click="viewProducts">查看商品</AppButton>
   <AppButton v-else-if="!waiting" variant="outline" @click="resume">重新查看进度</AppButton>
   <span v-else class="helper-text">后台处理中…</span>
  </template>
 </AppDialog>
</template>
<style scoped>
.catalog-import{display:grid;gap:18px}.catalog-import__steps{display:flex;justify-content:space-between;gap:8px;font-size:11px;color:var(--ink-muted)}.catalog-import__steps span{display:flex;align-items:center;gap:7px}.catalog-import__steps i{font-style:normal;background:var(--surface-hover);border-radius:50%;height:21px;width:21px;display:grid;place-items:center}.catalog-import__steps .is-current{color:var(--seal-deep)}.catalog-import__steps .is-current i{background:var(--seal-solid);color:white}.catalog-import__steps .is-done{color:var(--olive)}.catalog-import__label{display:flex;justify-content:space-between;align-items:center;gap:12px;font-size:12px}.catalog-import__label button{color:var(--seal-deep);text-decoration:underline;white-space:nowrap;font-size:11px}.catalog-import__note{padding:12px;border:1px solid var(--line);border-radius:5px;font-size:12px;color:var(--ink-muted);line-height:1.7;margin:0}.catalog-import__counts{display:flex;gap:24px;font-size:11px;color:var(--ink-muted)}.catalog-import__counts strong{display:block;font-size:21px;font-weight:500;color:var(--ink);margin-bottom:4px}.catalog-import__counts strong.has-errors{color:var(--brick)}.catalog-import__verdict{padding:12px;border:1px solid var(--olive-line);background:var(--olive-soft);color:var(--olive);border-radius:5px;font-size:12px;line-height:1.6;margin:0}.catalog-import__verdict.has-errors{border-color:var(--brick-line);background:var(--brick-soft);color:var(--brick)}.catalog-import__table{overflow:auto}.catalog-import table{width:100%;border-collapse:collapse;font-size:12px}.catalog-import th,.catalog-import td{padding:10px 8px;border-bottom:1px solid var(--line-soft);text-align:left;font-weight:400}.catalog-import th{font-size:11px;background:var(--surface-hover)}.catalog-import td small{display:block;color:var(--ink-muted);font-size:10px;margin-top:4px}.catalog-import td del{color:var(--ink-muted);font-size:10px}.catalog-import__result h3{font-size:21px;font-weight:500;margin:20px 0 10px}.catalog-import__result p{font-size:12px;color:var(--ink-muted);line-height:1.8}.catalog-import__result dl{display:grid;grid-template-columns:auto 1fr;gap:15px 16px;font-size:11px;margin-top:25px}.catalog-import__result dt{color:var(--ink-muted)}.catalog-import__result dd{margin:0;overflow-wrap:anywhere;text-align:right}.catalog-import__footer-note{margin-right:auto;font-size:11px;color:var(--ink-muted);max-width:290px}.catalog-import summary{font-size:12px;cursor:pointer}.catalog-import select{margin-top:12px;width:100%;padding:8px;background:var(--paper);color:var(--ink);border:1px solid var(--line);border-radius:5px}@media(max-width:600px){.catalog-import__counts{gap:17px}.catalog-import__footer-note{max-width:160px;font-size:10px}.catalog-import table{font-size:11px}}
</style>
