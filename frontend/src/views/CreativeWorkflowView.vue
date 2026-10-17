<script setup>
// 原：import { computed, nextTick, ref, watch } from "vue";
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from "vue";
import {
  VueFlow,
  Handle,
  Position,
  MarkerType,
  useVueFlow,
  addEdge,
} from "@vue-flow/core";
import "@vue-flow/core/dist/style.css";
import "@vue-flow/core/dist/theme-default.css";
import { useWorkspace } from "../components/creative/useWorkspace.js";
import {
  NODE_TYPES,
  MODES,
  copy,
  identifier,
  validateWorkflow,
} from "../services/creative/contract.js";
import { creativeSelection } from "../state/creative-workspace.js";
// 原：import { setView } from "../state/app.js";
import { appState, setView } from "../state/app.js";
import AppButton from "../components/ui/AppButton.vue";
import Icon from "../components/ui/DashboardIcon.vue";
import HelpTip from "../components/creative/HelpTip.vue";
import AppDialog from "../components/ui/AppDialog.vue";
// 原仅显示节点标题。新增内容说明和当前选中素材预览，不改节点执行合同。
const { data, loading, busy, error, service, refresh, action } = useWorkspace();
const workflow = ref(null),
  nodes = ref([]),
  edges = ref([]),
  selectedId = ref(""),
  search = ref(""),
  domain = ref(""),
  nodeKind = ref("prompt"),
  dirty = ref(false),
  issues = ref([]),
  importError = ref(""),
  archiveOpen = ref(false),
  deleteOpen = ref(false),
  focused = ref(false),
  libraryOpen = ref(false);
const namingOpen = ref(false), namingMode = ref('create'), nameDraft = ref(''), nameError = ref('');
const editorRef = ref(null), fullscreen = ref(false), fullscreenFallback = ref(false);
function openNaming(mode) {
 namingMode.value=mode;nameDraft.value=mode==='create'?'我的商品创作流程':workflow.value?.name||'';nameError.value='';namingOpen.value=true;
}
async function submitName() {
 const name=nameDraft.value.trim();
 if(!name||name.length>80){nameError.value='请输入1–80个字符的工作流名称。';return;}
 if(busy.value)return;
 if(namingMode.value==='create') {if(await create(name))namingOpen.value=false;}
 else {
  const result=await action(s=>s.saveWorkflow({...graphDraft(),name},{publish:false}),'工作流名称已保存。');
  if(result){choose(result);namingOpen.value=false;}
 }
}
function syncFullscreen(){fullscreen.value=document.fullscreenElement===editorRef.value||fullscreenFallback.value;nextTick(positionInitialView);}
async function toggleFullscreen(){
 if(fullscreen.value){
  fullscreenFallback.value=false;
  if(document.fullscreenElement===editorRef.value)await document.exitFullscreen();
 } else {
  try {if(!editorRef.value?.requestFullscreen)throw new Error('unsupported');await editorRef.value.requestFullscreen();}
  catch {fullscreenFallback.value=true;}
 }
 syncFullscreen();
}
function fullscreenKey(event){if(event.key==='Escape'&&fullscreenFallback.value){fullscreenFallback.value=false;syncFullscreen();}}
onMounted(()=>{document.addEventListener('fullscreenchange',syncFullscreen);document.addEventListener('keydown',fullscreenKey);});
onBeforeUnmount(()=>{document.removeEventListener('fullscreenchange',syncFullscreen);document.removeEventListener('keydown',fullscreenKey);});
watch(()=>appState.view,view=>{if(view!=='creativeFlows'&&fullscreen.value)toggleFullscreen();});
const graph = useVueFlow({ id: "creative-editor" });
const canvasRef = ref(null),
  inspectorRef = ref(null);
