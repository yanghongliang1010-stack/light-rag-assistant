<script setup>
import {computed,ref,reactive,watch,onBeforeUnmount,nextTick} from 'vue';
import {api} from '../../api/client.js';
import {appState,notify,setView} from '../../state/app.js';
import {inspectImportMetadata} from '../../state/import-validation.js';
import {catalogChanged} from '../../state/catalog-workspace.js';
import AppDialog from '../ui/AppDialog.vue';
import AppButton from '../ui/AppButton.vue';
import AppField from '../ui/AppField.vue';
import AppFileDrop from '../ui/AppFileDrop.vue';
import AppTag from '../ui/AppTag.vue';
const props=defineProps({open:Boolean,initialProfile:{type:String,default:'retail_sales_detail'}});
const emit=defineEmits(['close','published']);
const LOCAL_PROFILES = [
  {
    key: "retail_sales_detail",
    display_name: "销量明细",
    description: "商品主表 + 订单明细，按上传批次更新销量和销售额。",
    entity_kinds: ["PRODUCT_MASTER", "ORDER_DETAIL"],
    schema_version: "qa-core-retail-detail-v1",
    default_source_system: "manual_retail_csv",
    recommended_batch_type: "DAILY_PARTITION_SNAPSHOT",
  },
  {
    key: "inventory_snapshot",
    display_name: "库存快照",
    description: "上传某一时点的可用、锁定和在途库存。",
    entity_kinds: ["INVENTORY_SNAPSHOT"],
    schema_version: "qa-core-inventory-snapshot-v1",
    default_source_system: "manual_inventory_csv",
    recommended_batch_type: "DAILY_PARTITION_SNAPSHOT",
  },
];

const FILE_SLOTS = {
  PRODUCT_MASTER: { label: "商品主表", hint: "UTF-8 CSV，单文件不超过 100 MiB" },
  ORDER_DETAIL: { label: "销量明细", hint: "订单明细 CSV；字段名需与当前模板一致" },
  INVENTORY_SNAPSHOT: {
    label: "库存快照",
    hint: "需要 snapshot_at、product_id、available_stock、locked_stock、in_transit_stock",
  },
};


