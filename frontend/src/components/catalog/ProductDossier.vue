<script setup>
import {computed,ref} from 'vue';
import Icon from '../ui/DashboardIcon.vue';
import AppButton from '../ui/AppButton.vue';
import AssetPreview from '../creative/AssetPreview.vue';
import {priceLabel} from '../../state/catalog-tasks.js';
const props=defineProps({product:{type:Object,required:true},error:{type:String,default:''},assets:{type:Array,default:()=>[]},assetsLoading:Boolean,assetsError:{type:String,default:''}});
const emit=defineEmits(['close','edit','assets','create','retry']);
const root=ref(null), closeButton=ref(null);
const cover=computed(()=>props.assets.find(asset=>asset.type==='image'));
const external=computed(()=>props.product.source_system?.startsWith('external__'));
const mainFields=computed(()=>[
 ['售价',`¥${priceLabel(props.product.price)}`],
 ['可用库存',props.product.stock==null?'暂无快照':`${props.product.stock} 件`],
 ['类别',props.product.category_name||'未分类'],
 ['商品状态',props.product.status||'未提供'],
]);
// 原 focus 会将页面滚动到预览位置：
// function focus(){root.value?.focus({preventScroll:true});root.value?.scrollIntoView({block:'nearest',behavior:'instant'});}
function focus(){root.value?.focus({preventScroll:true});}
defineExpose({focus});
</script>
<template>
 <section id="product-dossier" ref="root" class="product-dossier" tabindex="-1" aria-label="商品详情" @keydown.esc.stop="emit('close')">
  <div class="product-dossier__cover">
   <AssetPreview v-if="cover" :asset="cover" :url="cover.media_url" />
   <div v-else class="product-dossier__placeholder"><Icon name="catalog" :size="32"/><span>{{assetsLoading?'正在读取关联素材':'尚未关联商品图片'}}</span><button type="button" @click="emit('assets')">查看素材库</button></div>
  </div>
  <div class="product-dossier__information">
   <div class="product-dossier__identity"><span>{{product.product_id}}</span><span v-if="product.origin==='demo'">演示数据</span></div>
   <h2>{{product.name}}</h2>
   <p class="product-dossier__description">{{product.description||'商品描述尚未填写。'}}</p>
   <p v-if="error" class="form-note form-note--error" role="alert">{{error}} <button @click="emit('retry')">重新读取</button></p>
   <dl class="product-dossier__facts"><div v-for="[label,value] in mainFields" :key="label"><dt>{{label}}</dt><dd>{{value}}</dd></div></dl>
   <details class="product-dossier__more"><summary>来源与更多信息</summary><dl><dt>来源</dt><dd>{{product.source_system||'目录资料'}}</dd><dt>销量</dt><dd>{{product.sales==null?'暂无销量明细':`${product.sales} 件`}}</dd><dt>库存快照时间</dt><dd>{{product.stock_snapshot_at||'暂无快照'}}</dd><dt>更新时间</dt><dd>{{product.updated_at?new Date(product.updated_at).toLocaleString('zh-CN'):'未提供'}}</dd></dl></details>
  </div>
  <div class="product-dossier__materials">
   <button ref="closeButton" class="product-dossier__close" type="button" aria-label="关闭商品预览" v-explain="'关闭预览，返回商品列表'" @click="emit('close')"><Icon name="close" :size="18"/></button>
   <header><h3>关联素材</h3><button type="button" @click="emit('assets')">查看全部<Icon name="chevronRight" :size="14"/></button></header>
   <p v-if="assetsError" role="alert" class="product-dossier__notice">{{assetsError}}</p>
   <div v-else-if="assetsLoading" class="product-dossier__notice" role="status">正在读取素材…</div>
   <div v-else-if="assets.length" class="product-dossier__thumbnails"><button v-for="asset in assets.slice(0,3)" :key="asset.id" type="button" :aria-label="`查看关联素材 ${asset.name}`" @click="emit('assets')"><AssetPreview :asset="asset" :url="asset.media_url"/><span>{{asset.name}}</span></button></div>
   <p v-else class="product-dossier__notice">暂无关联素材，可在素材库上传并关联此商品。</p>
   <div class="product-dossier__actions"><AppButton v-if="!external" variant="outline" :disabled="!product.product_key||Boolean(error)" @click="emit('edit')"><Icon name="edit" :size="16"/>编辑商品</AppButton><AppButton variant="primary" :disabled="Boolean(error)" @click="emit('create')">生成图片／视频</AppButton></div>
   <p v-if="external" class="product-dossier__notice">由外部来源维护，在原系统修改后同步。</p>
  </div>
 </section>
