<script setup>
import { computed, reactive, ref, watch, nextTick } from "vue";
import { appState } from "../state/app.js";
import { useWorkspace } from "../components/creative/useWorkspace.js";
import {
  creativeSelection,
  openWorkflow,
} from "../state/creative-workspace.js";
import {
  MODES,
  FORMAT_OPTIONS,
  compilePrompt,
  identifier,
} from "../services/creative/contract.js";
import { CREATIVE_SOURCE } from "../services/creative/index.js";
import AppButton from "../components/ui/AppButton.vue";
import Icon from "../components/ui/DashboardIcon.vue";
import AppDialog from "../components/ui/AppDialog.vue";
import AssetPicker from "../components/creative/AssetPicker.vue";
import AssetPreview from "../components/creative/AssetPreview.vue";
import HelpTip from "../components/creative/HelpTip.vue";
import RunPanel from "../components/creative/RunPanel.vue";
import TemplateManager from "../components/creative/TemplateManager.vue";
// 原统一使用演示商品／费用／按钮文案；新代码按实际数据与生成服务显示。
import ServiceConnections from "../components/creative/ServiceConnections.vue";
import CreativeWelcome from "../components/creative/CreativeWelcome.vue";
import { CREATIVE_SCENES } from "../services/creative/showcase.js";
const { data, loading, busy, error, service, refresh, action } = useWorkspace();
// 原默认直接展示参数表单：const tab = ref("create");
const tab = ref("home"),
  picker = ref(false),
  previewOpen = ref(false),
  runPanel = ref(null),
  customProduct = ref(false);