const capabilities={manual_upload_profiles:LOCAL_PROFILES};
const activeProfileKey=ref('retail_sales_detail');
const activeProfile=computed(()=>LOCAL_PROFILES.find(p=>p.key===activeProfileKey.value)||LOCAL_PROFILES[0]);
const form=reactive({batch_type:'DAILY_PARTITION_SNAPSHOT',source_system:'manual_retail_csv',source_export_id:'',schema_version:LOCAL_PROFILES[0].schema_version,authorization_scope_ref:'workspace-manual-files',business_date_start:'',business_date_end:''});
const files=reactive({PRODUCT_MASTER:null,ORDER_DETAIL:null,INVENTORY_SNAPSHOT:null});
const preview=ref(null),previewing=ref(false),submitting=ref(false),error=ref(''),message=ref(''),batchExpanded=ref(false),metadataAttempted=ref(false),manualForm=ref(null),task=ref(null),taskError=ref('');
let sequence=0,timer;
const isDailySnapshot=computed(()=>form.batch_type==='DAILY_PARTITION_SNAPSHOT');
const selectedFileSlots=computed(()=>activeProfile.value.entity_kinds.map(kind=>({kind,...FILE_SLOTS[kind]})));
const hasRequiredFiles=computed(()=>activeProfile.value.entity_kinds.every(kind=>Boolean(files[kind])));
const metadataIssues=computed(()=>inspectImportMetadata(form));
const metadataReady=computed(()=>!metadataIssues.value.length);
const manualStage=computed(()=>!hasRequiredFiles.value?1:!metadataReady.value?2:3);
const canSubmit=computed(()=>preview.value?.valid&&metadataReady.value&&!previewing.value&&!submitting.value);
const submitHint=computed(()=>!hasRequiredFiles.value?'选择所需文件。':!metadataReady.value?'填写业务日期和批次信息。':!preview.value?.valid?'先预检文件，再确认提交。':'预检通过，可以提交。');
function resetPreview(){sequence++;preview.value=null;message.value='';error.value='';}
// 原重复选择会清空文件；打开新上传窗口才强制初始化。
function selectProfile(profile,force=false){if(submitting.value||(!force&&profile.key===activeProfileKey.value))return;activeProfileKey.value=profile.key;Object.assign(form,{schema_version:profile.schema_version,source_system:profile.default_source_system,batch_type:profile.recommended_batch_type,source_export_id:'manual-'+crypto.randomUUID()});for(const key of Object.keys(files))files[key]=null;resetPreview();}
watch(()=>props.open,open=>{clearTimeout(timer);sequence++;if(open){task.value=null;selectProfile(LOCAL_PROFILES.find(p=>p.key===props.initialProfile)||LOCAL_PROFILES[0],true);batchExpanded.value=false;}});
// 原日期变更会清空文件映射预检；业务日期在提交和Worker阶段校验。
// watch(()=>form.business_date_start,value=>{if(isDailySnapshot.value)form.business_date_end=value;resetPreview();});
watch(()=>form.business_date_start,value=>{if(isDailySnapshot.value)form.business_date_end=value;error.value='';});
watch(()=>appState.authEpoch,()=>{sequence++;clearTimeout(timer);emit('close');});
onBeforeUnmount(()=>{sequence++;clearTimeout(timer);});
function onFile(kind,value,fileError){if(submitting.value)return;resetPreview();if(value?.size>100*1024*1024)fileError='文件不能超过100 MiB。';files[kind]=fileError?null:value;error.value=fileError||'';if(hasRequiredFiles.value)batchExpanded.value=true;}
function buildFormData(includeFields){const data=new FormData();for(const kind of activeProfile.value.entity_kinds){data.append('files',files[kind]);data.append('entity_kinds',kind);}data.append('schema_version',form.schema_version);if(includeFields){for(const [key,value] of Object.entries(form))if(key!=='schema_version'&&String(value).trim())data.append(key,value);data.append('complete_snapshot','true');}return data;}
async function runPreview(){if(!hasRequiredFiles.value||previewing.value||submitting.value)return;const current=++sequence,epoch=appState.authEpoch;previewing.value=true;error.value='';try{const result=await api.previewImport(buildFormData(false));if(current===sequence&&epoch===appState.authEpoch)preview.value=result;}catch(failure){if(current===sequence&&epoch===appState.authEpoch)error.value=failure.message;}finally{previewing.value=false;}}
async function submit(){if(!canSubmit.value)return;const current=++sequence,epoch=appState.authEpoch;submitting.value=true;error.value='';try{const admitted=await api.submitImport(buildFormData(true));if(current!==sequence||epoch!==appState.authEpoch)return;task.value=admitted;await poll(current,epoch);}catch(failure){if(current===sequence&&epoch===appState.authEpoch)error.value=failure.message;}finally{submitting.value=false;}}
async function poll(current=sequence,epoch=appState.authEpoch){if(current!==sequence||epoch!==appState.authEpoch||!props.open)return;try{const tasks=await api.importTasks(50);if(current!==sequence||epoch!==appState.authEpoch)return;const found=tasks.find(t=>t.task_id===task.value.task_id);if(!found)throw new Error('暂未找到任务，请到任务中心查看。');task.value=found;taskError.value='';if(found.state==='completed'){catalogChanged();emit('published',found);return;}if(found.state==='failed'){taskError.value=found.failure_message||'本批次未发布，请检查文件。';return;}timer=setTimeout(()=>poll(current,epoch),1500);}catch(failure){if(current===sequence&&epoch===appState.authEpoch)taskError.value=failure.message;}}
function metadataError(key){return metadataAttempted.value?metadataIssues.value.find(issue=>issue.field===key)?.message||'':'';}
async function focusMetadataIssue(){batchExpanded.value=true;metadataAttempted.value=true;await nextTick();manualForm.value?.querySelector('[data-import-field="'+metadataIssues.value[0]?.field+'"] input')?.focus();}
function viewProducts(){emit('close');catalogChanged();setView('catalog');}
</script>
<template><AppDialog :open="open" title="手动上传销量与库存" description="文件操作集中在商品页；按业务日期发布后关联到商品。" placement="side" width="660px" :dismissible="!submitting" @close="emit('close')"><div class="manual-upload"><template v-if="!task"><ol class="import__steps" aria-label="手动文件流程">
          <li :class="{'is-current':manualStage===1,'is-done':manualStage>1}" :aria-current="manualStage===1 ? 'step' : undefined"><span>1</span><strong>选择文件</strong></li>
          <li :class="{'is-current':manualStage===2,'is-done':manualStage>2}" :aria-current="manualStage===2 ? 'step' : undefined"><span>2</span><strong>填写批次</strong></li>
          <li :class="{'is-current':manualStage===3}" :aria-current="manualStage===3 ? 'step' : undefined"><span>3</span><strong>预检并提交</strong></li>
        </ol>
        <div class="import__work-main">
          <header class="import__section-head"><div><h3 id="manual-title">选择数据类型</h3></div></header>
          <div class="import__profile-grid"><button v-for="profile in capabilities.manual_upload_profiles" :key="profile.key" class="import__profile" :class="{ 'is-selected': activeProfile.key === profile.key }" type="button" :disabled="submitting" @click="selectProfile(profile)"><span><strong>{{ profile.display_name }}</strong><small>{{ profile.description }}</small></span><span class="import__profile-check">{{ activeProfile.key === profile.key ? "已选择" : "选择" }}</span></button></div>
          <form ref="manualForm" class="import__form" @submit.prevent="submit">
            <fieldset class="import__edit-fields" :disabled="submitting">
              <div class="import__files"><AppFileDrop v-for="slot in selectedFileSlots" :key="slot.kind" :label="slot.label" accept=".csv,text/csv" required :file="files[slot.kind]" :hint="slot.hint" @select="(file, fileError) => onFile(slot.kind, file, fileError)" /></div>
              <p class="helper-text import__file-note">文件不得包含个人信息或访问凭据。</p>
              <details class="import__batch" :open="batchExpanded" @toggle="batchExpanded = $event.target.open">
                <summary><strong>批次信息</strong><span>{{ metadataReady ? '已填写' : `待补 ${metadataIssues.length} 项` }}</span></summary>
                <div class="import__grid">
                  <AppField data-import-field="batch_type" label="导入方式" required :error="metadataError('batch_type')"><template #default="{ id, invalid, 'described-by': describedBy }"><select :id="id" v-model="form.batch_type" :aria-invalid="invalid || undefined" :aria-describedby="describedBy"><option value="DAILY_PARTITION_SNAPSHOT">每日完整快照</option><option value="HISTORICAL_FULL">历史全量</option></select></template></AppField>
                  <AppField data-import-field="source_system" label="来源系统" required :error="metadataError('source_system')"><template #default="{ id, invalid, 'described-by': describedBy }"><input :id="id" v-model="form.source_system" maxlength="64" autocomplete="off" :aria-invalid="invalid || undefined" :aria-describedby="describedBy" /></template></AppField>
                  <AppField data-import-field="source_export_id" label="来源导出编号" required :error="metadataError('source_export_id')" hint="填写本次报表或导出批次号。"><template #default="{ id, invalid, 'described-by': describedBy }"><input :id="id" v-model="form.source_export_id" maxlength="128" autocomplete="off" :aria-invalid="invalid || undefined" :aria-describedby="describedBy" /></template></AppField>
                  <AppField data-import-field="authorization_scope_ref" label="授权登记编号" required :error="metadataError('authorization_scope_ref')"><template #default="{ id, invalid, 'described-by': describedBy }"><input :id="id" v-model="form.authorization_scope_ref" maxlength="128" autocomplete="off" :aria-invalid="invalid || undefined" :aria-describedby="describedBy" /></template></AppField>
                  <AppField data-import-field="business_date_start" label="业务日期开始" :required="isDailySnapshot" :error="metadataError('business_date_start')"><template #default="{ id, invalid, 'described-by': describedBy }"><input :id="id" v-model="form.business_date_start" type="date" :aria-invalid="invalid || undefined" :aria-describedby="describedBy" /></template></AppField>
                  <AppField data-import-field="business_date_end" label="业务日期结束" :required="isDailySnapshot" :error="metadataError('business_date_end')" :hint="isDailySnapshot ? '每日完整快照必须与开始日期相同。' : '可选；结束日期不能早于开始日期。'"><template #default="{ id, invalid, 'described-by': describedBy }"><input :id="id" v-model="form.business_date_end" type="date" :aria-invalid="invalid || undefined" :aria-describedby="describedBy" /></template></AppField>
                </div>
              </details>
            </fieldset>
            <div class="import__submit-status" role="status"><p class="helper-text">{{ submitHint }}</p><button v-if="hasRequiredFiles && !metadataReady" type="button" :disabled="submitting" @click="focusMetadataIssue">补齐批次信息</button></div>
            <div class="import__actions"><AppButton :variant="preview?.valid ? 'outline' : 'primary'" :disabled="submitting || !hasRequiredFiles" :busy="previewing" @click="runPreview">预检映射与质量</AppButton><AppButton :variant="preview?.valid ? 'primary' : 'outline'" type="submit" :disabled="!canSubmit" :busy="submitting">{{ submitting ? "正在提交" : "提交并开始处理" }}</AppButton><span v-if="error" class="form-note form-note--error" role="alert">{{ error }}</span><span v-else-if="message" class="form-note">{{ message }}</span></div>
          </form>
        </div>
      <p v-if="preview" class="helper-text">{{preview.valid?"文件预检通过，提交后仍需完整 Worker 校验。":"预检未通过，请核对当前模板字段。"}}</p></template><!-- 原失败任务仍显示后台处理中；新标题明确未发布。 --><div v-else class="task-result"><AppTag :tone="task.state==='completed'?'olive':task.state==='failed'?'brick':'amber'">{{task.state_label||"等待处理"}}</AppTag><h3>{{task.state==='completed'?'文件已发布':task.state==='failed'?'本批次未发布':'后台处理中'}}</h3><p>成功发布后会更新关联商品，失败数据不会进入目录。</p><p v-if="taskError" role="alert">{{taskError}}</p><AppButton v-if="task.state==='completed'" variant="primary" @click="viewProducts">查看商品</AppButton><AppButton v-else variant="outline" @click="emit('close');setView('tasks')">查看任务</AppButton></div></div></AppDialog></template>