</template>
<style scoped>
.product-dossier{position:relative;display:grid;grid-template-columns:180px minmax(0,1fr) minmax(250px,.65fr);gap:24px;padding:24px;border:1px solid var(--line);border-radius:10px;background:linear-gradient(110deg,var(--surface-warm),var(--workbench-preview));color:var(--workbench-preview-ink);align-items:start;}
.product-dossier__cover{width:180px;border-radius:8px;overflow:hidden;}
.product-dossier__cover .creative-preview{aspect-ratio:1;}
.product-dossier__cover :deep(img){object-fit:contain;background:var(--surface-sunk);}
.product-dossier:focus{outline:none;}
.product-dossier__placeholder{aspect-ratio:1;display:flex;flex-direction:column;justify-content:center;align-items:center;gap:12px;background:var(--surface-sunk);color:var(--ink-muted);text-align:center;font-size:12px;padding:16px;}
.product-dossier__placeholder button{color:var(--seal);font-size:12px;}
.product-dossier__identity{display:flex;gap:16px;align-items:center;font-size:11px;color:var(--ink-muted);margin-bottom:8px;}
.product-dossier h2{font-size:22px;line-height:1.4;font-weight:600;margin:0 0 10px;overflow-wrap:anywhere;}
.product-dossier__description{font-size:13px;line-height:1.7;color:var(--ink-soft);margin:0;max-width:60ch;overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;}
.product-dossier__facts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:20px 0 0;}
.product-dossier__facts div{border-right:1px solid var(--line);padding-right:12px;}
.product-dossier__facts div:last-child{border:0;}
.product-dossier dt{color:var(--ink-muted);font-size:12px;line-height:1.6;}
.product-dossier dd{margin:6px 0 0;font-size:14px;font-variant-numeric:tabular-nums;overflow-wrap:anywhere;}
.product-dossier__facts div:first-child dd{color:var(--seal);font-weight:600;}
.product-dossier__more{margin-top:16px;font-size:12px;color:var(--ink-muted);}
.product-dossier__more summary{cursor:pointer;width:fit-content;}
.product-dossier__more dl{display:grid;grid-template-columns:100px minmax(0,1fr);gap:6px 12px;margin:12px 0 0;}
.product-dossier__more dd{margin:0;font-size:12px;color:var(--ink-soft);}
.product-dossier__materials{border-left:1px solid var(--line);padding:4px 0 0 24px;min-width:0;}
.product-dossier__materials header{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:0 20px 16px 0;}
.product-dossier h3{font-size:14px;font-weight:500;margin:0;}
.product-dossier__materials header button{display:flex;align-items:center;font-size:12px;color:var(--seal);white-space:nowrap;}
.product-dossier__close{position:absolute;right:10px;top:10px;width:32px;height:32px;display:grid;place-items:center;border-radius:6px;color:var(--ink-muted);}
.product-dossier__close:hover{color:var(--ink);background:var(--surface-hover);}
.product-dossier__thumbnails{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;}
.product-dossier__thumbnails button{text-align:left;min-width:0;padding:0;}
.product-dossier__thumbnails span{display:block;font-size:11px;color:var(--ink-muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:6px;}
.product-dossier__actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:20px;}
.product-dossier__notice{font-size:12px;line-height:1.7;color:var(--ink-muted);margin:12px 0;}
@media(max-width:1280px){.product-dossier{grid-template-columns:140px minmax(0,1fr);gap:20px;}.product-dossier__cover{width:140px;}.product-dossier__materials{grid-column:1/-1;border-left:0;border-top:1px solid var(--line);padding:16px 0 0;display:flex;gap:16px;align-items:center;flex-wrap:wrap;}.product-dossier__materials header{margin:0;}.product-dossier__thumbnails{width:220px;}.product-dossier__actions{margin:0 0 0 auto;}}
@media(max-width:700px){.product-dossier{padding:20px 16px;grid-template-columns:1fr;gap:16px;}.product-dossier__cover{width:100%;}.product-dossier__cover .creative-preview,.product-dossier__placeholder{aspect-ratio:2.3;}.product-dossier h2{font-size:20px;}.product-dossier__identity{padding-right:28px;}.product-dossier__facts{grid-template-columns:1fr 1fr;gap:16px;}.product-dossier__facts div:nth-child(2){border:0;}.product-dossier__materials{display:block;}.product-dossier__materials header{margin:0 0 12px;}.product-dossier__thumbnails{width:100%;}.product-dossier__actions{margin-top:16px;}.product-dossier__more dl{grid-template-columns:80px minmax(0,1fr);}}
</style>