const form = reactive({
  provider: "demo",
  product_id: "",
  product_name: "",
  facts: "",
  mode: "image",
  workflow_id: "flow-image",
  template_id: "template-white",
  style: "自然简约",
  background: "干净的浅色背景",
  motion: "镜头缓慢推进",
  duration: 8,
  ratio: "1:1",
  asset_ids: [],
  budget: 10,
  confirmed_facts: false,
  simulate_failure: false,
  external_consent: false,
});
const selectedModel = computed(() =>
  data.value.models.find((m) => m.id === form.provider),
);
watch([() => data.value.models, () => form.mode], () => {
  if (
    !selectedModel.value?.configured ||
    (selectedModel.value.modes &&
      !selectedModel.value.modes.includes(form.mode))
  ) {
    const available = data.value.models.find(
      (m) => m.configured && (!m.modes || m.modes.includes(form.mode)),
    );
    form.provider = available?.id || "";
  }
});
const templates = computed(() =>
  data.value.templates.filter((t) => !t.archived && t.mode === form.mode),
);
const flows = computed(() =>
  data.value.workflows.filter(
    (w) =>
      !w.archived &&
      w.status === "published" &&
      w.domain === "creative" &&
      w.mode === form.mode,
  ),
);
const template = computed(() =>
  data.value.templates.find((t) => t.id === form.template_id),
);
const chosenAssets = computed(() =>
  data.value.assets.filter((a) => form.asset_ids.includes(a.id)),
);
const previewImage = computed(() => {
  const selected = chosenAssets.value.find((a) => a.type === "image");
  return selected && service.value
    ? service.value.mediaURL(selected)
    : data.value.products.find((p) => p.id === form.product_id)?.image || "";
});
const promptTemplates = computed(() => {
  const w = data.value.workflows.find((w) => w.id === form.workflow_id);
  return (w?.nodes || [])
    .filter((n) => n.data.kind === "prompt")
    .map((n) => ({
      label: n.data.label,
      template: data.value.templates.find(
        (t) => t.id === (n.data.config?.template_id || form.template_id),
      ),
    }));
});
const prompt = computed(() => {
  try {
    return promptTemplates.value.length
      ? promptTemplates.value
          .map(
            (item) =>
              `${item.label}：${item.template ? compilePrompt(item.template, form) : "模板不可用，请重新配置。"}`,
          )
          .join("\n\n")
      : "此流程直接使用选定素材，不调用提示词节点。";
  } catch (e) {
    return e.message;
  }
});
function chooseProduct(id) {
  const product = data.value.products.find((p) => p.id === id);
  if (product) {
    form.product_id = id;
    form.product_name = product.name;
    form.facts = product.facts;
    form.confirmed_facts = false;
  }
}
function applySelection() {
  if (creativeSelection.product) {
    form.product_id = creativeSelection.product.id;
    form.product_name = creativeSelection.product.name;
    form.facts = creativeSelection.product.facts;
    customProduct.value = true;
  }
  form.mode = creativeSelection.mode;
  form.asset_ids = [...creativeSelection.assetIds];
  form.confirmed_facts = false;
  // 原无条件打开表单；从商品/素材/流程进入时直接编辑，普通入口展示创作首页。
  tab.value = creativeSelection.product || creativeSelection.assetIds.length || creativeSelection.workflowId ? "create" : "home";
  if (creativeSelection.workflowId)
    nextTick(() => {
      form.workflow_id = creativeSelection.workflowId;
    });
}
watch(() => creativeSelection.revision, applySelection, { immediate: true });
watch(
  () => form.mode,
  (mode) => {
    form.workflow_id = flows.value[0]?.id || "";
    form.template_id = templates.value[0]?.id || "";
    form.ratio = mode === "image" ? "1:1" : "9:16";
  },
);
watch(
  () => data.value.products,
  (products) => {
    if (!form.product_name && products.length) chooseProduct(products[0].id);
    if (
      !form.workflow_id ||
      !flows.value.some((w) => w.id === form.workflow_id)
    )
      form.workflow_id = flows.value[0]?.id || "";
    if (
      !form.template_id ||
      !templates.value.some((t) => t.id === form.template_id)
    )
      form.template_id = templates.value[0]?.id || "";
  },
);
watch(
  () => data.value.workflows,
  (rows) => {
    if (
      creativeSelection.workflowId &&
      rows.some((w) => w.id === creativeSelection.workflowId)
    )
      form.workflow_id = creativeSelection.workflowId;
  },
);
function preview() {
  if (
    !form.product_name.trim() ||
    !form.facts.trim() ||
    !form.workflow_id ||
    !template.value
  ) {
    error.value = "请填写商品名称、事实，并选择流程和模板。";
    return;
  }
  if (!form.confirmed_facts) {
    error.value = "请先确认商品事实。";
    return;
  }
  if (form.mode === "video" && !form.asset_ids.length) {
    error.value = "图片生视频需要先选择参考图片。";
    return;
  }
  if (form.mode === "slideshow" && form.asset_ids.length < 2) {
    error.value = "实拍拼接至少选择两张图片。";
    return;
  }
  error.value = "";
  previewOpen.value = true;
}
async function submit() {
  const result = await action(
    (s) =>
      s.startRun(form.workflow_id, {
        ...form,
        asset_ids: [...form.asset_ids],
        expected_workflow_version: data.value.workflows.find(
          (w) => w.id === form.workflow_id,
        )?.version,
        expected_template_versions: Object.fromEntries(
          promptTemplates.value
            .filter((x) => x.template)
            .map((x) => [x.template.id, x.template.version]),
        ),
        client_request_id: identifier("request"),
      }),
    // 原提示："演示任务已提交。"
    "创作任务已提交。",
  );
  if (result) {
    previewOpen.value = false;
    tab.value = "runs";
    await nextTick();
    runPanel.value?.open(result.id);
  }
}
const selectedScene = ref(CREATIVE_SCENES[0]);
function startScene(scene) {
  form.mode = scene.mode || "image";
  if (scene.style) form.style = scene.style;
  if (scene.background) form.background = scene.background;
  if (scene.motion) form.motion = scene.motion;
  selectedScene.value = scene.id ? scene : CREATIVE_SCENES.find(s => s.mode === form.mode) || CREATIVE_SCENES[0];
  form.confirmed_facts = false;
  tab.value = "create";
}
const currentMode = computed(() => MODES.find(m => m.value === form.mode)?.label || "开始创作");
// 原切换标签始终回顶，丢失模板／任务列表中的阅读位置：
// watch(tab, () => nextTick(() => document.querySelector(".shell__content")?.scrollTo({ top: 0 })));
const tabScrollPositions = new Map();
let tabScrollRevision = 0;
watch(tab, async (current, previous) => {
  const revision = ++tabScrollRevision;
  const epoch = appState.authEpoch;
  // 页面以 v-show 保留；后台状态变化不得滚动用户当前正在操作的其他模块。
  if (appState.view !== "creative") return;
  const workspace = document.querySelector(".shell__content");
  if (!workspace) return;
  tabScrollPositions.set(previous, workspace.scrollTop);
  await nextTick();
  if (revision !== tabScrollRevision || epoch !== appState.authEpoch || appState.view !== "creative" || tab.value !== current || !workspace.isConnected) return;
  workspace.scrollTo({ top: tabScrollPositions.get(current) ?? 0, behavior: "instant" });
});
watch(() => appState.authEpoch, () => { tabScrollRevision++; tabScrollPositions.clear(); });
defineExpose({ refresh });
</script>
<!-- 原创作界面：窄表单与碎片预览，保留以便查阅旧布局。
<template>
  <div class="creative-page">
    <div class="creative-toolbar">
      <p>从商品信息到图片、视频，成品统一进入素材库。</p>
      <div class="creative-actions">
        <span
          v-if="CREATIVE_SOURCE === 'mock' || data.source === 'demo'"
          class="creative-mode"
          >演示生成</span
        ><AppButton variant="outline" size="sm" @click="openWorkflow()"
          ><Icon name="workflow" :size="15" />编排工作流</AppButton
        >
      </div>
    </div>
    <div class="creative-tabs" role="tablist" aria-label="创作功能">
      <button
        v-for="item in [
          { id: 'create', label: '开始创作' },
          { id: 'templates', label: '提示词模板' },
          { id: 'runs', label: '创作任务' },
          { id: 'connections', label: '服务连接' },
        ]"
        :key="item.id"
        role="tab"
        :aria-selected="tab === item.id"
        @click="tab = item.id"
      >
        {{ item.label }}
      </button>
    </div>
    <p v-if="loading" class="creative-muted" role="status">正在读取创作资料…</p>
    <p v-if="error" role="alert" class="creative-error">
      {{ error }}
      <button class="creative-link" @click="refresh">重试读取</button>
    </p>
    <div v-if="tab === 'create'" class="creative-layout">
      <section class="creative-section">
        <header>
          <h2>创作设置</h2>
          <HelpTip
            label="演示生成"
            text="本机示例生成器不调用外部模型，不产生模型费用。接口模式的素材与任务保存在服务端；真实模型需要单独配置与本次发送确认。"
          />
        </header>
        <form class="creative-form" @submit.prevent="preview">
          <label class="creative-field"
            ><span>创作类型</span
            ><select aria-label="创作类型" v-model="form.mode">
              <option
                v-for="mode in MODES"
                :key="mode.value"
                :value="mode.value"
              >
                {{ mode.label }}
              </option>
            </select></label
          ><label class="creative-field"
            ><span>商品来源</span
            ><select
              :value="customProduct ? 'custom' : form.product_id"
              @change="
                customProduct = $event.target.value === 'custom';
                !customProduct && chooseProduct($event.target.value);
              "
            >
              <option v-for="p in data.products" :key="p.id" :value="p.id">
                {{ p.name }}{{ p.id.startsWith("demo-") ? " · 演示商品" : "" }}
              </option>
              <option value="custom">现有商品／手工填写</option>
            </select></label
          ><label class="creative-field"
            ><span>商品名称</span
            ><input
              v-model="form.product_name"
              required
              maxlength="256" /></label
          ><label class="creative-field"
            ><span
              >确认后的商品事实<HelpTip
                label="商品事实"
                text="填写已确认的外观、用途和卖点。没有参考图时，生成图片属于概念宣传，不能证明实际商品外观。" /></span
            ><textarea
              v-model="form.facts"
              required
              maxlength="2000"
              rows="3"
            ></textarea>
          </label>
          <div class="creative-fields">
            <label class="creative-field"
              ><span>视觉风格</span
              ><select aria-label="视觉风格" v-model="form.style">
                <option>自然简约</option>
                <option>生活实拍感</option>
                <option>品牌宣传</option>
                <option>温暖家居</option>
              </select></label
            ><label class="creative-field"
              ><span
                >输出比例<HelpTip
                  label="输出比例"
                  text="1:1 适合方形商品图；9:16 适合竖屏短片；16:9 适合横屏展示。真实模型接入后以模型能力为准。" /></span
              ><select aria-label="输出比例" v-model="form.ratio">
                <option v-for="ratio in FORMAT_OPTIONS" :key="ratio">
                  {{ ratio }}
                </option>
              </select></label
            >
          </div>
          <details class="creative-extra">
            <summary>镜头、背景与模板设置</summary>
            <label class="creative-field"
              ><span>场景背景</span
              ><input v-model="form.background" maxlength="160"
            /></label>
            <div v-if="form.mode !== 'image'" class="creative-fields">
              <label class="creative-field"
                ><span>目标时长（秒）</span
                ><input
                  v-model.number="form.duration"
                  type="number"
                  min="3"
                  max="30"
                  step="1" /></label
              ><label class="creative-field"
                ><span>镜头运动</span
                ><select aria-label="镜头运动" v-model="form.motion">
                  <option>镜头缓慢推进</option>
                  <option>固定镜头，轻微光影</option>
                  <option>沿可见角度横向移动</option>
                </select></label
              >
            </div>
            <label class="creative-field"
              ><span>提示词模板</span
              ><select aria-label="提示词模板" v-model="form.template_id">
                <option v-for="t in templates" :key="t.id" :value="t.id">
                  {{ t.name }} · v{{ t.version }}
                </option>
              </select></label
            ><label class="creative-field"
              ><span>默认／自定义流程</span
              ><select aria-label="默认／自定义流程" v-model="form.workflow_id">
                <option v-for="w in flows" :key="w.id" :value="w.id">
                  {{ w.name }} · v{{ w.version }}
                </option>
              </select></label
            >
          </details>
          <AppButton variant="outline" @click="picker = true"
            ><Icon name="apps" :size="16" />选择参考图片（{{
              form.asset_ids.length
            }}）</AppButton
          ><label class="creative-check"
            ><input
              v-model="form.confirmed_facts"
              type="checkbox"
              :disabled="loading || !form.facts.trim()"
            /><span>我已确认商品事实与参考素材的用途。</span></label
          >
          <details class="creative-advanced">
            <summary>模型与预算设置</summary>
            <label class="creative-field"
              ><span>生成服务</span
              ><select aria-label="生成服务" v-model="form.provider">
                <option
                  v-for="model in data.models"
                  :key="model.id"
                  :value="model.id"
                >
                  {{ model.name }}
                </option></select
              ><small v-if="!selectedModel?.configured"
                >尚未配置此服务，请查看“服务连接”。</small
              ></label
            ><label
              v-if="selectedModel?.source === 'api'"
              class="creative-check"
              ><input
                v-model="form.external_consent"
                type="checkbox"
              />同意将本次商品文字与选定图片发送到此模型，按配置估算费用，最终费用以平台账单为准。</label
            ><label class="creative-field"
              ><span>单次预算上限（元）</span
              ><input
                v-model.number="form.budget"
                type="number"
                min="0"
                max="1000"
                step="1" /></label
            ><label v-if="form.provider === 'demo'" class="creative-check"
              ><input
                v-model="form.simulate_failure"
                type="checkbox"
              />模拟模型失败，用于检查错误恢复</label
            >
          </details>
          <AppButton
            type="submit"
            variant="primary"
            :disabled="
              loading ||
              !form.confirmed_facts ||
              !form.workflow_id ||
              !selectedModel?.configured ||
              (selectedModel?.source === 'api' && !form.external_consent)
            "
            >查看提示词并生成</AppButton
          >
        </form>
      </section>
      <div class="creative-stage">
        <section class="creative-section">
          <header>
            <h2>创作预览</h2>
            <span class="creative-muted"
              >{{ template?.name }} · v{{ template?.version || 1 }}</span
            >
          </header>
          <div class="creative-stage__visual">
            <img
              v-if="previewImage"
              :src="previewImage"
              alt="当前选定商品或参考素材"
            />
            <div>
              <span class="creative-mode">商品示意</span>
              <h2>{{ form.product_name || "选择商品后开始" }}</h2>
              <p>填写商品信息，选好风格和镜头。生成前可以查看完整提示词。</p>
              <small>只有文字时用于概念宣传；展示真实商品需补充实拍。</small>
            </div>
          </div>
          <div v-if="chosenAssets.length" class="creative-selected">
            <article v-for="a in chosenAssets" :key="a.id">
              <AssetPreview :asset="a" :url="service?.mediaURL(a)" /><span>{{
                a.name
              }}</span>
            </article>
          </div>
          <h3 class="creative-prompt-heading">将使用的提示词</h3>
          <div class="creative-doc">{{ prompt }}</div>
          <p
            v-if="form.mode !== 'image' && form.provider === 'demo'"
            class="creative-inline-note"
          >
            演示短片为固定 8
            秒的自制示例，用于走通流程；真实模型接入后再按所选分镜生成。
          </p>
        </section>
        <section class="creative-section">
          <RunPanel
            ref="runPanel"
            domain="creative"
            compact
            @changed="refresh"
          />
        </section>
      </div>
    </div>
    <TemplateManager
      v-if="tab === 'templates'"
      :workspace="{ data, loading, busy, error, service, refresh, action }"
    />
    <ServiceConnections v-if="tab === 'connections'" :workspace="data" />
    <section v-if="tab === 'runs'" class="creative-section">
      <RunPanel ref="runPanel" domain="creative" @changed="refresh" />
    </section>
    <AssetPicker
      :open="picker"
      :assets="data.assets"
      :service="service"
      :selected="form.asset_ids"
      @close="picker = false"
      @select="form.asset_ids = $event"
    />
    <AppDialog
      :open="previewOpen"
      title="确认本次创作"
      description="确认提示词、商品事实及素材后提交。"
      width="690px"
      @close="previewOpen = false"
      ><div class="creative-doc">{{ prompt }}</div>
      <p v-if="error" class="creative-error" role="alert">{{ error }}</p>
      <p class="creative-muted">
        商品：{{ form.product_name }} · 参考图片 {{ form.asset_ids.length }} 张
        · {{ form.ratio }}。{{
          form.provider === "demo"
            ? "演示生成不产生模型费用。"
            : form.provider === "local"
              ? "使用实际选定图片，本机合成无模型费用。"
              : "将调用已配置模型，费用以平台账单为准。"
        }}结果需要再次确认后进入素材库。
      </p>
      <template #footer
        ><AppButton variant="outline" @click="previewOpen = false"
          >返回修改</AppButton
        ><AppButton variant="primary" :busy="busy" @click="submit"
          >提交创作任务</AppButton
        ></template
      ></AppDialog
    >
  </div>
