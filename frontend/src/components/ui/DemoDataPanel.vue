<script setup>
import {computed,ref,watch} from 'vue';
import {appState} from '../../state/app.js';
import {demoSnapshot} from '../../services/demo/data.js';
import AppButton from './AppButton.vue';
import AppDialog from './AppDialog.vue';
const props=defineProps({scope:{type:String,default:''}});
const opened=ref(false),query=ref(''),status=ref(''),page=ref(0),snapshot=ref(null),selected=ref(null),draft=ref(''),message=ref('');
const scope=computed(()=>props.scope||appState.view);
function reset(){snapshot.value=demoSnapshot(scope.value);opened.value=false;query.value='';status.value='';page.value=0;selected.value=null;message.value='';}
watch([scope,()=>appState.authEpoch],reset,{immediate:true});
const statuses=computed(()=>[...new Set(snapshot.value?.rows.map(r=>r.status)||[])]);
const filtered=computed(()=>snapshot.value?.rows.filter(r=>(!status.value||r.status===status.value)&&(!query.value||[r.name,r.detail,r.value].some(v=>v.includes(query.value))))||[]);
const rows=computed(()=>filtered.value.slice(page.value*2,page.value*2+2));
watch([query,status],()=>{page.value=0;});
watch(()=>filtered.value.length,count=>{page.value=Math.min(page.value,Math.max(0,Math.ceil(count/2)-1));});
function detail(row){selected.value=row;draft.value=row.name;}
function save(){const value=draft.value.trim();if(!value)return;selected.value.name=value;selected.value=null;message.value='演示记录已更新。';}
function complete(row){row.status='已完成';if(scope.value==='tasks')row.value='100%';message.value='演示状态已更新。';}
</script>
<template>
 <section v-if="snapshot" class="demo-data-panel" aria-label="演示数据面板">
  <AppButton v-if="!opened" variant="outline" size="sm" @click="opened=true">查看演示数据</AppButton>
  <template v-else>
   <header><div><strong>{{snapshot.title}}</strong><span>演示数据</span></div><AppButton variant="ghost" size="sm" @click="opened=false">收起演示</AppButton></header>
   <div class="demo-data-panel__filters"><input v-model="query" aria-label="搜索演示记录" placeholder="搜索演示记录"><select v-model="status" aria-label="演示状态筛选"><option value="">全部状态</option><option v-for="item in statuses" :key="item">{{item}}</option></select></div>
   <div class="demo-data-panel__table"><table><thead><tr><th>名称</th><th>状态</th><th>{{snapshot.valueLabel}}</th><th>操作</th></tr></thead><tbody><tr v-for="row in rows" :key="row.id"><td>{{row.name}}</td><td>{{row.status}}</td><td>{{row.value}}</td><td><AppButton variant="ghost" size="sm" @click="detail(row)">详情 / 编辑</AppButton><AppButton v-if="['tasks','creative','feedback','studio'].includes(scope)&&row.status!=='已完成'" variant="ghost" size="sm" @click="complete(row)">{{row.status==='失败'?'模拟重试':'模拟完成'}}</AppButton></td></tr></tbody></table></div>
   <p v-if="!filtered.length">没有符合条件的演示记录。</p><footer><span>共 {{filtered.length}} 条 · 第 {{page+1}} 页</span><AppButton size="sm" :disabled="page===0" @click="page--">上一页</AppButton><AppButton size="sm" :disabled="(page+1)*2>=filtered.length" @click="page++">下一页</AppButton></footer>
   <p class="helper-text">本机示例，可操作，不影响真实记录。</p><p v-if="message" role="status">{{message}}</p>
  </template>
  <AppDialog :open="Boolean(selected)" title="演示记录详情" @close="selected=null"><img v-if="selected?.image" :src="selected.image" :alt="selected.name" class="demo-data-panel__preview"><p>{{selected?.detail}}</p><label class="creative-field"><span>演示名称</span><input v-model="draft" aria-label="演示名称" maxlength="80"></label><template #footer><AppButton @click="selected=null">取消</AppButton><AppButton variant="primary" :disabled="!draft.trim()" @click="save">保存演示修改</AppButton></template></AppDialog>
 </section>
</template>
<style scoped>
.demo-data-panel__preview{width:160px;max-width:100%;height:160px;object-fit:contain;border-radius:8px;background:var(--surface-sunk)}
.demo-data-panel{min-width:0;margin-top:12px;text-align:left}.demo-data-panel header,.demo-data-panel footer{display:flex;align-items:center;gap:12px;justify-content:space-between;margin-block:12px}.demo-data-panel header>div{display:flex;gap:12px;align-items:center}.demo-data-panel header span{font-size:12px;color:var(--seal)}.demo-data-panel__filters{display:flex;gap:12px;flex-wrap:wrap}.demo-data-panel__filters :is(input,select){min-height:32px;padding:0 12px;border:1px solid var(--line);border-radius:var(--user-radius,8px);background:var(--surface-sunk);color:var(--ink);font:inherit;font-size:13px}.demo-data-panel__filters input{min-width:0;flex:1}.demo-data-panel__table{overflow:auto}.demo-data-panel table{width:100%;border-collapse:collapse;font-size:12px}.demo-data-panel :is(th,td){text-align:left;padding:12px;border-bottom:1px solid var(--line-soft);white-space:nowrap}.demo-data-panel footer{justify-content:flex-start;flex-wrap:wrap}.demo-data-panel p{font-size:12px;line-height:1.7}
</style>
