<!-- 商品页统一维护已发布目录；新增、编辑和导入共用后端领域服务。 -->
<script setup>
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue';
import {api} from '../api/client.js';
import {appState,isSignedIn,openLogin,notify} from '../state/app.js';
import {catalogWorkspace,openCatalogBatch} from '../state/catalog-workspace.js';
import * as catalogTasks from '../state/catalog-tasks.js';
import AppButton from '../components/ui/AppButton.vue';
import AppCard from '../components/ui/AppCard.vue';
import AppEmpty from '../components/ui/AppEmpty.vue';
import AppIcon from '../components/ui/DashboardIcon.vue';
import AppTag from '../components/ui/AppTag.vue';
import AppDialog from '../components/ui/AppDialog.vue';
import ProductEditor from '../components/catalog/ProductEditor.vue';
import ProductImportPanel from '../components/catalog/ProductImportPanel.vue';
import ManualBusinessUpload from '../components/catalog/ManualBusinessUpload.vue';
import ProductDossier from '../components/catalog/ProductDossier.vue';
import {getCreativeService} from '../services/creative/index.js';
// 原商品快捷入口只有创作；补充同商品的素材定位。
// import {openCreative} from '../state/creative-workspace.js';
import {openCreative,openProductAssets} from '../state/creative-workspace.js';
const keyword=ref(''),products=ref([]),loading=ref(false),error=ref(''),loaded=ref(false),submittedKeyword=ref(''),searchedKeyword=ref('');
const config=ref(null),configError=ref(''),recentImports=ref([]),importsError=ref('');
const stockFilter=ref('all'),sortOrder=ref('source'),category=ref(''),page=ref(0),pageSize=12;
const editorOpen=ref(false),editorProduct=ref(null),detail=ref(null),detailError=ref(''),importOpen=ref(false),importTaskId=ref('');
const uploadMenuOpen=ref(false),manualOpen=ref(false),manualProfile=ref('retail_sales_detail');
let revisionTimer,knownRevision=null;
let searchSequence=0,detailSequence=0,disposed=false;
// 原顶部详情引用：const dossierRef=ref(null);
const relatedAssets=ref([]),assetsLoading=ref(false),assetsError=ref('');
let assetSequence=0,detailTrigger;
async function loadRelatedAssets(product){
 const sequence=++assetSequence,epoch=appState.authEpoch;
 assetsLoading.value=true;assetsError.value='';relatedAssets.value=[];
 try{
  const service=await getCreativeService(),snapshot=await service.snapshot();
  if(sequence!==assetSequence||epoch!==appState.authEpoch||disposed)return;
  const key=product.product_key||product.product_id;
  const matches=(snapshot.assets||[]).filter(asset=>!asset.archived&&asset.product_id===key);
  const assets=await Promise.all(matches.map(async asset=>({...asset,media_url:await service.mediaURL(asset)})));
  if(sequence===assetSequence&&epoch===appState.authEpoch&&!disposed)relatedAssets.value=assets;
 }catch(failure){if(sequence===assetSequence&&epoch===appState.authEpoch&&!disposed)assetsError.value=failure.message;}
 finally{if(sequence===assetSequence)assetsLoading.value=false;}
}
function closeDetails(){detail.value=null;detailSequence++;assetSequence++;relatedAssets.value=[];assetsLoading.value=false;nextTick(()=>{if(detailTrigger?.isConnected)detailTrigger.focus({preventScroll:true});});}
const counts=computed(()=>catalogTasks.stockCounts(products.value));
const categories=computed(()=>[...new Set(products.value.map(p=>p.category_name).filter(Boolean))].sort());
const visibleProducts=computed(()=>catalogTasks.selectProducts(products.value,stockFilter.value,sortOrder.value).filter(p=>!category.value||p.category_name===category.value));
const pagedProducts=computed(()=>visibleProducts.value.slice(page.value*pageSize,(page.value+1)*pageSize));
watch(pagedProducts,rows=>{if(detail.value&&!rows.some(product=>(product.product_key||product.product_id)===(detail.value.product_key||detail.value.product_id)))closeDetails();});
const summary=computed(()=>!loaded.value?'':`${error.value||loading.value?'上次结果 · ':''}${catalogWorkspace.batchId?'本次导入结果 · ':''}显示 ${visibleProducts.value.length}/${products.value.length} 个商品`);
watch(()=>[stockFilter.value,sortOrder.value,category.value],()=>{page.value=0;});
function search(){return loadProducts(keyword.value.trim());}
function refresh(){return loadProducts(submittedKeyword.value);}
function clearSearch(){keyword.value='';stockFilter.value='all';category.value='';return loadProducts('');}
async function loadProducts(query){
 if(!isSignedIn.value){openLogin('请先登录管理员账号，再查看商品目录。');return;}
 const sequence=++searchSequence,epoch=appState.authEpoch;submittedKeyword.value=query;loading.value=true;error.value='';
 try{
  // 原入口 api.products(query) 保留；关联批次复用相同产品查询接口。
  const result=catalogWorkspace.batchId?await api.catalogProducts(query,{batch_id:catalogWorkspace.batchId}):await api.products(query);
  if(sequence!==searchSequence||epoch!==appState.authEpoch||disposed)return;
  if(!Array.isArray(result)||!result.every(p=>p&&typeof p.product_id==='string'))throw new Error('商品目录返回格式错误，请重新查询。');
  products.value=result;searchedKeyword.value=query;loaded.value=true;page.value=0;
 }catch(failure){if(sequence===searchSequence&&epoch===appState.authEpoch&&!disposed)error.value=failure.message;}
 finally{if(sequence===searchSequence)loading.value=false;}
}
async function loadContext(){
 const epoch=appState.authEpoch;
 const results=await Promise.allSettled([api.catalogConfig(),api.catalogImports()]);
 if(epoch!==appState.authEpoch||disposed)return;
 if(results[0].status==='fulfilled'){config.value=results[0].value;configError.value='';}else configError.value=results[0].reason.message;
 if(results[1].status==='fulfilled'){recentImports.value=results[1].value;importsError.value='';}else importsError.value=results[1].reason.message;
}
/* 原侧边详情读取，保留请求与代次保护：
async function openDetails(product){
 const sequence=++detailSequence,epoch=appState.authEpoch;detail.value=product;detailError.value='';
 try{const result=await api.catalogProduct(product.product_key||product.product_id);if(sequence===detailSequence&&epoch===appState.authEpoch)detail.value=result;}
 catch(failure){if(sequence===detailSequence&&epoch===appState.authEpoch)detailError.value=failure.message;}
}
*/
async function openDetails(product){
 const sequence=++detailSequence,epoch=appState.authEpoch;detailTrigger=document.activeElement;detail.value=product;detailError.value='';
 // 原实现：loadRelatedAssets(product);await nextTick();dossierRef.value?.focus();
 // 在当前商品下方展开，保留点击位置和键盘焦点，不主动滚动。
 loadRelatedAssets(product);
 try{const result=await api.catalogProduct(product.product_key||product.product_id);if(sequence===detailSequence&&epoch===appState.authEpoch)detail.value=result;}
 catch(failure){if(sequence===detailSequence&&epoch===appState.authEpoch)detailError.value=failure.message;}
}
// 原编辑入口：function edit(product=null){editorProduct.value=product;detail.value=null;editorOpen.value=true;}
function edit(product=null){if(product?.source_system?.startsWith('external__'))return;editorProduct.value=product;detail.value=null;editorOpen.value=true;}
function openImport(taskId=''){importTaskId.value=taskId;importOpen.value=true;}
function manualUpload(profile){uploadMenuOpen.value=false;manualProfile.value=profile;manualOpen.value=true;}
async function checkRevision(){clearTimeout(revisionTimer);if(disposed||!isSignedIn.value||document.hidden||appState.view!=='catalog')return;const epoch=appState.authEpoch;try{const row=await api.catalogRevision();if(epoch!==appState.authEpoch||disposed)return;if(knownRevision!==null&&knownRevision!==row.revision){await refresh();await loadContext();}knownRevision=row.revision;}catch{}if(!disposed&&appState.view==='catalog')revisionTimer=setTimeout(checkRevision,3000);}
async function saved(record){notify(record.cache_cleanup_state==='failed'?'商品已保存，问答缓存清理失败；请稍后刷新问答。':'商品已保存。','success');await refresh();await loadContext();}
function published(){refresh();loadContext();}
function allProducts(){catalogWorkspace.batchId='';clearSearch();}
function resumeRevision(){if(!document.hidden)checkRevision();}
// 原轮询只在挂载时启动；切回浏览器窗口后也恢复目录更新。
// onMounted(()=>{if(isSignedIn.value){search();loadContext();checkRevision();}});
onMounted(()=>{document.addEventListener('visibilitychange',resumeRevision);if(isSignedIn.value){search();loadContext();checkRevision();}});
watch(()=>appState.view,view=>{if(view==='catalog'&&isSignedIn.value){refresh();loadContext();checkRevision();}else clearTimeout(revisionTimer);});
watch(()=>catalogWorkspace.revision,()=>{if(isSignedIn.value&&!disposed){refresh();loadContext();}});
// 原身份清理仅关闭商品编辑及预检窗口；同时关闭手工上传窗口和目录轮询。
watch(()=>appState.authEpoch,()=>{searchSequence++;detailSequence++;clearTimeout(revisionTimer);knownRevision=null;assetSequence++;relatedAssets.value=[];assetsError.value='';assetsLoading.value=false;products.value=[];recentImports.value=[];config.value=null;loaded.value=false;detail.value=null;editorOpen.value=false;importOpen.value=false;uploadMenuOpen.value=false;manualOpen.value=false;});
onBeforeUnmount(()=>{disposed=true;assetSequence++;searchSequence++;detailSequence++;clearTimeout(revisionTimer);document.removeEventListener('visibilitychange',resumeRevision);});
defineExpose({search,refresh});
</script>
<!-- C方案之前的商品模板，完整注释保留：
<template>
 <div class="view-root catalogue">
  <div class="catalogue__heading"><p>维护商品资料、批量录入，查看已关联的销量与库存。</p><div><AppTag v-if="config?.mode==='demo'" tone="amber">演示数据</AppTag><AppButton variant="outline" :disabled="!config" @click="uploadMenuOpen=true"><AppIcon name="import" :size="16"/>手动上传</AppButton><AppButton variant="primary" :disabled="!config" @click="edit()"><AppIcon name="plus" :size="16"/>新增商品</AppButton></div></div>
  <p v-if="configError" role="alert" class="form-note form-note--error">{{configError}} <button class="catalogue__link" @click="loadContext">重新读取</button></p>
  <AppCard title="商品目录">
   <form class="catalogue__toolbar" @submit.prevent="search"><label class="catalogue__search"><AppIcon name="search" :size="16"/><input v-model="keyword" aria-label="搜索商品" maxlength="100" placeholder="商品编号或名称"><AppButton v-if="keyword||submittedKeyword" variant="ghost" size="sm" :disabled="loading" @click="clearSearch">清除查询</AppButton><AppButton variant="outline" size="sm" type="submit" :busy="loading">查询</AppButton></label><label class="catalogue__category"><span class="sr-only">商品类别</span><select v-model="category" aria-label="商品类别"><option value="">全部类别</option><option v-for="value in categories" :key="value">{{value}}</option></select></label><select v-model="sortOrder" aria-label="商品排序"><option value="source">目录顺序</option><option value="price-asc">价格从低到高</option><option value="price-desc">价格从高到低</option><option value="stock-asc">库存从少到多</option><option value="stock-desc">库存从多到少</option></select></form>
   <div v-if="loaded" class="catalogue__filters" role="group" aria-label="库存筛选"><button v-for="filter in [{value:'all',label:'全部'},{value:'available',label:'有货 ≥10'},{value:'low',label:'低库存 1–9'},{value:'out',label:'缺货 ≤0'},{value:'unknown',label:'暂无快照'}]" :key="filter.value" :aria-pressed="stockFilter===filter.value" @click="stockFilter=filter.value">{{filter.label}} <span>{{counts[filter.value]}}</span></button></div>
   <p v-if="summary" class="catalogue__summary" role="status">{{summary}} <button v-if="catalogWorkspace.batchId" class="catalogue__link" @click="allProducts">查看全部商品</button></p>
   <p v-if="error" class="form-note form-note--error" role="alert">查询失败：{{error}}</p>
   <p v-if="loading" class="helper-text" role="status">正在读取商品目录…</p>
   <div v-if="pagedProducts.length" class="catalogue__table-wrap"><table class="catalogue__table"><caption class="sr-only">商品查询结果</caption><thead><tr><th scope="col">商品</th><th scope="col">类别</th><th scope="col">售价</th><th scope="col">可用库存</th><th scope="col">销量</th><th scope="col">商品状态</th><th scope="col">录入方式</th><th scope="col">操作</th></tr></thead><tbody><tr v-for="product in pagedProducts" :key="product.product_key||product.product_id"><th scope="row"><div class="catalogue__identity"><span>{{product.category_name?.slice(0,1)||'商'}}</span><div><strong>{{product.name}}</strong><small>{{product.product_id}}</small></div></div></th><td>{{product.category_name||'未分类'}}</td><td class="catalogue__number">¥{{catalogTasks.priceLabel(product.price)}}</td><td><AppTag v-if="product.stock!==null&&product.stock!==undefined" :tone="catalogTasks.stockTone(product.stock)">{{product.stock}} 件</AppTag><span v-else class="helper-text">暂无快照</span></td><td>{{product.sales===null||product.sales===undefined?'暂无数据':product.sales+' 件'}}</td><td>{{product.status}}</td><td>{{{manual:'手工录入',import:'手动上传',external:'外部同步',demo:'演示资料'}[product.origin]||'目录资料'}}</td><td><button class="catalogue__link" :aria-label="'查看 '+product.name" @click="openDetails(product)">查看</button></td></tr></tbody></table></div>
   <AppEmpty v-else-if="loaded&&!loading&&!error" icon="catalog" :title="products.length?'没有符合筛选条件的商品':'商品目录为空'" :description="products.length?'调整搜索或筛选条件。':'直接新增商品，或上传商品主表 CSV。'"><AppButton v-if="!products.length&&config" variant="primary" @click="edit()">新增商品</AppButton><AppButton v-if="!products.length&&config" variant="outline" @click="openImport()">批量导入</AppButton><AppButton v-if="products.length" variant="outline" @click="stockFilter='all';category=''">清除筛选</AppButton></AppEmpty>
   <div v-if="visibleProducts.length" class="catalogue__paging"><span>第 {{page+1}} / {{Math.ceil(visibleProducts.length/pageSize)}} 页 · 每页 {{pageSize}} 条</span><div><AppButton variant="outline" size="sm" :disabled="page===0" @click="page--">上一页</AppButton><AppButton variant="outline" size="sm" :disabled="(page+1)*pageSize>=visibleProducts.length" @click="page++">下一页</AppButton></div></div>
  </AppCard>
  <section class="catalogue__imports" aria-label="商品导入记录"><header><h2>最近导入</h2><button class="catalogue__link" @click="loadContext">刷新记录</button></header><p v-if="importsError" role="alert" class="form-note form-note--error">{{importsError}}</p><p v-else-if="!recentImports.length" class="helper-text">批量导入完成后，这里显示处理结果和任务记录。</p><div v-for="task in recentImports.slice(0,3)" :key="task.task_id" class="catalogue__import-row"><span><strong>{{{completed:'已完成',failed:'未发布',pending:'等待处理',validating:'校验中',processing:'处理中',indexing:'发布核验中'}[task.state]||task.state}}</strong><small>{{task.task_id.slice(0,8)}} · {{task.counts?'新增 '+task.counts.created+' 个，更新 '+task.counts.updated+' 个':'商品资料关联'}}</small></span><button class="catalogue__link" @click="task.state==='completed'?openCatalogBatch(task.batch_id):openImport(task.task_id)">{{task.state==='completed'?'查看商品':'查看进度'}}</button></div></section>
  <AppDialog :open="uploadMenuOpen" title="选择上传资料" description="所有手工文件操作集中在商品页。" width="460px" @close="uploadMenuOpen=false"><div class="catalogue__upload-options"><AppButton variant="outline" @click="uploadMenuOpen=false;openImport()">商品主表 CSV</AppButton><AppButton variant="outline" @click="manualUpload('retail_sales_detail')">销量明细 CSV</AppButton><AppButton variant="outline" @click="manualUpload('inventory_snapshot')">库存快照 CSV</AppButton></div></AppDialog>
  <ManualBusinessUpload :open="manualOpen" :initial-profile="manualProfile" @close="manualOpen=false" @published="published"/>
  <ProductEditor :open="editorOpen" :product="editorProduct" :config="config" @close="editorOpen=false" @saved="saved"/>
  <ProductImportPanel :open="importOpen" :task-id="importTaskId" @close="importOpen=false" @published="published"/>
  〈!-- 原商品详情操作，新增创作快捷入口。
  <AppDialog :open="Boolean(detail)" placement="side" width="560px" title="商品详情" :description="detail?.name||''" @close="detail=null;detailSequence++"><p v-if="detailError" role="alert" class="form-note form-note--error">{{detailError}}</p><dl v-if="detail" class="catalogue__details"><template v-for="[label,value] in [['商品编号',detail.product_id],['类别',detail.category_name||'未分类'],['售价','¥'+catalogTasks.priceLabel(detail.price)],['商品状态',detail.status],['可用库存',detail.stock===null||detail.stock===undefined?'暂无库存快照':detail.stock+' 件'],['库存快照时间',detail.stock_snapshot_at||'暂无快照'],['销量',detail.sales===null||detail.sales===undefined?'暂无销量明细':detail.sales+' 件'],['来源',detail.source_system||'目录资料'],['更新时间',detail.updated_at?new Date(detail.updated_at).toLocaleString('zh-CN'):'未提供'],['描述',detail.description||'未填写']]" :key="label"><dt>{{label}}</dt><dd>{{value}}</dd></template></dl><template #footer><span v-if="detail?.source_system?.startsWith('external__')" class="helper-text">由外部来源维护，在原系统修改后同步。</span><AppButton v-else variant="primary" :disabled="!detail?.product_key||Boolean(detailError)" @click="edit(detail)">编辑商品</AppButton></template></AppDialog>
  --〉
  〈!-- 上一版商品操作：仅提供生成入口。
  <AppDialog :open="Boolean(detail)" placement="side" width="560px" title="商品详情" :description="detail?.name||''" @close="detail=null;detailSequence++"><p v-if="detailError" role="alert" class="form-note form-note--error">{{detailError}}</p><dl v-if="detail" class="catalogue__details"><template v-for="[label,value] in [['商品编号',detail.product_id],['类别',detail.category_name||'未分类'],['售价','¥'+catalogTasks.priceLabel(detail.price)],['商品状态',detail.status],['可用库存',detail.stock===null||detail.stock===undefined?'暂无库存快照':detail.stock+' 件'],['库存快照时间',detail.stock_snapshot_at||'暂无快照'],['销量',detail.sales===null||detail.sales===undefined?'暂无销量明细':detail.sales+' 件'],['来源',detail.source_system||'目录资料'],['更新时间',detail.updated_at?new Date(detail.updated_at).toLocaleString('zh-CN'):'未提供'],['描述',detail.description||'未填写']]" :key="label"><dt>{{label}}</dt><dd>{{value}}</dd></template></dl><template #footer><AppButton variant="outline" :disabled="Boolean(detailError)" @click="openCreative(detail)">生成图片／视频</AppButton><span v-if="detail?.source_system?.startsWith('external__')" class="helper-text">由外部来源维护，在原系统修改后同步。</span><AppButton v-else variant="primary" :disabled="!detail?.product_key||Boolean(detailError)" @click="edit(detail)">编辑商品</AppButton></template></AppDialog>
  --〉
  <AppDialog :open="Boolean(detail)" placement="side" width="560px" title="商品详情" :description="detail?.name||''" @close="detail=null;detailSequence++"><p v-if="detailError" role="alert" class="form-note form-note--error">{{detailError}}</p><dl v-if="detail" class="catalogue__details"><template v-for="[label,value] in [['商品编号',detail.product_id],['类别',detail.category_name||'未分类'],['售价','¥'+catalogTasks.priceLabel(detail.price)],['商品状态',detail.status],['可用库存',detail.stock===null||detail.stock===undefined?'暂无库存快照':detail.stock+' 件'],['库存快照时间',detail.stock_snapshot_at||'暂无快照'],['销量',detail.sales===null||detail.sales===undefined?'暂无销量明细':detail.sales+' 件'],['来源',detail.source_system||'目录资料'],['更新时间',detail.updated_at?new Date(detail.updated_at).toLocaleString('zh-CN'):'未提供'],['描述',detail.description||'未填写']]" :key="label"><dt>{{label}}</dt><dd>{{value}}</dd></template></dl><template #footer><AppButton variant="outline" @click="openProductAssets(detail)">查看关联素材</AppButton><AppButton variant="outline" :disabled="Boolean(detailError)" @click="openCreative(detail)">生成图片／视频</AppButton><span v-if="detail?.source_system?.startsWith('external__')" class="helper-text">由外部来源维护，在原系统修改后同步。</span><AppButton v-else variant="primary" :disabled="!detail?.product_key||Boolean(detailError)" @click="edit(detail)">编辑商品</AppButton></template></AppDialog>
 </div>