</template>
-->
<!-- 2026-10-13 上一版创作模板（用户要求先注释保留）。
<template>
  <div class="creative-page creation-workspace">
    <div class="creative-toolbar">
      <p>让商品信息成为图片与视频。选择创作方式，确认素材，然后开始。</p>
      <div class="creative-actions">
        <span
          v-if="CREATIVE_SOURCE === 'mock' || data.source === 'demo'"
          class="creative-mode"
          >演示生成</span
        >
        <AppButton variant="outline" @click="openWorkflow()"
          ><Icon name="workflow" :size="18" />编排工作流</AppButton
        >
      </div>
    </div>
    <div class="creative-tabs" role="tablist" aria-label="创作功能">
      <button
        v-for="item in [
          { id: 'create', label: '开始创作' },
          { id: 'templates', label: '提示词模板' },
          { id: 'runs', label: '创作任务' },
          { id: 'connections', label: '服务连接' },
        ]"
        :key="item.id"
        role="tab"
        :aria-selected="tab === item.id"
        @click="tab = item.id"
      >
        {{ item.label }}
      </button>
    </div>
    <p v-if="loading" class="creative-muted" role="status">正在读取创作资料…</p>
    <p v-if="error" role="alert" class="creative-error">
      {{ error }}
      <button class="creative-link" @click="refresh">重试读取</button>
    </p>
    <template v-if="tab === 'create'">
      <div class="creation-modes" aria-label="选择创作方式">
        <button
          v-for="mode in MODES"
          :key="mode.value"
          :aria-pressed="form.mode === mode.value"
          @click="form.mode = mode.value"
        >
          <Icon
            :name="
              mode.value === 'image'
                ? 'spark'
                : mode.value === 'slideshow'
                  ? 'apps'
                  : 'play'
            "
            :size="26"
          />
          <span
            ><strong>{{ mode.label }}</strong
            ><small>{{
              {
                image: "从商品卖点开始构思",
                video: "让实拍素材动起来",
                promo: "策划完整的品牌表达",
                slideshow: "多张实拍，本机合成",
              }[mode.value]
            }}</small></span
          >
          <Icon name="chevronRight" :size="16" />
        </button>
      </div>
      <div class="creative-layout">
        <section class="creative-section creation-settings">
          <header>
            <h2>创作设置</h2>
            <HelpTip
              label="生成服务"
              text="演示生成使用本机示例；真实图片与视频模型需配置并确认本次外发。实拍拼接使用你选择的图片在本机合成。"
            />
          </header>
          <form class="creative-form" @submit.prevent="preview">
            <label class="sr-only"
              >创作类型<select aria-label="创作类型" v-model="form.mode">
                <option
                  v-for="mode in MODES"
                  :key="mode.value"
                  :value="mode.value"
                >
                  {{ mode.label }}
                </option>
              </select></label
            >
            <div class="creative-fields creation-product-fields">
              <label class="creative-field"
                ><span>商品来源</span
                ><select
                  :value="customProduct ? 'custom' : form.product_id"
                  @change="
                    customProduct = $event.target.value === 'custom';
                    !customProduct && chooseProduct($event.target.value);
                  "
                >
                  <option v-for="p in data.products" :key="p.id" :value="p.id">
                    {{ p.name
                    }}{{ p.id.startsWith("demo-") ? " · 演示商品" : "" }}
                  </option>
                  <option value="custom">现有商品／手工填写</option>
                </select></label
              >
              <label class="creative-field"
                ><span>商品名称</span
                ><input
                  v-model="form.product_name"
                  required
                  maxlength="256"
                  placeholder="填写商品名称"
              /></label>
            </div>
            <label class="creative-field"
              ><span
                >商品信息与卖点<HelpTip
                  label="商品事实"
                  text="填写已确认的外观、用途和卖点。没有参考图时，生成图片属于概念宣传，不能证明实际商品外观。" /></span
              ><textarea
                v-model="form.facts"
                required
                maxlength="2000"
                rows="3"
                placeholder="描述商品的外观、用途，以及已经确认的卖点。"
              ></textarea>
            </label>
            <button
              type="button"
              class="creation-reference"
              :aria-label="'选择参考图片（' + form.asset_ids.length + '）'"
              @click="picker = true"
            >
              <Icon name="import" :size="24" /><span
                ><strong>{{
                  form.asset_ids.length
                    ? "已选 " + form.asset_ids.length + " 张参考图片"
                    : "添加参考图片"
                }}</strong
                ><small>从素材库选择 · 实拍素材用于保持商品特征</small></span
              ><Icon name="plus" :size="20" />
            </button>
            <div class="creative-fields">
              <label class="creative-field"
                ><span>视觉风格</span
                ><select aria-label="视觉风格" v-model="form.style">
                  <option>自然简约</option>
                  <option>生活实拍感</option>
                  <option>品牌宣传</option>
                  <option>温暖家居</option>
                </select></label
              >
              <label class="creative-field"
                ><span
                  >输出比例<HelpTip
                    label="输出比例"
                    text="1:1 适合方形商品图；9:16 适合竖屏短片；16:9 适合横屏展示。真实模型接入后以模型能力为准。" /></span
                ><select aria-label="输出比例" v-model="form.ratio">
                  <option v-for="ratio in FORMAT_OPTIONS" :key="ratio">
                    {{ ratio }}
                  </option>
                </select></label
              >
            </div>
            <details class="creative-extra creation-disclosure">
              <summary>镜头、背景与模板设置</summary>
              <label class="creative-field"
                ><span>场景背景</span
                ><input v-model="form.background" maxlength="160"
              /></label>
              <div v-if="form.mode !== 'image'" class="creative-fields">
                <label class="creative-field"
                  ><span>目标时长（秒）</span
                  ><input
                    v-model.number="form.duration"
                    type="number"
                    min="3"
                    max="30"
                    step="1"
                /></label>
                <label class="creative-field"
                  ><span>镜头运动</span
                  ><select aria-label="镜头运动" v-model="form.motion">
                    <option>镜头缓慢推进</option>
                    <option>固定镜头，轻微光影</option>
                    <option>沿可见角度横向移动</option>
                  </select></label
                >
              </div>
              <label class="creative-field"
                ><span>提示词模板</span
                ><select aria-label="提示词模板" v-model="form.template_id">
                  <option v-for="t in templates" :key="t.id" :value="t.id">
                    {{ t.name }} · v{{ t.version }}
                  </option>
                </select></label
              >
              <label class="creative-field"
                ><span>默认／自定义流程</span
                ><select
                  aria-label="默认／自定义流程"
                  v-model="form.workflow_id"
                >
                  <option v-for="w in flows" :key="w.id" :value="w.id">
                    {{ w.name }} · v{{ w.version }}
                  </option>
                </select></label
              >
            </details>
            <details class="creative-advanced creation-disclosure">
              <summary>
                模型与预算设置<span>{{
                  selectedModel?.name || "请选择服务"
                }}</span>
              </summary>
              <label class="creative-field"
                ><span>生成服务</span
                ><select aria-label="生成服务" v-model="form.provider">
                  <option
                    v-for="model in data.models"
                    :key="model.id"
                    :value="model.id"
                  >
                    {{ model.name }}
                  </option></select
                ><small v-if="!selectedModel?.configured"
                  >尚未配置此服务，请查看“服务连接”。</small
                ></label
              >
              <label
                v-if="selectedModel?.source === 'api'"
                class="creative-check"
                ><input v-model="form.external_consent" type="checkbox" /><span
                  >同意将本次商品文字与选定图片发送到此模型，按配置估算费用，最终费用以平台账单为准。</span
                ></label
              >
              <label class="creative-field"
                ><span>单次预算上限（元）</span
                ><input
                  v-model.number="form.budget"
                  type="number"
                  min="0"
                  max="1000"
                  step="1"
              /></label>
              <label v-if="form.provider === 'demo'" class="creative-check"
                ><input v-model="form.simulate_failure" type="checkbox" /><span
                  >模拟模型失败，用于检查错误恢复</span
                ></label
              >
            </details>
            <label class="creative-check"
              ><input
                v-model="form.confirmed_facts"
                type="checkbox"
                :disabled="loading || !form.facts.trim()"
              /><span>我已确认商品事实与参考素材的用途。</span></label
            >
            <AppButton
              type="submit"
              variant="primary"
              block
              :disabled="
                loading ||
                !form.confirmed_facts ||
                !form.workflow_id ||
                !selectedModel?.configured ||
                (selectedModel?.source === 'api' && !form.external_consent)
              "
              ><Icon name="spark" :size="18" />查看提示词并生成</AppButton
            >
          </form>
        </section>
        <div class="creative-stage">
          <section class="creative-section creation-preview">
            <header>
              <h2>素材预览</h2>
              <span class="creative-muted"
                >{{ form.ratio }} · {{ form.style }}</span
              >
            </header>
            <div class="creation-canvas">
              <div
                v-if="previewImage"
                class="creation-artboard"
                :style="{ aspectRatio: form.ratio.replace(':', ' / ') }"
              >
                <img :src="previewImage" alt="当前选定商品或参考素材" />
              </div>
              <button v-else class="creation-empty" @click="picker = true">
                <Icon
                  :name="form.mode === 'image' ? 'spark' : 'play'"
                  :size="46"
                />
                <h3>从一件商品，开始你的创作</h3>
                <p>
                  添加参考图片，或填写商品信息<br />生成前可确认完整提示词。
                </p>
                <span>选择参考素材 <Icon name="plus" :size="16" /></span>
              </button>
              <div class="creation-canvas__label">
                <span>{{ form.product_name || "未选择商品" }}</span
                ><small>输入素材 · 尚未生成</small>
              </div>
            </div>
            <div v-if="chosenAssets.length" class="creative-selected">
              <button
                v-for="a in chosenAssets"
                :key="a.id"
                @click="picker = true"
              >
                <AssetPreview :asset="a" :url="service?.mediaURL(a)" /><span>{{
                  a.name
                }}</span>
              </button>
            </div>
            <details class="creation-prompt">
              <summary>
                将使用的提示词
                <span
                  >{{ template?.name }} · v{{ template?.version || 1 }}</span
                >
              </summary>
              <div class="creative-doc">{{ prompt }}</div>
            </details>
            <p class="creative-inline-note">
              {{
                form.mode === "slideshow"
                  ? "使用至少两张实拍图片在本机合成视频。"
                  : form.provider === "demo"
                    ? "当前为演示生成，成品需要确认后保存到素材库。"
                    : "文字创作可用于概念宣传；真实商品展示请补充实拍参考。"
              }}
            </p>
          </section>
          <section class="creative-section creation-recent">
            <RunPanel
              ref="runPanel"
              domain="creative"
              compact
              @changed="refresh"
            />
          </section>
        </div>
      </div>
    </template>
    <TemplateManager
      v-if="tab === 'templates'"
      :workspace="{ data, loading, busy, error, service, refresh, action }"
    />
    <ServiceConnections v-if="tab === 'connections'" :workspace="data" />
    <RunPanel
      v-if="tab === 'runs'"
      ref="runPanel"
      domain="creative"
      @changed="refresh"
    />
    <AssetPicker
      :open="picker"
      :assets="data.assets"
      :selected="form.asset_ids"
      :service="service"
      @close="picker = false"
      @select="form.asset_ids = $event"
    />
    <AppDialog
      :open="previewOpen"
      title="确认本次创作"
      description="确认提示词、商品事实及素材后提交。"
      width="690px"
      @close="previewOpen = false"
    >
      <div class="creative-doc">{{ prompt }}</div>
      <p v-if="error" class="creative-error" role="alert">{{ error }}</p>
      <p class="creative-muted">
        商品：{{ form.product_name }} · 参考图片 {{ form.asset_ids.length }} 张
        · {{ form.ratio }}。{{
          form.provider === "demo"
            ? "演示生成不产生模型费用。"
            : form.provider === "local"
              ? "使用实际选定图片，本机合成无模型费用。"
              : "将调用已配置模型，费用以平台账单为准。"
        }}结果需要再次确认后进入素材库。
      </p>
      <template #footer
        ><AppButton variant="outline" @click="previewOpen = false"
          >返回修改</AppButton
        ><AppButton variant="primary" :busy="busy" @click="submit"
          >提交创作任务</AppButton
        ></template
      >
    </AppDialog>
  </div>