<style scoped>
.manual-upload{display:grid;gap:18px}.import__steps{display:flex;list-style:none;padding:0;gap:16px;font-size:11px;color:var(--ink-muted)}.import__steps li{display:flex;gap:6px;align-items:center}.import__steps span{width:20px;height:20px;display:grid;place-items:center;border-radius:50%;background:var(--surface-hover)}.import__steps .is-current{color:var(--seal-deep)}.import__profile-grid{display:flex;gap:10px;flex-wrap:wrap}.import__profile{padding:10px;border:1px solid var(--line);border-radius:5px;text-align:left;flex:1}.import__profile strong,.import__profile small{display:block}.import__profile small{color:var(--ink-muted);font-size:11px;margin-top:5px;line-height:1.5}.import__profile.is-selected{border-color:var(--seal-line);background:var(--seal-wash)}.import__profile-check{display:none}.import__work-main,.import__form{display:grid;gap:16px}.import__section-head h3{font-size:14px}.import__edit-fields{margin:0;padding:0;border:0;display:grid;gap:16px}.import__files{display:grid;gap:12px}.import__grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}.import__batch summary{cursor:pointer;font-size:12px;margin-bottom:14px}.import__batch summary span{color:var(--ink-muted);margin-left:10px}.import__actions{display:flex;gap:10px;flex-wrap:wrap}.import__submit-status button{color:var(--seal-deep);font-size:12px;text-decoration:underline}.import__file-note{font-size:11px}.import__section-head{display:none}.form-note{flex-basis:100%}.task-result h3{font-size:18px;margin:12px 0}.task-result p{font-size:12px;line-height:1.7;color:var(--ink-muted)}@media(max-width:600px){.import__grid{grid-template-columns:1fr}}
</style>