</template>
-->
<template>
 <div class="view-root catalogue" :class="{'has-preview':Boolean(detail)}">
  <!-- 原顶部详情已移至所选商品行下方：
  <ProductDossier v-if="detail" ref="dossierRef" :product="detail" :error="detailError" :assets="relatedAssets" :assets-loading="assetsLoading" :assets-error="assetsError" @close="closeDetails" @retry="openDetails(detail)" @edit="edit(detail)" @assets="openProductAssets(detail)" @create="openCreative(detail)" />
  -->
  <div class="catalogue__heading"><p>维护商品资料、批量录入，查看已关联的销量与库存。</p><div><AppTag v-if="config?.mode==='demo'" tone="amber">演示数据</AppTag><AppButton variant="outline" :disabled="!config" @click="uploadMenuOpen=true"><AppIcon name="import" :size="16"/>手动上传</AppButton><AppButton variant="primary" :disabled="!config" @click="edit()"><AppIcon name="plus" :size="16"/>新增商品</AppButton></div></div>
  <p v-if="configError" role="alert" class="form-note form-note--error">{{configError}} <button class="catalogue__link" @click="loadContext">重新读取</button></p>
  <AppCard title="商品目录">
   <form class="catalogue__toolbar" @submit.prevent="search"><label class="catalogue__search"><AppIcon name="search" :size="16"/><input v-model="keyword" aria-label="搜索商品" maxlength="100" placeholder="商品编号或名称"><AppButton v-if="keyword||submittedKeyword" variant="ghost" size="sm" :disabled="loading" @click="clearSearch">清除查询</AppButton><AppButton variant="outline" size="sm" type="submit" :busy="loading">查询</AppButton></label><label class="catalogue__category"><span class="sr-only">商品类别</span><select v-model="category" aria-label="商品类别"><option value="">全部类别</option><option v-for="value in categories" :key="value">{{value}}</option></select></label><select v-model="sortOrder" aria-label="商品排序"><option value="source">目录顺序</option><option value="price-asc">价格从低到高</option><option value="price-desc">价格从高到低</option><option value="stock-asc">库存从少到多</option><option value="stock-desc">库存从多到少</option></select></form>
   <div v-if="loaded" class="catalogue__filters" role="group" aria-label="库存筛选"><button v-for="filter in [{value:'all',label:'全部'},{value:'available',label:'有货 ≥10'},{value:'low',label:'低库存 1–9'},{value:'out',label:'缺货 ≤0'},{value:'unknown',label:'暂无快照'}]" :key="filter.value" :aria-pressed="stockFilter===filter.value" @click="stockFilter=filter.value">{{filter.label}} <span>{{counts[filter.value]}}</span></button></div>
   <p v-if="summary" class="catalogue__summary" role="status">{{summary}} <button v-if="catalogWorkspace.batchId" class="catalogue__link" @click="allProducts">查看全部商品</button></p>
   <p v-if="error" class="form-note form-note--error" role="alert">查询失败：{{error}}</p>
   <p v-if="loading" class="helper-text" role="status">正在读取商品目录…</p>
   <!-- 原商品列表：详情固定放在列表顶部。
   <div v-if="pagedProducts.length" class="catalogue__table-wrap"><table class="catalogue__table"><caption class="sr-only">商品查询结果</caption><thead><tr><th scope="col">商品</th><th scope="col">类别</th><th scope="col">售价</th><th scope="col">可用库存</th><th scope="col">销量</th><th scope="col">商品状态</th><th scope="col">录入方式</th><th scope="col">操作</th></tr></thead><tbody><tr v-for="product in pagedProducts" :key="product.product_key||product.product_id" :data-selected="Boolean(detail&&(detail.product_key||detail.product_id)===(product.product_key||product.product_id))"><th scope="row"><button type="button" class="catalogue__identity-button" :aria-label="'查看 '+product.name" :aria-expanded="Boolean(detail&&(detail.product_key||detail.product_id)===(product.product_key||product.product_id))" aria-controls="product-dossier" @click="openDetails(product)"><div class="catalogue__identity"><span>{{product.category_name?.slice(0,1)||'商'}}</span><div><strong>{{product.name}}</strong><small>{{product.product_id}}</small></div></div></button></th><td>{{product.category_name||'未分类'}}</td><td class="catalogue__number">¥{{catalogTasks.priceLabel(product.price)}}</td><td><AppTag v-if="product.stock!==null&&product.stock!==undefined" :tone="catalogTasks.stockTone(product.stock)">{{product.stock}} 件</AppTag><span v-else class="helper-text">暂无快照</span></td><td>{{product.sales===null||product.sales===undefined?'暂无数据':product.sales+' 件'}}</td><td>{{product.status}}</td><td>{{{manual:'手工录入',import:'手动上传',external:'外部同步',demo:'演示资料'}[product.origin]||'目录资料'}}</td><td><button class="catalogue__link" :aria-label="'查看详情 '+product.name" @click="openDetails(product)">查看</button></td></tr></tbody></table></div>
   -->
   <div v-if="pagedProducts.length" class="catalogue__table-wrap"><table class="catalogue__table"><caption class="sr-only">商品查询结果</caption><thead><tr><th scope="col">商品</th><th scope="col">类别</th><th scope="col">售价</th><th scope="col">可用库存</th><th scope="col">销量</th><th scope="col">商品状态</th><th scope="col">录入方式</th><th scope="col">操作</th></tr></thead><tbody><template v-for="product in pagedProducts" :key="product.product_key||product.product_id"><tr :data-selected="Boolean(detail&&(detail.product_key||detail.product_id)===(product.product_key||product.product_id))"><th scope="row"><button type="button" class="catalogue__identity-button" :aria-label="'查看 '+product.name" :aria-expanded="Boolean(detail&&(detail.product_key||detail.product_id)===(product.product_key||product.product_id))" aria-controls="product-dossier" @click="openDetails(product)"><div class="catalogue__identity"><span>{{product.category_name?.slice(0,1)||'商'}}</span><div><strong>{{product.name}}</strong><small>{{product.product_id}}</small></div></div></button></th><td>{{product.category_name||'未分类'}}</td><td class="catalogue__number">¥{{catalogTasks.priceLabel(product.price)}}</td><td><AppTag v-if="product.stock!==null&&product.stock!==undefined" :tone="catalogTasks.stockTone(product.stock)">{{product.stock}} 件</AppTag><span v-else class="helper-text">暂无快照</span></td><td>{{product.sales===null||product.sales===undefined?'暂无数据':product.sales+' 件'}}</td><td>{{product.status}}</td><td>{{{manual:'手工录入',import:'手动上传',external:'外部同步',demo:'演示资料'}[product.origin]||'目录资料'}}</td><td><button class="catalogue__link" :aria-label="'查看详情 '+product.name" :aria-expanded="Boolean(detail&&(detail.product_key||detail.product_id)===(product.product_key||product.product_id))" aria-controls="product-dossier" @click="openDetails(product)">查看</button></td></tr><tr v-if="Boolean(detail&&(detail.product_key||detail.product_id)===(product.product_key||product.product_id))" class="catalogue__detail-row"><td colspan="8"><ProductDossier :product="detail" :error="detailError" :assets="relatedAssets" :assets-loading="assetsLoading" :assets-error="assetsError" @close="closeDetails" @retry="openDetails(detail)" @edit="edit(detail)" @assets="openProductAssets(detail)" @create="openCreative(detail)" /></td></tr></template></tbody></table></div>
   <AppEmpty v-else-if="loaded&&!loading&&!error" icon="catalog" :title="products.length?'没有符合筛选条件的商品':'商品目录为空'" :description="products.length?'调整搜索或筛选条件。':'直接新增商品，或上传商品主表 CSV。'"><AppButton v-if="!products.length&&config" variant="primary" @click="edit()">新增商品</AppButton><AppButton v-if="!products.length&&config" variant="outline" @click="openImport()">批量导入</AppButton><AppButton v-if="products.length" variant="outline" @click="stockFilter='all';category=''">清除筛选</AppButton></AppEmpty>
   <div v-if="visibleProducts.length" class="catalogue__paging"><span>第 {{page+1}} / {{Math.ceil(visibleProducts.length/pageSize)}} 页 · 每页 {{pageSize}} 条</span><div><AppButton variant="outline" size="sm" :disabled="page===0" @click="page--">上一页</AppButton><AppButton variant="outline" size="sm" :disabled="(page+1)*pageSize>=visibleProducts.length" @click="page++">下一页</AppButton></div></div>
  </AppCard>
  <section class="catalogue__imports" aria-label="商品导入记录"><header><h2>最近导入</h2><button class="catalogue__link" @click="loadContext">刷新记录</button></header><p v-if="importsError" role="alert" class="form-note form-note--error">{{importsError}}</p><p v-else-if="!recentImports.length" class="helper-text">批量导入完成后，这里显示处理结果和任务记录。</p><div v-for="task in recentImports.slice(0,3)" :key="task.task_id" class="catalogue__import-row"><span><strong>{{{completed:'已完成',failed:'未发布',pending:'等待处理',validating:'校验中',processing:'处理中',indexing:'发布核验中'}[task.state]||task.state}}</strong><small>{{task.task_id.slice(0,8)}} · {{task.counts?'新增 '+task.counts.created+' 个，更新 '+task.counts.updated+' 个':'商品资料关联'}}</small></span><button class="catalogue__link" @click="task.state==='completed'?openCatalogBatch(task.batch_id):openImport(task.task_id)">{{task.state==='completed'?'查看商品':'查看进度'}}</button></div></section>
  <AppDialog :open="uploadMenuOpen" title="选择上传资料" description="所有手工文件操作集中在商品页。" width="460px" @close="uploadMenuOpen=false"><div class="catalogue__upload-options"><AppButton variant="outline" @click="uploadMenuOpen=false;openImport()">商品主表 CSV</AppButton><AppButton variant="outline" @click="manualUpload('retail_sales_detail')">销量明细 CSV</AppButton><AppButton variant="outline" @click="manualUpload('inventory_snapshot')">库存快照 CSV</AppButton></div></AppDialog>
  <ManualBusinessUpload :open="manualOpen" :initial-profile="manualProfile" @close="manualOpen=false" @published="published"/>
  <ProductEditor :open="editorOpen" :product="editorProduct" :config="config" @close="editorOpen=false" @saved="saved"/>
  <ProductImportPanel :open="importOpen" :task-id="importTaskId" @close="importOpen=false" @published="published"/>
  <!-- 原商品详情操作，新增创作快捷入口。
  <AppDialog :open="Boolean(detail)" placement="side" width="560px" title="商品详情" :description="detail?.name||''" @close="detail=null;detailSequence++"><p v-if="detailError" role="alert" class="form-note form-note--error">{{detailError}}</p><dl v-if="detail" class="catalogue__details"><template v-for="[label,value] in [['商品编号',detail.product_id],['类别',detail.category_name||'未分类'],['售价','¥'+catalogTasks.priceLabel(detail.price)],['商品状态',detail.status],['可用库存',detail.stock===null||detail.stock===undefined?'暂无库存快照':detail.stock+' 件'],['库存快照时间',detail.stock_snapshot_at||'暂无快照'],['销量',detail.sales===null||detail.sales===undefined?'暂无销量明细':detail.sales+' 件'],['来源',detail.source_system||'目录资料'],['更新时间',detail.updated_at?new Date(detail.updated_at).toLocaleString('zh-CN'):'未提供'],['描述',detail.description||'未填写']]" :key="label"><dt>{{label}}</dt><dd>{{value}}</dd></template></dl><template #footer><span v-if="detail?.source_system?.startsWith('external__')" class="helper-text">由外部来源维护，在原系统修改后同步。</span><AppButton v-else variant="primary" :disabled="!detail?.product_key||Boolean(detailError)" @click="edit(detail)">编辑商品</AppButton></template></AppDialog>
  -->
  <!-- 上一版商品操作：仅提供生成入口。
  <AppDialog :open="Boolean(detail)" placement="side" width="560px" title="商品详情" :description="detail?.name||''" @close="detail=null;detailSequence++"><p v-if="detailError" role="alert" class="form-note form-note--error">{{detailError}}</p><dl v-if="detail" class="catalogue__details"><template v-for="[label,value] in [['商品编号',detail.product_id],['类别',detail.category_name||'未分类'],['售价','¥'+catalogTasks.priceLabel(detail.price)],['商品状态',detail.status],['可用库存',detail.stock===null||detail.stock===undefined?'暂无库存快照':detail.stock+' 件'],['库存快照时间',detail.stock_snapshot_at||'暂无快照'],['销量',detail.sales===null||detail.sales===undefined?'暂无销量明细':detail.sales+' 件'],['来源',detail.source_system||'目录资料'],['更新时间',detail.updated_at?new Date(detail.updated_at).toLocaleString('zh-CN'):'未提供'],['描述',detail.description||'未填写']]" :key="label"><dt>{{label}}</dt><dd>{{value}}</dd></template></dl><template #footer><AppButton variant="outline" :disabled="Boolean(detailError)" @click="openCreative(detail)">生成图片／视频</AppButton><span v-if="detail?.source_system?.startsWith('external__')" class="helper-text">由外部来源维护，在原系统修改后同步。</span><AppButton v-else variant="primary" :disabled="!detail?.product_key||Boolean(detailError)" @click="edit(detail)">编辑商品</AppButton></template></AppDialog>
  -->

 </div>