const items = computed(() =>
  data.value.workflows.filter(
    (w) =>
      !w.archived &&
      (!domain.value || w.domain === domain.value) &&
      w.name.includes(search.value),
  ),
);
const groups=computed(()=>[{label:'系统默认流程',rows:items.value.filter(w=>w.builtin)},{label:'用户创建流程',rows:items.value.filter(w=>!w.builtin)}]);
async function removeWorkflow(){
 if(!editable.value||busy.value)return;
 const id=workflow.value.id;
 const result=await action(s=>s.deleteWorkflow(id),'工作流已删除，已有任务记录保留。');
 if(!result)return;
 if(creativeSelection.workflowId===id)creativeSelection.workflowId='';
 const next=data.value.workflows.find(w=>!w.archived);
 workflow.value=null;nodes.value=[];edges.value=[];selectedId.value='';dirty.value=false;
 if(next)choose(next);
 deleteOpen.value=false;
}
async function archiveWorkflow(){
 if(!editable.value||busy.value)return;
 const id=workflow.value.id;
 // 原无论成功失败均清空编辑器；失败时现在保留原流程。
 const result=await action(async s=>{await s.archiveWorkflow(id);return true;},'已归档。');
 if(!result)return;
 workflow.value=null;const next=data.value.workflows.find(w=>!w.archived);if(next)choose(next);
 archiveOpen.value=false;
}
const selectedNode = computed(() =>
  nodes.value.find((n) => n.id === selectedId.value),
);
const editable = computed(() => workflow.value && !workflow.value.builtin);
const currentInputAsset = computed(() => data.value.assets.find(a => creativeSelection.assetIds.includes(a.id) && a.type === 'image'));
function nodeDetail(node) {
  if (node.kind === 'input') return creativeSelection.product?.name || '使用本次任务的商品信息与参考素材';
  if (node.kind === 'prompt') {
    const template = data.value.templates.find(t => t.id === node.config?.template_id);
    return template ? template.name + ' · v' + template.version : '使用任务选择的模板，自动填入商品信息';
  }
  return { image: '根据提示词与参考图生成商品图片', video: '从参考素材生成动态画面', compose: '组合选定图片与镜头', review: '核对商品外观与文案后继续', save: '保存已确认作品，供下次复用', analyze: '并行核对报表并形成诊断依据', condition: '按条件连接不同的后续步骤' }[node.kind] || '';
}
const graphDraft = () => ({
  ...copy(workflow.value),
  nodes: nodes.value.map((n) => ({
    id: n.id,
    type: "creative",
    position: { x: n.position.x, y: n.position.y },
    data: {
      kind: n.data.kind,
      label: n.data.label,
      config: copy(n.data.config || {}),
    },
  })),
  edges: edges.value.map((e) => ({
    id: e.id,
    source: e.source,
    target: e.target,
    sourceHandle: e.sourceHandle || "output",
    targetHandle: "input",
    type: "smoothstep",
  })),
});
// 原：初始调用全图 fitView，窄屏会以全图中心裁切输入节点。
// 现在先保证文字大小；装不下时从输入节点开始，用户可平移或主动查看全图。
async function positionInitialView() {
  await nextTick();
  if (!canvasRef.value?.clientWidth || !nodes.value.length) return;
  await graph.fitView({
    padding: 0.08,
    minZoom: 0.85,
    maxZoom: 1,
    duration: 0,
  });
  const viewport = graph.getViewport();
  const entry =
    nodes.value.find((n) => n.data.kind === "input") ||
    nodes.value.find((n) => !edges.value.some((e) => e.target === n.id)) ||
    nodes.value[0];
  const left = entry.position.x * viewport.zoom + viewport.x;
  const right =
    Math.max(...nodes.value.map((n) => n.position.x + 188)) * viewport.zoom +
    viewport.x;
  // 原：所有尺寸均居中，手机首屏只能看到节点顶部。
  // if (left < 24 || right > canvasRef.value.clientWidth - 24) {
  const narrowScreen = window.matchMedia("(max-width: 700px)").matches;
  if (narrowScreen || left < 24 || right > canvasRef.value.clientWidth - 24) {
    await graph.setViewport(
      {
        x: 24 - entry.position.x * viewport.zoom,
        // 原：y = (canvasRef.value.clientHeight - 180 * viewport.zoom) / 2 - entry.position.y * viewport.zoom
        y: (narrowScreen ? 24 : (canvasRef.value.clientHeight - 180 * viewport.zoom) / 2) - entry.position.y * viewport.zoom,
        zoom: viewport.zoom,
      },
      { duration: 0 },
    );
  }
}
function isNarrowCanvas() {
  // 原断点为 1280px，但设置面板实际到 1180px 才移到画布下方。
  // return window.matchMedia("(max-width: 1280px)").matches;
  return window.matchMedia("(max-width: 1180px)").matches;
}
// 页面使用 v-show 保留草稿；重新进入和跨越手机断点时恢复可读初始视口。
const phoneViewport = window.matchMedia("(max-width: 700px)");
function restoreVisibleCanvas() {
  if (appState.view === "creativeFlows") nextTick(positionInitialView);
}
watch(() => appState.view, restoreVisibleCanvas, { flush: "post" });
onMounted(() => phoneViewport.addEventListener("change", restoreVisibleCanvas));
onBeforeUnmount(() => phoneViewport.removeEventListener("change", restoreVisibleCanvas));
async function selectNode(id) {
  // 原 node-click：仅 selectedId = $event.node.id。
  selectedId.value = id;
  await nextTick();
  if (isNarrowCanvas()) {
    const title = inspectorRef.value?.querySelector("h3");
    // 原 block: "center" 会把整个工作区强制重定位。
    // title?.scrollIntoView({ block: "center", behavior: "instant" });
    title?.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
    title?.focus({ preventScroll: true });
  }
}
async function closeInspector() {
  selectedId.value = "";
  await nextTick();
  if (isNarrowCanvas()) {
    // 原关闭面板时强制把画布移到页面中央。
    // canvasRef.value?.scrollIntoView({ block: "center", behavior: "instant" });
    canvasRef.value?.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "instant" });
    canvasRef.value?.focus({ preventScroll: true });
  }
}
// 原初始视图：graph.fitView({ padding: 0.15, minZoom: 0.7, maxZoom: 1, duration: 0 });
// 原 fit-view-on-init 会把节点缩得过小；现在初始缩放至少 85%，整体查看由“适应画布”触发。
function choose(row) {
  workflow.value = copy(row);
  nodes.value = copy(row.nodes);
  edges.value = copy(row.edges);
  selectedId.value = "";
  dirty.value = false;
  issues.value = [];
  nextTick(positionInitialView);
}
watch(
  () => data.value.workflows,
  (rows) => {
    if (!workflow.value && rows.length)
      choose(
        rows.find((w) => w.id === creativeSelection.workflowId) ||
          rows.find((w) => w.id === "flow-image") ||
          rows[0],
      );
  },
);
watch(
  () => creativeSelection.workflowId,
  (id) => {
    const row = data.value.workflows.find((w) => w.id === id);
    if (row) choose(row);
  },
);
function editChanged() {
  dirty.value = true;
  issues.value = [];
}
function connect(connection) {
  if (!editable.value) return;
  edges.value = addEdge({ ...connection, type: "smoothstep" }, edges.value);
  editChanged();
}
function newNode() {
  if (!editable.value) return;
  if (nodes.value.length >= 24) {
    error.value = "最多添加 24 个节点。";
    return;
  }
  const kind = nodeKind.value;
  nodes.value.push({
    id: identifier("node"),
    type: "creative",
    position: { x: 100 + nodes.value.length * 100, y: 220 },
    data: {
      kind,
      label: NODE_TYPES[kind].label,
      config: kind === "condition" ? { equals: "video" } : {},
    },
  });
  selectedId.value = nodes.value.at(-1).id;
  editChanged();
}
function removeNode() {
  if (!editable.value || !selectedId.value) return;
  const id = selectedId.value;
  nodes.value = nodes.value.filter((n) => n.id !== id);
  edges.value = edges.value.filter((e) => e.source !== id && e.target !== id);
  selectedId.value = "";
  editChanged();
}
function arrange() {
  if (!workflow.value) return;
  const remaining = new Set(nodes.value.map((n) => n.id)),
    done = new Set();
  let stage = 0;
  while (remaining.size) {
    const ready = [...remaining].filter((id) =>
      edges.value
        .filter((e) => e.target === id)
        .every((e) => done.has(e.source)),
    );
    if (!ready.length) {
      issues.value = ["请先移除循环连线再自动排列。"];
      return;
    }
    ready.forEach((id, i) => {
      const node = nodes.value.find((n) => n.id === id);
      // 原排列间距：stage * 195，i * 120。
      node.position = { x: stage * 244, y: 70 + i * 156 };
      done.add(id);
      remaining.delete(id);
    });
    stage++;
  }
  if (editable.value) editChanged();
  nextTick(positionInitialView);
}
async function duplicate() {
  const result = await action(
    (s) =>
      s.saveWorkflow(
        { ...graphDraft(), name: workflow.value.name + " · 我的版本" },
        { duplicate: true },
      ),
    "工作流已复制，可以自由编辑。",
  );
  if (result) choose(result);
}
// 原新建固定名称：async function create() { ... name: "我的商品创作流程" ... }
async function create(name = "我的商品创作流程") {
  const base = data.value.workflows.find((w) => w.id === "flow-image");
  if (!base) {nameError.value="默认流程尚未读取，请刷新后重试。";return null;}
  const result = await action(
    (s) =>
      s.saveWorkflow(
        { ...copy(base), name },
        { duplicate: true },
      ),
    "草稿已创建。",
  );
  if (result) choose(result);
  return result;
}
async function save(publish = false) {
  issues.value = validateWorkflow(graphDraft());
  if (publish && issues.value.length) return;
  const result = await action(
    (s) => s.saveWorkflow(graphDraft(), { publish }),
    publish ? "工作流已发布，可以在创作中选择。" : "草稿已保存。",
  );
  if (result) choose(result);
}
function useWorkflow() {
  creativeSelection.workflowId = workflow.value.id;
  creativeSelection.mode = workflow.value.mode;
  creativeSelection.revision++;
  setView(workflow.value.domain === "ads" ? "ads" : "creative");
}
function exportGraph() {
  const blob = new Blob(
      [
        JSON.stringify(
          { schema_version: "creative-v1", workflow: graphDraft() },
          null,
          2,
        ),
      ],
      { type: "application/json" },
    ),
    url = URL.createObjectURL(blob),
    a = document.createElement("a");
  a.href = url;
  a.download = "电商工作流.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
async function importGraph(event) {
  const file = event.target.files?.[0];
  event.target.value = "";
  if (!file) return;
  try {
    if (file.size > 150000) throw new Error("工作流文件不能超过 150 KB。");
    const input = JSON.parse(await file.text());
    if (
      input.schema_version !== "creative-v1" ||
      !Array.isArray(input.workflow?.nodes) ||
      !Array.isArray(input.workflow?.edges)
    )
      throw new Error("文件不符合 creative-v1 工作流格式。");
    const w = input.workflow;
    if (w.nodes.length > 24 || w.edges.length > 80)
      throw new Error("流程超出节点或连线上限。");
    const sanitized = {
      name: String(w.name || "导入工作流").slice(0, 80),
      domain: w.domain === "ads" ? "ads" : "creative",
      mode: [...MODES.map((m) => m.value), "ads"].includes(w.mode)
        ? w.mode
        : "image",
      nodes: w.nodes.map((n) => ({
        id: String(n.id).slice(0, 80),
        type: "creative",
        position: {
          x: Number(n.position?.x) || 0,
          y: Number(n.position?.y) || 0,
        },
        data: {
          kind: String(n.data?.kind),
          label: String(n.data?.label || "").slice(0, 80),
          config: {
            role:
              Number.isInteger(n.data?.config?.role) &&
              n.data.config.role >= 0 &&
              n.data.config.role <= 5
                ? n.data.config.role
                : null,
            template_id: String(n.data?.config?.template_id || ""),
            equals: String(n.data?.config?.equals || "video"),
          },
        },
      })),
      edges: w.edges.map((e) => ({
        id: String(e.id).slice(0, 80),
        source: String(e.source).slice(0, 80),
        target: String(e.target).slice(0, 80),
        sourceHandle:
          e.sourceHandle === "no"
            ? "no"
            : e.sourceHandle === "yes"
              ? "yes"
              : "output",
        targetHandle: "input",
        type: "smoothstep",
      })),
    };
    const errors = validateWorkflow(sanitized);
    if (errors.length) throw new Error(errors.join(" "));
    const row = await action(
      (s) => s.saveWorkflow(sanitized, { duplicate: true }),
      "工作流已导入为草稿。",
    );
    if (row) choose(row);
  } catch (e) {
    importError.value = e.message;
  }
}
defineExpose({ refresh });
</script>
<template>
  <div
    class="creative-page workflow-workspace"
    :class="{ 'is-focused': focused }"
  >
    <div class="creative-toolbar">
      <p>复制默认流程，再调整节点、参数和分支；发布后可直接运行。</p>
      <div class="creative-actions">
        <span class="creative-mode">演示执行</span
        ><label class="creative-link"
          >导入流程<input
            type="file"
            class="sr-only"
            accept=".json,application/json"
            @change="importGraph" /></label
        ><AppButton variant="primary" :disabled="loading || busy" @click="openNaming('create')">新建工作流</AppButton>
      </div>
    </div>
    <p v-if="error || importError" role="alert" class="creative-error">
      {{ error || importError }}
    </p>
    <div class="flow-browser">
      <aside class="flow-library" :class="{ 'is-expanded': libraryOpen }">
        <button
          class="flow-library__toggle"
          :aria-expanded="libraryOpen"
          @click="libraryOpen = !libraryOpen"
        >
          {{ libraryOpen ? "收起流程列表" : "选择其他工作流"
          }}<Icon name="chevronDown" :size="18" />
        </button>
        <label class="creative-field"
          ><span class="sr-only">搜索工作流</span
          ><input v-model="search" placeholder="搜索流程" /></label
        ><select v-model="domain" aria-label="工作流业务">
          <option value="">全部业务</option>
          <option value="creative">图片与视频</option>
          <option value="ads">智能投放</option></select
        ><!-- 原默认与用户流程平铺，数量增加会拉长整页。 -->
        <div class="flow-library__scroll" tabindex="0" aria-label="工作流列表">
         <section v-for="group in groups" :key="group.label" class="flow-library__group">
          <h3>{{group.label}} <span>{{group.rows.length}}</span></h3>
          <button v-for="w in group.rows" :key="w.id" :aria-pressed="workflow?.id===w.id" @click="choose(w)">
           <strong>{{w.name}}</strong><small>{{w.builtin?'系统默认 · 只读':'用户创建 · 可编辑'}} · v{{w.version}} · {{w.status==='published'?'已发布':'草稿'}}</small>
          </button>
          <p v-if="!group.rows.length" class="creative-empty">{{group.label==='用户创建流程'?'暂无用户创建流程，可点击新建工作流。':'没有匹配的默认流程。'}}</p>
         </section>
        </div>
        <p v-if="!items.length && !loading" class="creative-empty">
          没有匹配的工作流。
        </p>
      </aside>
      <section v-if="workflow" ref="editorRef" class="flow-editor" :class="{'is-fullscreen':fullscreen,'is-fullscreen-fallback':fullscreenFallback}" aria-label="工作流画布编辑器">
        <header class="flow-editor__heading">
          <div>
            <input
              v-if="editable"
              v-model="workflow.name"
              aria-label="工作流名称"
              maxlength="80"
              @input="editChanged"
            />
            <h2 v-else>{{ workflow.name }}</h2>
            <p>
              {{
                workflow.builtin
                  ? "内置流程可直接使用；复制后自由修改。"
                  : dirty
                    ? "有未保存的修改。"
                    : "图和参数均已保存。"
              }}
            </p>
          </div>
          <div class="creative-actions">
            <AppButton v-if="editable" variant="outline" size="sm" @click="openNaming('rename')">修改名称</AppButton>
            <AppButton variant="outline" size="sm" @click="duplicate"
              >复制流程</AppButton
            ><AppButton
              v-if="editable"
              size="sm"
              :busy="busy"
              @click="save(false)"
              >保存草稿</AppButton
            ><AppButton
              v-if="editable"
              variant="primary"
              size="sm"
              :busy="busy"
              @click="save(true)"
              >校验并发布</AppButton
            ><AppButton
              v-if="workflow.status === 'published' && !dirty"
              variant="primary"
              size="sm"
              @click="useWorkflow"
              >使用流程</AppButton
            >
          </div>
        </header>
        <div class="flow-editor__toolbar">
          <div class="creative-actions">
            <select
              v-model="nodeKind"
              aria-label="新增节点类型"
              :disabled="!editable"
            >
              <option v-for="(n, key) in NODE_TYPES" :key="key" :value="key">
                {{ n.label }}
              </option></select
            ><AppButton size="sm" :disabled="!editable" @click="newNode"
              >添加节点</AppButton
            ><AppButton variant="ghost" size="sm" @click="arrange"
              >横向排列</AppButton
            ><AppButton
              variant="ghost"
              size="sm"
              @click="issues = validateWorkflow(graphDraft())"
              >检查连线</AppButton
            >
          </div>
          <div class="creative-actions">
            <AppButton variant="outline" size="sm" :aria-pressed="fullscreen" @click="toggleFullscreen">{{fullscreen?'退出全屏':'全屏画布'}}</AppButton>
            <AppButton variant="ghost" size="sm" @click="focused = !focused">{{
              focused ? "显示流程列表" : "专注画布"
            }}</AppButton>
            <button
              title="缩小画布"
              aria-label="缩小画布"
              @click="graph.zoomOut()"
            >
              −</button
            ><button
              title="放大画布"
              aria-label="放大画布"
              @click="graph.zoomIn()"
            >
              ＋</button
            ><AppButton
              variant="ghost"
              size="sm"
              @click="graph.fitView({ padding: 0.15 })"
              >适应画布</AppButton
            ><AppButton variant="ghost" size="sm" @click="exportGraph"
              >导出</AppButton
            >
          </div>
        </div>
        <div
          class="flow-editor__body"
          :class="{ 'has-inspector': selectedNode }"
        >
          <div ref="canvasRef" class="flow-canvas" tabindex="-1">
            <VueFlow
              id="creative-editor"
              v-model:nodes="nodes"
              v-model:edges="edges"
              :nodes-draggable="editable"
              :nodes-connectable="editable"
              :edges-updatable="false"
              :delete-key-code="editable ? ['Backspace', 'Delete'] : null"
              :min-zoom="0.2"
              :max-zoom="1.6"
              :default-edge-options="{
                type: 'smoothstep',
                style: { stroke: 'var(--seal-deep)', strokeWidth: 1.5 },
                markerEnd: { type: MarkerType.ArrowClosed, color: '#7c84ff' },
              }"
              :fit-view-on-init="false"
              @nodes-initialized="positionInitialView"
              @connect="connect"
              @node-click="selectNode($event.node.id)"
              @pane-click="selectedId = ''"
              @node-drag-stop="editable && editChanged()"
              @edges-change="
                editable &&
                $event.some((e) => e.type === 'remove') &&
                editChanged()
              "
              @nodes-change="
                editable &&
                $event.some((e) => e.type === 'remove') &&
                editChanged()
              "
              aria-label="工作流画布"
              ><template #node-creative="{ data: nodeData, selected }"
                ><div
                  class="flow-node"
                  :class="{ 'is-selected': selected }"
                  :data-kind="nodeData.kind"
                >
                  <Handle
                    v-if="nodeData.kind !== 'input'"
                    id="input"
                    type="target"
                    :position="Position.Left"
                  /><Icon
                    :name="NODE_TYPES[nodeData.kind]?.icon || 'info'"
                    :size="16"
                  /><strong>{{ nodeData.label }}</strong
                  ><!-- 原仅显示节点类型：<small>{{ NODE_TYPES[nodeData.kind]?.label }}</small> --><small>{{ NODE_TYPES[nodeData.kind]?.label }}</small
                  ><div class="flow-node__content"><img v-if="nodeData.kind === 'input' && currentInputAsset" :src="service?.mediaURL(currentInputAsset)" alt="本次选定的输入素材" /><p>{{nodeDetail(nodeData)}}</p><span>{{ { input: '任务输入', prompt: '模板配置', image: '模型执行', video: '模型执行', review: '等待人工核对', save: '素材库', analyze: '报表分析' }[nodeData.kind] || '处理步骤' }}</span></div
                  ><template v-if="nodeData.kind === 'condition'"
                    ><Handle
                      id="yes"
                      type="source"
                      :position="Position.Right"
                      :style="{ top: '30%' }"
                    /><Handle
                      id="no"
                      type="source"
                      :position="Position.Right"
                      :style="{ top: '72%' }"
                    /><span class="flow-node__branches">是／否</span></template
                  ><Handle
                    v-else-if="nodeData.kind !== 'save'"
                    id="output"
                    type="source"
                    :position="Position.Right"
                  /></div></template
            ></VueFlow>
          </div>
          <!-- 原设置面板常驻并占用 200px；现在选中节点才展开。 -->
          <aside v-if="selectedNode" ref="inspectorRef" class="flow-inspector">
            <h3 tabindex="-1">
              节点设置<HelpTip
                label="连线"
                text="从节点右侧圆点拖到后续节点左侧圆点。条件节点上方是满足分支，下方是不满足分支。点选节点后配置参数。"
              />
            </h3>
            <AppButton variant="ghost" size="sm" @click="closeInspector"
              >关闭节点设置</AppButton
            >
            <template v-if="selectedNode"
              ><label class="creative-field"
                ><span>节点名称</span
                ><input
                  v-model="selectedNode.data.label"
                  maxlength="80"
                  :disabled="!editable"
                  @input="editChanged"
              /></label>
              <p>{{ NODE_TYPES[selectedNode.data.kind]?.hint }}</p>
              <label
                v-if="selectedNode.data.kind === 'prompt'"
                class="creative-field"
                ><span>提示词模板</span
                ><select
                  v-model="selectedNode.data.config.template_id"
                  :disabled="!editable"
                  @change="editChanged"
                >
                  <option value="">使用创作页面所选模板</option>
                  <option
                    v-for="t in data.templates.filter((t) => !t.archived)"
                    :key="t.id"
                    :value="t.id"
                  >
                    {{ t.name }}
                  </option>
                </select></label
              ><label
                v-if="selectedNode.data.kind === 'analyze'"
                class="creative-field"
                ><span>分析角色</span
                ><select
                  v-model.number="selectedNode.data.config.role"
                  :disabled="!editable"
                  @change="editChanged"
                >
                  <option :value="null">完整诊断</option>
                  <option :value="0">数据核验</option>
                  <option :value="1">经营收益</option>
                  <option :value="2">投放效果</option>
                  <option :value="3">素材分析</option>
                  <option :value="4">策略与风险汇合</option>
                </select></label
              ><label
                v-if="selectedNode.data.kind === 'condition'"
                class="creative-field"
                ><span>满足条件：创作类型为</span
                ><select
                  v-model="selectedNode.data.config.equals"
                  :disabled="!editable"
                  @change="editChanged"
                >
                  <option v-for="m in MODES" :key="m.value" :value="m.value">
                    {{ m.label }}
                  </option>
                </select></label
              ><AppButton
                v-if="editable"
                variant="danger"
                size="sm"
                @click="removeNode"
                >删除选中节点</AppButton
              ></template
            >
            <p v-else>点击节点查看说明。拖拽连线搭建自己的步骤。</p>
            <!-- 原流程级控件随节点设置显示；已移到画布下方。 -->
          </aside>
        </div>
        <div v-if="editable" class="flow-settings">
          <label class="creative-field"
            ><span>流程适用功能</span
            ><select
              v-model="workflow.mode"
              @change="
                workflow.domain = workflow.mode === 'ads' ? 'ads' : 'creative';
                editChanged();
              "
            >
              <option v-for="m in MODES" :key="m.value" :value="m.value">
                {{ m.label }}
              </option>
              <option value="ads">投放诊断</option>
            </select></label
          ><AppButton variant="ghost" size="sm" @click="archiveOpen = true"
            >归档此流程</AppButton
          ><AppButton variant="danger" size="sm" :disabled="busy" @click="deleteOpen=true">删除工作流</AppButton>
        </div>
        <ul v-if="issues.length" class="flow-issues" role="alert">
          <li v-for="issue in issues" :key="issue">{{ issue }}</li>
        </ul>
        <p v-else class="flow-caption">
          {{ nodes.length }} 个节点 · {{ edges.length }} 条依赖 ·
          串行横排，并行上下排列。拖动画布查看后续节点，点击节点打开设置；“适应画布”查看全图。
        </p>
      </section>
    </div>
    <AppDialog :open="namingOpen" :title="namingMode==='create'?'新建工作流':'修改工作流名称'" @close="namingOpen=false">
      <form id="workflow-name-form" @submit.prevent="submitName"><label class="creative-field"><span>流程名称</span><input v-model="nameDraft" aria-label="新流程名称" maxlength="80" autofocus @input="nameError=''" /></label><p v-if="nameError" role="alert" class="creative-error">{{nameError}}</p><p v-if="error" role="alert" class="creative-error">{{error}}</p></form>
      <template #footer><AppButton :disabled="busy" @click="namingOpen=false">取消</AppButton><AppButton variant="primary" type="submit" form="workflow-name-form" :busy="busy" :disabled="!nameDraft.trim()">{{namingMode==='create'?'创建工作流':'保存名称'}}</AppButton></template>
    </AppDialog>
    <AppDialog :open="deleteOpen" title="删除工作流" description="删除后无法恢复该流程目录项，已有任务和历史版本记录保留。系统默认流程不可删除。" @close="deleteOpen=false">
     <p>确认删除「{{workflow?.name}}」？{{dirty?'未保存的修改也会丢弃。':''}}</p>
     <template #footer><AppButton :disabled="busy" @click="deleteOpen=false">取消</AppButton><AppButton variant="danger" :disabled="busy" @click="removeWorkflow">确认删除</AppButton></template>
    </AppDialog>
    <AppDialog
      :open="archiveOpen"
      title="归档工作流"
      description="已有任务继续使用原快照；此流程不再出现在新建任务选项中。"
      @close="archiveOpen = false"
      ><template #footer
        ><AppButton @click="archiveOpen = false">取消</AppButton
        ><AppButton
          variant="danger"
          :disabled="busy"
          @click="archiveWorkflow"
          >确认归档</AppButton
        ></template
      ></AppDialog
    >
  </div>
