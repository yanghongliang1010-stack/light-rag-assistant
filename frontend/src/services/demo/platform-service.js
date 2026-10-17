/** 与现有HTTP合同一致的展示路由。全部数据公开合成，所有写入只作用于此实例。 */
import fixture from './platform-fixture.json' with {type:'json'};
import {DEMO_PRODUCTS} from '../creative/data.js';
const copy=value=>structuredClone(value),now=()=>new Date().toISOString();
const id=prefix=>prefix+'-'+crypto.randomUUID();
export function createPlatformDemoService({owner,role='user'}={}) {
 const state=copy(fixture.responses);
 const stamp=now();let revision=1,historyRevision=0,history=null;
 const baseProduct=state['/api/v1/products'][0];
 const products=Array.from({length:24},(_,i)=>{const item=DEMO_PRODUCTS[i%3];return {...copy(baseProduct),product_key:'showcase-product-'+i,product_id:i<3?item.id:item.id+'-'+i,source_system:'manual_retail_csv',name:item.name+(i<3?'':' · '+['经典款','礼盒款','旅行款'][Math.floor(i/3)%3]),description:item.facts,category_name:['杯具','箱包','家居'][i%3],price:[129,89,69][i%3]+Math.floor(i/3)*10,stock:i===4?0:12+i*3,sales:18+i*7,origin:'demo',row_version:1,updated_at:stamp,stock_snapshot_at:stamp};});
 const baseTask=state['/api/v1/imports/tasks'][0];
 const tasks=Array.from({length:8},(_,i)=>({...copy(baseTask),task_id:'showcase-task-'+i,batch_id:'showcase-batch-'+i,created_at:stamp,state_changed_at:stamp,state:i===2?'failed':i===1?'validating':'completed',state_label:i===2?'失败':i===1?'校验中':'已完成',completed_step_count:i===2?3:i===1?5:9,can_retry:i===2,can_cancel:i===1,failure_message:i===2?'演示：销量文件缺少商品编号。':null,failed_step:i===2?'字段核验':null,target_module:'catalog'}));
 const document={source_name:'保温杯产品与售后说明',document_kind:'PRODUCT_MATERIAL',authorization_scope_ref:'public-showcase',text:'轻行保温杯，500ml，雾蓝色旋盖与便携提环。使用温水清洗，避免研磨工具。售后按适用规则办理。',knowledge_document_id:'showcase-doc-1',knowledge_document_version_id:'showcase-docv-1',document_version_id:'showcase-docv-1',content_blocks:[]};
 const knowledge=[{version_key:'展示商品知识库-v2',knowledge_base_version_id:'showcase-kb-v2',state:'active',visibility_state:'published',published_at:stamp,documents:[document,{...document,source_name:'直播常见问题',document_kind:'FAQ',text:'帆布包适合日常收纳，米色双提手；蜡烛使用时应远离可燃物。',knowledge_document_id:'showcase-doc-2',knowledge_document_version_id:'showcase-docv-2',document_version_id:'showcase-docv-2'}],chunking_config:{parent_chunk_size:800,child_chunk_size:200,child_chunk_overlap:40},chunk_count:12}];
 const feedback=Array.from({length:6},(_,i)=>({feedback_id:'showcase-feedback-'+i,category:['answer_quality','missing_data','other'][i%3],status:['open','in_review','resolved'][i%3],created_at:stamp,updated_at:stamp,session_id:'showcase-session',resolution_code:null}));
 const accounts=[{user_id:'showcase-admin',login_name:'演示管理员',role:'admin',account_state:'active',created_at:stamp},{user_id:'showcase-operator',login_name:'演示运营',role:'user',account_state:'active',created_at:stamp},{user_id:'showcase-editor',login_name:'演示内容编辑',role:'user',account_state:'active',created_at:stamp}];
 const connections=[{connection_id:'showcase-connection-1',connection_name:'演示商品同步',connector_key:'demo_catalog',source_system:'external__showcase',resource_reference:'catalog-v1',mode:'demo',state:'connected',tested_at:stamp,last_success_at:stamp,error:null}];
 state['/api/v1/products']=products;state['/api/v1/imports/tasks']=tasks;state['/api/v1/knowledge-bases']=knowledge;
 state['/api/v1/catalog/imports']=tasks.map(t=>({...t,profile_key:'product_catalog',source_system:'manual_retail_csv',summary:{created:20,updated:4}}));
 state['/api/v1/system/status']={data_date:stamp.slice(0,10),data_batch:'平台展示-2026',data_mode:'演示数据',degraded:false,degradation_reason:''};
 Object.assign(state['/api/v1/system/metrics/api'],{total_requests:1280,client_error_requests:12,server_error_requests:2,client_error_rate:12/1280,server_error_rate:2/1280,latency:{p95_upper_bound_ms:240,p50_upper_bound_ms:80},window_started_at:stamp});
 Object.assign(state['/api/v1/system/metrics/imports'],{completed_task_count:98,failed_task_count:2,terminal_task_count:100,success_rate:.98,failure_rate:.02,queue_depth:2,active_task_count:1,oldest_pending_seconds:12,state_counts:{completed:98,failed:2,pending:2}});
 Object.assign(state['/api/v1/system/metrics/ai'],{query_count:240,degraded_response_count:3,degraded_response_rate:3/240,rag_search_count:160,rag_no_result_count:4,rag_no_result_rate:4/160,model_success_count:236,model_failure_count:1,model_prompt_tokens:18400,model_completion_tokens:9200,cache_hits:206,cache_misses:34,cache_hit_rate:206/240});
 state['/api/v1/admin/observability/cache']={query_response:{enabled:true,hits:860,misses:140,hit_rate:.86,redis_online:true,negative_hits:8,bytes:124800,lock_contentions:4,wait_timeouts:0,refresh_failures:0,overloads:0,configuration:{max_bytes:16777216}},knowledge:{enabled:true,hits:120,misses:10}};
 state['/api/v1/agents/eval-baseline']={...state['/api/v1/agents/eval-baseline'],case_count:52,route_accuracy:1,tool_success_rate:1,evidence_completeness:1,failed_shapes:[],generated_at:stamp};
 const agentRun={run_id:'showcase-agent-run-1',workflow_key:'retail_inventory',state:'completed',created_at:stamp,started_at:stamp,finished_at:stamp,domain:'retail',routing_reason:'演示库存核验',tool_names:['inventory_snapshot'],steps:[{step_key:'read-inventory',label:'读取商品库存',state:'completed',agent_key:'coordinator',elapsed_ms:120}],tool_elapsed_ms:120,execution_agent_key:'coordinator',retry_count:0,source:'demo'};
 state['/api/v1/agent-runs']=[agentRun,{...agentRun,run_id:'showcase-agent-run-2',workflow_key:'retail_sales',routing_reason:'演示销量核验'}];
 state['/api/v1/releases']=[{release_id:'showcase-release-1',workflow_key:'retail_inventory',workflow_version:'v2',state:'draft',row_version:1,rollout_percent:0,health_failure_count:0,gate_summary:{route_accuracy:1,tool_success_rate:1,evidence_completeness:1}},{release_id:'showcase-release-2',workflow_key:'retail_sales',workflow_version:'v1',state:'active',row_version:2,rollout_percent:100,health_failure_count:0,gate_summary:{route_accuracy:1,tool_success_rate:1,evidence_completeness:1}}];
 history={currentSessionId:'web-showcase-session-1',sessions:products.slice(0,3).map((product,index)=>({id:'web-showcase-session-'+(index+1),title:product.name+'经营问答',customTitle:true,draft:'',outputFormat:'text',createdAt:stamp,updatedAt:stamp,turns:[{id:'showcase-turn-'+index,question:product.name+'的库存和销量情况如何？',answer:`演示库存 **${product.stock} 件**，演示销量 **${product.sales} 件**，售价 **¥${product.price}**。建议结合投放效果安排推广。`,status:'complete',answerMode:'structured',sources:[],toolNames:['showcase_catalog'],createdAt:stamp}]}))};
 function find(rows,key,keyName='id'){const row=rows.find(r=>r[keyName]===key);if(!row)throw new Error('演示记录不存在。');return row;}
 const response=value=>({handled:true,value:copy(value)});
 return {source:'demo',products,async request(path,{method='GET',body}={}){
  const url=new URL(path,'http://showcase.local'),p=url.pathname,q=url.searchParams;
  if(p.startsWith('/api/v1/admin/')&&role!=='admin')throw new Error('当前账号无权访问管理员功能。');
  if(p==='/api/v1/auth/history'){if(method==='PUT'){history=copy(body.workspace);historyRevision++;}return response({revision:historyRevision,workspace:history});}
  if(p==='/api/v1/products'){
   if(method==='POST'){const row={...copy(baseProduct),...copy(body),product_key:id('showcase-product'),source_system:'manual_retail_csv',origin:'demo',row_version:1,stock:0,sales:0,updated_at:now()};if(products.some(r=>r.product_id===row.product_id))throw new Error('商品编号已存在。');products.unshift(row);revision++;return response(row);}
   const keyword=(q.get('keyword')||'').trim();return response(products.filter(r=>!keyword||[r.name,r.product_id,r.category_name].some(v=>v.includes(keyword))));
  }
  if(p.startsWith('/api/v1/products/')){const row=find(products,decodeURIComponent(p.split('/').at(-1)),'product_key');if(method==='PATCH'){Object.assign(row,body,{row_version:row.row_version+1,updated_at:now()});revision++;}return response(row);}
  if(p==='/api/v1/catalog/revision')return response({revision});
  if(p==='/api/v1/catalog/config')return response({...state[p],revision});
  if(p==='/api/v1/admin/accounts')return response(accounts);
  if(p.startsWith('/api/v1/admin/accounts/')){const row=find(accounts,p.split('/').at(-1),'user_id');Object.assign(row,body);return response(row);}
  if(p==='/api/v1/admin/feedback')return response(feedback.filter(r=>!q.get('status')||r.status===q.get('status')));
  if(p.startsWith('/api/v1/admin/feedback/')){const row=find(feedback,p.split('/').at(-1),'feedback_id');Object.assign(row,body);return response(row);}
  if(p==='/api/v1/feedback'){const row={...body,feedback_id:id('showcase-feedback'),status:'open',created_at:now()};feedback.unshift(row);return response(row);}
  if(p==='/api/v1/imports/tasks'){const rows=tasks.filter(r=>!q.get('query')||r.task_id.includes(q.get('query'))||r.batch_id.includes(q.get('query')));const offset=Number(q.get('offset')||0);return response(rows.slice(offset,offset+Number(q.get('limit')||20)));}
  if(/^\/api\/v1\/imports\/tasks\/.+\/(retry|cancel)$/.test(p)){const parts=p.split('/'),row=find(tasks,parts.at(-2),'task_id');Object.assign(row,{state:parts.at(-1)==='cancel'?'cancelled':'completed',state_label:parts.at(-1)==='cancel'?'已取消':'已完成',can_retry:false,can_cancel:false,failure_message:null,completed_step_count:9});return response(row);}
  if(p==='/api/v1/knowledge-bases'){if(method==='POST'){const row={...knowledge[0],...copy(body),knowledge_base_version_id:id('showcase-kb'),published_at:now()};knowledge.unshift(row);}return response(method==='GET'?knowledge:{...knowledge[0],cache_cleanup_state:'completed',document_count:knowledge[0].documents.length});}
  if(p==='/api/v1/knowledge-bases/duplicates')return response({duplicates:[],duplicate_source_names:[],has_duplicates:false});
  if(p.startsWith('/api/v1/knowledge-bases/documents/'))return response({...document,source:'demo'});
  if(p==='/api/v1/external/connections'){if(method==='POST')connections.unshift({...body,connection_id:id('showcase-connection'),mode:'demo',state:'configured',error:null});return response(method==='GET'?connections:connections[0]);}
  if(p.startsWith('/api/v1/external/connections/')){const parts=p.split('/'),row=find(connections,parts[5],'connection_id'),action=parts[6];if(action==='history')return response([{sync_id:'showcase-sync',task_state:'completed',state:'completed',remote_version:'showcase-v2',started_at:now(),batch_id:'showcase-batch-0',summary:{created:2,updated:24}}]);if(action==='test')Object.assign(row,{state:'connected',tested_at:now()});if(action==='sync'){products[0].stock+=10;revision++;Object.assign(row,{state:'connected',last_success_at:now()});}if(action==='demo-version')row.resource_reference=q.get('version');return response(row);}
  if(p.startsWith('/api/v1/releases/')){const parts=p.split('/'),row=find(state['/api/v1/releases'],parts[4],'release_id');row.state=({'evaluate':'regression_checked','approval-request':'awaiting_approval','approve':'approved','rollout':'canary','promote':'active','rollback':'rolled_back'})[parts[5]]||row.state;if(body?.percent)row.rollout_percent=body.percent;row.row_version++;return response(row);}
  if(p==='/api/v1/agent-runs/'+agentRun.run_id||p==='/api/v1/agent-runs/showcase-agent-run-2')return response({...agentRun,run_id:p.split('/').at(-1)});
  if(p==='/api/v1/creative/capabilities')return response({...state[p],ads_connection:{name:'演示广告报表接口',configured:true},ad_source:'demo'});
  if(p==='/api/v1/creative/ads/sync')return response({source:'demo',campaigns:3,rows:90});
  if(p==='/api/v1/chat/stream'){
   const product=products.find(r=>(body.question||'').includes(r.name))||products[0];
   return response({answer:`**演示业务分析**\n\n${product.name}当前演示库存为 **${product.stock} 件**，演示累计销量为 **${product.sales} 件**，售价 **¥${product.price}**。\n\n建议结合库存、素材和投放效果安排推广。以上均为平台展示数据。`,answer_mode:'structured',intent:'inventory_query',sources:[{source_name:'平台展示商品目录',source_type:'structured',data_version:'showcase-v1'}],tool_names:['showcase_catalog'],cache_status:'bypassed'});
  }
  if(p.startsWith('/api/v1/chat/')&&method==='DELETE'||p.includes('/chat/streams/')&&p.endsWith('/cancel'))return response({state:'cancelled'});
  if(method==='GET'&&Object.hasOwn(state,p))return response(state[p]);
  if(/^\/api\/v1\/(products|catalog|imports|external|knowledge-bases|system|agents|agent-runs|workflows|releases|feedback|admin|creative|chat)/.test(p))throw new Error('展示模式暂不支持此操作；请切换真实工作区使用。');
  return {handled:false};
 },dispose(){history=null;}};
}
