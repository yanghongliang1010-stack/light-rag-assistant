<script setup>
import {computed,reactive,ref,watch} from 'vue';
import {api} from '../../api/client.js';
import {appState} from '../../state/app.js';
import {productIssues,catalogChanged} from '../../state/catalog-workspace.js';
import AppDialog from '../ui/AppDialog.vue';
import AppField from '../ui/AppField.vue';
import AppButton from '../ui/AppButton.vue';
const props=defineProps({open:Boolean,product:Object,config:Object});
const emit=defineEmits(['close','saved']);
const form=reactive({product_id:'',name:'',price:'',category_name:'居家日用',status:'在售',department_name:'未分配',description:'',source_system:''});
const touched=reactive({}),busy=ref(false),error=ref('');
let submissionKey='',sequence=0;
const issues=computed(()=>productIssues(form));
const canSave=computed(()=>!Object.keys(issues.value).length&&!busy.value);
watch(()=>props.open,open=>{
  if(!open)return;
  Object.assign(form,{product_id:'',name:'',price:'',category_name:'居家日用',status:'在售',department_name:'未分配',description:'',source_system:props.config?.default_source_system||'manual_retail_csv'},props.product||{});
  form.price=props.product?String(props.product.price):'';
  for(const key of Object.keys(touched))delete touched[key];
  error.value='';busy.value=false;submissionKey=crypto.randomUUID();sequence++;
});
watch(()=>appState.authEpoch,()=>{sequence++;busy.value=false;error.value='';emit('close');});
function fieldError(key){return touched[key]?issues.value[key]||'':'';}
async function save(){
  if(!canSave.value)return;
  const epoch=appState.authEpoch,current=++sequence;
  busy.value=true;error.value='';
  const fields=Object.fromEntries(['name','price','category_name','status','department_name','description'].map(key=>[key,form[key]]));
  try{
    const saved=props.product?
      await api.editProduct(props.product.product_key,{...fields,row_version:props.product.row_version},submissionKey):
      await api.createProduct({...fields,product_id:form.product_id.trim(),source_system:form.source_system},submissionKey);
    if(epoch!==appState.authEpoch||current!==sequence)return;
    catalogChanged();emit('saved',saved);emit('close');
  }catch(failure){if(epoch===appState.authEpoch&&current===sequence)error.value=failure.message;}
  finally{if(epoch===appState.authEpoch&&current===sequence)busy.value=false;}
}
</script>
<template>
  <AppDialog :open="open" placement="side" width="560px" :dismissible="!busy" :title="product?'编辑商品':'新增商品'" description="保存后直接出现在商品目录；无需订单或库存文件。" @close="emit('close')">
    <form id="catalog-product-form" class="product-form" @submit.prevent="save">
      <fieldset :disabled="busy" style="display:contents">
      <div class="product-form__grid">
        <AppField label="商品编号" required :error="fieldError('product_id')"><template #default="{id,invalid}"><input :id="id" v-model="form.product_id" :readonly="Boolean(product)" maxlength="128" placeholder="例如 G006" :aria-invalid="invalid" @input="touched.product_id=true" @blur="touched.product_id=true"></template></AppField>
        <AppField label="类别"><template #default="{id}"><input :id="id" v-model="form.category_name" maxlength="128" placeholder="例如 居家日用"></template></AppField>
        <AppField class="product-form__wide" label="商品名称" required :error="fieldError('name')"><template #default="{id,invalid}"><input :id="id" v-model="form.name" maxlength="256" placeholder="填写便于识别的商品名称" :aria-invalid="invalid" @input="touched.name=true" @blur="touched.name=true"></template></AppField>
        <AppField label="售价（元）" required hint="非负价格，最多四位小数。" :error="fieldError('price')"><template #default="{id,invalid}"><input :id="id" v-model="form.price" inputmode="decimal" placeholder="0.00" :aria-invalid="invalid" @input="touched.price=true" @blur="touched.price=true"></template></AppField>
        <AppField label="商品状态"><template #default="{id}"><select :id="id" v-model="form.status"><option v-if="!['在售','草稿','归档'].includes(form.status)" :value="form.status">{{form.status}}</option><option>在售</option><option>草稿</option><option>归档</option></select></template></AppField>
      </div>
      <details class="product-form__extra"><summary>来源与补充资料</summary><div class="product-form__grid">
        <AppField label="商品来源" hint="同一来源按编号关联；来源与编号保存后保持不变。"><template #default="{id}"><select :id="id" v-model="form.source_system" :disabled="Boolean(product)"><option v-for="source in config?.sources||[form.source_system]" :key="source" :value="source">{{source===config?.default_source_system?'当前工作区':source}}</option></select></template></AppField>
        <AppField label="部门"><template #default="{id}"><input :id="id" v-model="form.department_name" maxlength="128"></template></AppField>
        <AppField class="product-form__wide" label="描述"><template #default="{id}"><textarea :id="id" v-model="form.description" maxlength="2000" rows="3" placeholder="可选商品说明"></textarea></template></AppField>
      </div></details>
      <p class="catalog-note">库存与销量独立关联。没有提供快照或明细时显示「暂无数据」，新增商品不会自动产生库存或销量。</p>
      </fieldset>
      <p v-if="error" role="alert" class="form-note form-note--error">{{error}}</p>
    </form>
    <template #footer><span class="helper-text product-form__footnote">必填项全部通过校验后才能保存</span><AppButton variant="outline" :disabled="busy" @click="emit('close')">取消</AppButton><AppButton variant="primary" form="catalog-product-form" type="submit" :disabled="!canSave" :busy="busy">保存商品</AppButton></template>
  </AppDialog>
</template>
<style scoped>
.product-form{display:grid;gap:18px}.product-form__grid{display:grid;grid-template-columns:1fr 1fr;gap:18px 15px}.product-form__wide{grid-column:1/-1}.product-form__extra summary{cursor:pointer;color:var(--ink-muted);font-size:12px;margin-bottom:16px}.product-form__extra .product-form__grid{margin-top:12px}.catalog-note{margin:0;padding:12px;border:1px solid var(--line);border-radius:5px;font-size:12px;line-height:1.7;color:var(--ink-muted)}.product-form__footnote{margin-right:auto;font-size:11px;max-width:200px}@media(max-width:600px){.product-form__grid{grid-template-columns:1fr}.product-form__footnote{display:none}}
</style>