</template>
-->
<template>
  <div class="creative-page creation-workspace" :class="{ 'is-editing': tab === 'create', 'is-home': tab === 'home' }">
    <header v-if="tab !== 'home'" class="creation-page-header"><div><button v-if="tab === 'create'" class="creative-back" @click="tab = 'home'"><Icon name="chevronLeft" :size="16" />创作首页</button><h1>{{ tab === 'create' ? currentMode : tab === 'templates' ? '提示词模板' : tab === 'runs' ? '创作任务' : '服务连接' }}</h1></div><div class="creative-actions"><span v-if="CREATIVE_SOURCE === 'mock' || data.source === 'demo'" class="creative-mode">演示生成</span><AppButton variant="outline" size="sm" @click="openWorkflow(form.workflow_id)"><Icon name="workflow" :size="16" />编排工作流</AppButton></div></header>
    <div class="creative-tabs" role="tablist" aria-label="创作功能">
      <button
        v-for="item in [
          { id: 'home', label: '创作首页' },
          { id: 'create', label: '开始创作' },
          { id: 'templates', label: '提示词模板' },
          { id: 'runs', label: '创作任务' },
          { id: 'connections', label: '服务连接' },
        ]"
        :key="item.id"
        role="tab"
        :aria-selected="tab === item.id"
        @click="tab = item.id"
      >
        {{ item.label }}
      </button>
    </div>
    <p v-if="loading" class="creative-muted" role="status">正在读取创作资料…</p>
    <p v-if="error" role="alert" class="creative-error">
      {{ error }}
      <button class="creative-link" @click="refresh">重试读取</button>
    </p>
    <CreativeWelcome v-if="tab === 'home'" :loading="loading" @start="startScene" />
    <template v-if="tab === 'create'">
      <div class="creation-mode-switch" aria-label="选择创作方式"><button v-for="mode in MODES" :key="mode.value" :aria-pressed="form.mode === mode.value" @click="form.mode = mode.value"><Icon :name="mode.value === 'image' ? 'spark' : mode.value === 'slideshow' ? 'apps' : 'play'" :size="17" />{{mode.label}}</button><span>选择素材 → 生成 → 确认保存</span></div>
      <div class="creative-layout">
        <section class="creative-section creation-settings">
          <header>
            <h2>创作设置</h2>
            <HelpTip
              label="生成服务"
              text="演示生成使用本机示例；真实图片与视频模型需配置并确认本次外发。实拍拼接使用你选择的图片在本机合成。"
            />
          </header>
          <form class="creative-form" @submit.prevent="preview">
            <div class="creation-settings__body">
            <label class="sr-only"
              >创作类型<select aria-label="创作类型" v-model="form.mode">
                <option
                  v-for="mode in MODES"
                  :key="mode.value"
                  :value="mode.value"
                >
                  {{ mode.label }}
                </option>
              </select></label
            >
            <div class="creative-fields creation-product-fields">
              <label class="creative-field"
                ><span>商品来源</span
                ><select
                  :value="customProduct ? 'custom' : form.product_id"
                  @change="
                    customProduct = $event.target.value === 'custom';
                    !customProduct && chooseProduct($event.target.value);
                  "
                >
                  <option v-for="p in data.products" :key="p.id" :value="p.id">
                    {{ p.name
                    }}{{ p.id.startsWith("demo-") ? " · 演示商品" : "" }}
                  </option>
                  <option value="custom">现有商品／手工填写</option>
                </select></label
              >
              <label class="creative-field"
                ><span>商品名称</span
                ><input
                  v-model="form.product_name"
                  required
                  maxlength="256"
                  placeholder="填写商品名称"
              /></label>
            </div>
            <label class="creative-field"
              ><span
                >商品信息与卖点<HelpTip
                  label="商品事实"
                  text="填写已确认的外观、用途和卖点。没有参考图时，生成图片属于概念宣传，不能证明实际商品外观。" /></span
              ><textarea
                v-model="form.facts"
                required
                maxlength="2000"
                rows="3"
                placeholder="描述商品的外观、用途，以及已经确认的卖点。"
              ></textarea>
            </label>
            <button
              type="button"
              class="creation-reference"
              :aria-label="'选择参考图片（' + form.asset_ids.length + '）'"
              @click="picker = true"
            >
              <Icon name="import" :size="24" /><span
                ><strong>{{
                  form.asset_ids.length
                    ? "已选 " + form.asset_ids.length + " 张参考图片"
                    : "添加参考图片"
                }}</strong
                ><small>从素材库选择 · 实拍素材用于保持商品特征</small></span
              ><Icon name="plus" :size="20" />
            </button>
            <div class="creative-fields">
              <label class="creative-field"
                ><span>视觉风格</span
                ><select aria-label="视觉风格" v-model="form.style">
                  <option>自然简约</option>
                  <option>生活实拍感</option>
                  <option>品牌宣传</option>
                  <option>温暖家居</option>
                </select></label
              >
              <label class="creative-field"
                ><span
                  >输出比例<HelpTip
                    label="输出比例"
                    text="1:1 适合方形商品图；9:16 适合竖屏短片；16:9 适合横屏展示。真实模型接入后以模型能力为准。" /></span
                ><select aria-label="输出比例" v-model="form.ratio">
                  <option v-for="ratio in FORMAT_OPTIONS" :key="ratio">
                    {{ ratio }}
                  </option>
                </select></label
              >
            </div>
            <details class="creative-extra creation-disclosure">
              <summary>镜头、背景与模板设置</summary>
              <label class="creative-field"
                ><span>场景背景</span
                ><input v-model="form.background" maxlength="160"
              /></label>
              <div v-if="form.mode !== 'image'" class="creative-fields">
                <label class="creative-field"
                  ><span>目标时长（秒）</span
                  ><input
                    v-model.number="form.duration"
                    type="number"
                    min="3"
                    max="30"
                    step="1"
                /></label>
                <label class="creative-field"
                  ><span>镜头运动</span
                  ><select aria-label="镜头运动" v-model="form.motion">
                    <option>镜头缓慢推进</option>
                    <option>固定镜头，轻微光影</option>
                    <option>沿可见角度横向移动</option>
                  </select></label
                >
              </div>
              <label class="creative-field"
                ><span>提示词模板</span
                ><select aria-label="提示词模板" v-model="form.template_id">
                  <option v-for="t in templates" :key="t.id" :value="t.id">
                    {{ t.name }} · v{{ t.version }}
                  </option>
                </select></label
              >
              <label class="creative-field"
                ><span>默认／自定义流程</span
                ><select
                  aria-label="默认／自定义流程"
                  v-model="form.workflow_id"
                >
                  <option v-for="w in flows" :key="w.id" :value="w.id">
                    {{ w.name }} · v{{ w.version }}
                  </option>
                </select></label
              >
            </details>
            <details class="creative-advanced creation-disclosure">
              <summary>
                模型与预算设置<span>{{
                  selectedModel?.name || "请选择服务"
                }}</span>
              </summary>
              <label class="creative-field"
                ><span>生成服务</span
                ><select aria-label="生成服务" v-model="form.provider">
                  <option
                    v-for="model in data.models"
                    :key="model.id"
                    :value="model.id"
                  >
                    {{ model.name }}
                  </option></select
                ><small v-if="!selectedModel?.configured"
                  >尚未配置此服务，请查看“服务连接”。</small
                ></label
              >
              <label
                v-if="selectedModel?.source === 'api'"
                class="creative-check"
                ><input v-model="form.external_consent" type="checkbox" /><span
                  >同意将本次商品文字与选定图片发送到此模型，按配置估算费用，最终费用以平台账单为准。</span
                ></label
              >
              <label class="creative-field"
                ><span>单次预算上限（元）</span
                ><input
                  v-model.number="form.budget"
                  type="number"
                  min="0"
                  max="1000"
                  step="1"
              /></label>
              <label v-if="form.provider === 'demo'" class="creative-check"
                ><input v-model="form.simulate_failure" type="checkbox" /><span
                  >模拟模型失败，用于检查错误恢复</span
                ></label
              >
            </details>
            </div><div class="creation-settings__footer">
            <label class="creative-check"
              ><input
                v-model="form.confirmed_facts"
                type="checkbox"
                :disabled="loading || !form.facts.trim()"
              /><span>我已确认商品事实与参考素材的用途。</span></label
            >
            <AppButton
              type="submit"
              variant="primary"
              block
              :disabled="
                loading ||
                !form.confirmed_facts ||
                !form.workflow_id ||
                !selectedModel?.configured ||
                (selectedModel?.source === 'api' && !form.external_consent)
              "
              ><Icon name="spark" :size="18" />查看提示词并生成</AppButton
            >
            </div>
          </form>
        </section>
        <div class="creative-stage">
          <section class="creative-section creation-preview">
            <header>
              <h2>{{ previewImage ? "当前输入素材" : "视觉参考" }}</h2>
              <span class="creative-muted"
                >{{ form.ratio }} · {{ form.style }}</span
              >
            </header>
            <div class="creation-canvas">
              <div
                v-if="previewImage"
                class="creation-artboard"
                :style="{ aspectRatio: form.ratio.replace(':', ' / ') }"
              >
                <img :src="previewImage" alt="当前选定商品或参考素材" />
              </div>
              <div v-else class="creation-example"><img :src="selectedScene.image" :alt="selectedScene.title + ' · 风格示例，非生成结果'" /><div><span>风格示例 · 非生成结果</span><strong>{{selectedScene.title}}</strong><button @click="picker = true"><Icon name="plus" :size="17" />选择自己的素材</button></div></div>
              <div class="creation-canvas__label">
                <span>{{ previewImage ? form.product_name || "未选择商品" : "场景风格参考" }}</span
                ><small>{{ previewImage ? "输入素材 · 尚未生成" : "应用场景参数后，以你的商品信息生成" }}</small>
              </div>
            </div>
            <div v-if="chosenAssets.length" class="creative-selected">
              <button
                v-for="a in chosenAssets"
                :key="a.id"
                @click="picker = true"
              >
                <AssetPreview :asset="a" :url="service?.mediaURL(a)" /><span>{{
                  a.name
                }}</span>
              </button>
            </div>
            <details class="creation-prompt">
              <summary>
                将使用的提示词
                <span
                  >{{ template?.name }} · v{{ template?.version || 1 }}</span
                >
              </summary>
              <div class="creative-doc">{{ prompt }}</div>
            </details>
            <p class="creative-inline-note">
              {{
                form.mode === "slideshow"
                  ? "使用至少两张实拍图片在本机合成视频。"
                  : form.provider === "demo"
                    ? "当前为演示生成，成品需要确认后保存到素材库。"
                    : "文字创作可用于概念宣传；真实商品展示请补充实拍参考。"
              }}
            </p>
          </section>

        </div>
      </div>
    </template>
    <TemplateManager
      v-if="tab === 'templates'"
      :workspace="{ data, loading, busy, error, service, refresh, action }"
    />
    <ServiceConnections v-if="tab === 'connections'" :workspace="data" />
    <RunPanel
      v-if="tab === 'runs'"
      ref="runPanel"
      domain="creative"
      @changed="refresh"
    />
    <AssetPicker
      :open="picker"
      :assets="data.assets"
      :selected="form.asset_ids"
      :service="service"
      @close="picker = false"
      @select="form.asset_ids = $event"
    />
    <AppDialog
      :open="previewOpen"
      title="确认本次创作"
      description="确认提示词、商品事实及素材后提交。"
      width="690px"
      @close="previewOpen = false"
    >
      <div class="creative-doc">{{ prompt }}</div>
      <p v-if="error" class="creative-error" role="alert">{{ error }}</p>
      <p class="creative-muted">
        商品：{{ form.product_name }} · 参考图片 {{ form.asset_ids.length }} 张
        · {{ form.ratio }}。{{
          form.provider === "demo"
            ? "演示生成不产生模型费用。"
            : form.provider === "local"
              ? "使用实际选定图片，本机合成无模型费用。"
              : "将调用已配置模型，费用以平台账单为准。"
        }}结果需要再次确认后进入素材库。
      </p>
      <template #footer
        ><AppButton variant="outline" @click="previewOpen = false"
          >返回修改</AppButton
        ><AppButton variant="primary" :busy="busy" @click="submit"
          >提交创作任务</AppButton
        ></template
      >
    </AppDialog>
  </div>