</template>
<style scoped>
.flow-library__scroll{max-height:min(480px,55dvh);min-height:0;overflow-y:auto;scrollbar-width:thin;scrollbar-gutter:stable;display:flex;flex-direction:column;gap:16px;}
.flow-library__group{display:grid;gap:8px;}.flow-library__group h3{font-size:12px;color:var(--ink-muted);display:flex;justify-content:space-between;padding:8px 0;margin:0;border-bottom:1px solid var(--line-soft);}
.flow-library__group button{text-align:left;padding:12px 10px;border:1px solid transparent;border-radius:8px;min-width:0;overflow-wrap:anywhere;}
.flow-library__group button[aria-pressed=true]{background:var(--seal-wash);border-color:var(--seal-line);}
.flow-library__group strong{font-size:12px;font-weight:500;}.flow-library__group small{display:block;font-size:11px;color:var(--ink-muted);margin-top:8px;line-height:1.6;}
@media(max-width:760px){.flow-library__scroll{grid-column:1/-1;max-height:300px;}}

/* 原布局样式（已由统一样式替代）

.flow-browser {
  display: grid;
  grid-template-columns: 185px minmax(0, 1fr);
  gap: 18px;
}
.flow-library {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.flow-library > select {
  border: 1px solid var(--line);
  border-radius: 5px;
  padding: 8px;
  background: var(--surface);
  color: var(--ink);
  font-size: 12px;
}
.flow-library > button {
  text-align: left;
  border: 1px solid transparent;
  border-radius: 5px;
  padding: 13px 10px;
}
.flow-library > button[aria-pressed="true"] {
  background: var(--seal-wash);
  border-color: var(--seal-line);
}
.flow-library strong {
  font-size: 12px;
  font-weight: 500;
}
.flow-library small {
  display: block;
  font-size: 10px;
  color: var(--ink-muted);
  margin-top: 7px;
  line-height: 1.6;
}
.flow-editor {
  min-width: 0;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--surface);
  overflow: hidden;
}
.flow-editor__heading {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  padding: 16px;
  gap: 14px;
  flex-wrap: wrap;
}
.flow-editor__heading h2 {
  font-size: 14px;
}
.flow-editor__heading p {
  margin: 7px 0 0;
  color: var(--ink-muted);
  font-size: 11px;
}
.flow-editor__heading input {
  background: transparent;
  border: 0;
  border-bottom: 1px solid var(--line);
  color: var(--ink);
  padding: 3px 0;
  font-weight: 500;
  max-width: 250px;
  width: 100%;
}
.flow-editor__toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 10px 16px;
  border-block: 1px solid var(--line-soft);
}
.flow-editor__toolbar select {
  background: var(--paper);
  border: 1px solid var(--line);
  color: var(--ink);
  padding: 6px;
  border-radius: 4px;
  font-size: 11px;
  max-width: 145px;
}
.flow-editor__toolbar button[title] {
  font-size: 18px;
  color: var(--ink-muted);
  width: 25px;
}
.flow-editor__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 200px;
  min-height: 430px;
}
.flow-canvas {
  height: 430px;
  min-width: 0;
  position: relative;
  background: var(--paper);
}
.flow-inspector {
  padding: 16px;
  border-left: 1px solid var(--line-soft);
  display: flex;
  flex-direction: column;
  gap: 15px;
  font-size: 12px;
}
.flow-inspector h3 {
  font-size: 12px;
  display: flex;
  align-items: center;
  gap: 3px;
}
.flow-inspector p {
  font-size: 11px;
  color: var(--ink-muted);
  line-height: 1.75;
  margin: 0;
}
.flow-inspector .creative-field input,
.flow-inspector select {
  font-size: 11px;
}
.flow-node {
  width: 137px;
  min-height: 82px;
  display: grid;
  grid-template-columns: 18px 1fr;
  gap: 8px 7px;
  align-content: center;
  padding: 12px 10px;
  background: var(--surface);
  border: 1px solid var(--line-strong);
  border-radius: 6px;
  color: var(--ink);
  box-shadow: 0 3px 10px #0001;
}
.flow-node.is-selected {
  border-color: var(--seal-deep);
}
.flow-node strong {
  font-weight: 500;
  font-size: 12px;
  overflow-wrap: anywhere;
  line-height: 1.5;
}
.flow-node small {
  grid-column: 2;
  color: var(--ink-muted);
  font-size: 10px;
}
.flow-node__branches {
  position: absolute;
  right: -26px;
  top: 24px;
  font-size: 9px;
  color: var(--ink-muted);
}
.flow-node :deep(.vue-flow__handle) {
  width: 8px;
  height: 8px;
  background: var(--seal-deep);
  border: 2px solid var(--surface);
}
.flow-canvas :deep(.vue-flow__edge-path) {
  stroke: var(--seal-deep);
}
.flow-canvas :deep(.vue-flow__node) {
  background: none;
  border: 0;
}
.flow-issues {
  font-size: 12px;
  color: var(--brick);
  margin: 0;
  padding: 14px 18px 14px 32px;
  line-height: 1.8;
  border-top: 1px solid var(--line-soft);
}
.flow-caption {
  font-size: 11px;
  color: var(--ink-muted);
  padding: 12px 16px;
  margin: 0;
  border-top: 1px solid var(--line-soft);
}
@media (max-width: 1180px) {
  .flow-browser {
    grid-template-columns: 155px minmax(0, 1fr);
  }
  .flow-editor__body {
    grid-template-columns: 1fr;
  }
  .flow-inspector {
    border-left: 0;
    border-top: 1px solid var(--line-soft);
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
  }
  .flow-inspector h3 {
    grid-column: 1/-1;
  }
  .flow-canvas {
    height: 355px;
  }
}
@media (max-width: 760px) {
  .flow-browser {
    grid-template-columns: 1fr;
  }
  .flow-library {
    display: grid;
    grid-template-columns: 1fr 1fr;
  }
  .flow-library > select,
  .flow-library > .creative-field {
    grid-column: 1/-1;
  }
  .flow-library > button {
    padding: 9px;
  }
  .flow-inspector {
    grid-template-columns: 1fr;
  }
  .flow-canvas {
    height: 300px;
  }
  .flow-editor__toolbar {
    padding: 10px;
  }
  .flow-caption {
    line-height: 1.8;
  }
}

*/
/* 新布局见 styles/atelier.css。 */
</style>