</template>
<style scoped>
.catalogue__table .catalogue__detail-row>td{padding:12px 0 20px;}
.catalogue__table .catalogue__detail-row:hover{background:transparent;}

.catalogue__upload-options{display:grid;gap:12px}.catalogue{gap:18px}.catalogue__heading{display:flex;align-items:center;justify-content:space-between;gap:15px}.catalogue__heading p{color:var(--ink-muted);font-size:12px;margin:0}.catalogue__heading>div{display:flex;gap:10px;align-items:center}.catalogue__toolbar{display:flex;gap:12px;align-items:center;flex-wrap:wrap}.catalogue__toolbar select{font-size:12px;min-height:34px;padding:5px 28px 5px 10px;background:var(--paper);color:var(--ink);border:1px solid var(--line);border-radius:5px;max-width:200px}.catalogue__search{flex:1;min-width:230px;display:flex;gap:9px;align-items:center;color:var(--ink-muted)}.catalogue__search input{width:100%;min-width:0;border:0;background:transparent;color:var(--ink);padding:8px 4px;font-size:13px}.catalogue__filters{display:flex;gap:6px;flex-wrap:wrap;margin-top:14px;font-size:11px}.catalogue__filters button{padding:6px 9px;border:1px solid transparent;color:var(--ink-muted);border-radius:4px}.catalogue__filters button[aria-pressed=true]{border-color:var(--seal-line);background:var(--seal-wash);color:var(--seal-deep)}.catalogue__filters button span{margin-left:5px}.catalogue__summary{font-size:11px;color:var(--ink-muted);margin:12px 0}.catalogue__table-wrap{overflow:auto}.catalogue__table{border-collapse:collapse;width:100%;min-width:800px;font-size:12px}.catalogue__table th,.catalogue__table td{padding:11px 13px;text-align:left;border-bottom:1px solid var(--line-soft);font-weight:400}.catalogue__table thead th{font-size:11px;background:var(--surface-hover);height:38px}.catalogue__table tbody tr:nth-child(even){background:#ffffff02}.catalogue__table tbody tr:hover{background:var(--surface-hover)}.catalogue__identity{display:flex;gap:10px;align-items:center;min-width:180px}.catalogue__identity>span{display:grid;place-items:center;width:32px;height:32px;flex-shrink:0;border:1px solid #664669;border-radius:6px;background:#472c5422;color:#edb5e3;font-size:14px}.catalogue__identity strong{font-weight:500;display:block}.catalogue__identity small{font-size:10px;color:var(--ink-muted);display:block;margin-top:4px}.catalogue__number{font-variant-numeric:tabular-nums;white-space:nowrap}.catalogue__link{font-size:12px;color:var(--seal-deep);text-decoration:underline;text-underline-offset:3px;white-space:nowrap}.catalogue__paging{display:flex;align-items:center;justify-content:space-between;margin-top:13px;font-size:11px;color:var(--ink-muted);gap:10px}.catalogue__paging>div{display:flex;gap:8px}.catalogue__imports{padding:4px 2px;font-size:12px}.catalogue__imports header{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px}.catalogue__imports h2{font-size:13px;font-weight:500;margin:0}.catalogue__import-row{display:flex;justify-content:space-between;align-items:center;padding:10px 0;border-bottom:1px solid var(--line-soft);gap:16px}.catalogue__import-row strong{font-weight:500}.catalogue__import-row small{display:block;color:var(--ink-muted);font-size:11px;margin-top:5px}.catalogue__details{display:grid;grid-template-columns:120px 1fr;gap:18px 14px;font-size:12px;margin:0;line-height:1.7}.catalogue__details dt{color:var(--ink-muted)}.catalogue__details dd{margin:0;text-align:right;overflow-wrap:anywhere}@media(max-width:850px){.catalogue__heading{align-items:flex-start;flex-direction:column}.catalogue__heading>div{flex-wrap:wrap}.catalogue__toolbar select{max-width:100%}.catalogue__category{flex:1}.catalogue__search{flex-basis:100%}}
</style>