</template>
<style scoped>
/* 原局部样式，现由统一 atelier.css 管理。

.creative-layout {
  display: grid;
  grid-template-columns: 310px minmax(0, 1fr);
  gap: 18px;
  align-items: start;
}
.creative-stage {
  display: grid;
  gap: 18px;
  min-width: 0;
}
.creative-stage__visual {
  display: grid;
  grid-template-columns: minmax(120px, 42%) 1fr;
  gap: 26px;
  align-items: center;
  background: var(--surface-sunk);
  padding: 22px;
  border-radius: 6px;
  min-height: 260px;
}
.creative-stage__visual img {
  width: 100%;
  max-height: 240px;
  object-fit: contain;
  border-radius: 6px;
}
.creative-stage__visual h2 {
  font-size: 22px;
  line-height: 1.4;
  margin-top: 16px;
}
.creative-stage__visual p {
  color: var(--ink-muted);
  font-size: 12px;
  margin: 12px 0;
}
.creative-stage__visual small {
  display: block;
  color: var(--ink-muted);
  font-size: 11px;
  line-height: 1.7;
}
.creative-prompt-heading {
  margin: 22px 0 10px !important;
}
.creative-selected {
  display: flex;
  gap: 10px;
  margin-top: 16px;
  flex-wrap: wrap;
}
.creative-selected article {
  width: 110px;
  font-size: 10px;
  color: var(--ink-muted);
}
.creative-selected span {
  display: block;
  margin-top: 6px;
}
.creative-extra {
  display: grid;
  gap: 12px;
  font-size: 12px;
  color: var(--ink-muted);
}
.creative-extra summary {
  cursor: pointer;
  margin-bottom: 12px;
}
.creative-extra > .creative-field,
.creative-extra > .creative-fields {
  margin-bottom: 12px;
}
.creative-advanced {
  font-size: 12px;
  color: var(--ink-muted);
}
.creative-advanced summary {
  cursor: pointer;
}
.creative-advanced .creative-field {
  margin: 12px 0;
}
.creative-inline-note {
  margin-top: 12px;
}
@media (max-width: 1200px) {
  .creative-layout {
    grid-template-columns: 285px minmax(0, 1fr);
  }
  .creative-stage__visual {
    gap: 16px;
    padding: 16px;
  }
  .creative-stage__visual h2 {
    font-size: 18px;
  }
}
@media (max-width: 900px) {
  .creative-layout {
    grid-template-columns: 1fr;
  }
  .creative-stage__visual {
    min-height: 200px;
  }
}
@media (max-width: 500px) {
  .creative-stage__visual {
    grid-template-columns: 1fr;
  }
  .creative-stage__visual img {
    height: 180px;
  }
  .creative-stage__visual h2 {
    margin-top: 10px;
  }
}
*/
/* 新布局与公共设计变量见 styles/atelier.css。 */
</style>
