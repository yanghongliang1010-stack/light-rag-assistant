<script setup>
import DemoDataPanel from "../components/ui/DemoDataPanel.vue";
import { computed, reactive, ref, watch } from "vue";
import { useWorkspace } from "../components/creative/useWorkspace.js";
import {
  openCreative,
  creativeSelection,
} from "../state/creative-workspace.js";
import { CREATIVE_SOURCE } from "../services/creative/index.js";
import { ASSET_TYPES } from "../services/creative/contract.js";
import AppButton from "../components/ui/AppButton.vue";
import AppDialog from "../components/ui/AppDialog.vue";
import Icon from "../components/ui/DashboardIcon.vue";
import AssetPreview from "../components/creative/AssetPreview.vue";
const { data, loading, busy, error, service, refresh, action } = useWorkspace();
const query = ref(""),
  category = ref(""),
  type = ref(""),
  favorites = ref(false),
  archived = ref(false),
  selected = ref([]),
  page = ref(0),
  detail = ref(null),
  editing = ref(false),
  upload = ref(false),
  files = ref([]),
  network = ref(false),
  networkQuery = ref(""),
  candidates = ref([]),
  networkNotice = ref(""),
  newCategory = ref(""),
  batchCategory = ref("");
const deleteTarget = ref(null);
async function removeArchived() {
  const result = await action(
    (s) => s.deleteAsset(deleteTarget.value.id),
    "已彻底删除归档素材。",
  );
  if (result) deleteTarget.value = null;
}
const fields = reactive({
  category: "商品原图",
  rights: "我拥有此素材的使用权限，并确认可用于本项目创作。",
  product_id: "",
});
const form = reactive({
  name: "",
  category: "",
  tags: "",
  rights: "",
  product_id: "",
});
const items = computed(() =>
  data.value.assets.filter(
    (a) =>
      (!creativeSelection.assetProductId ||
        a.product_id === creativeSelection.assetProductId) &&
      Boolean(a.archived) === archived.value &&
      (!category.value || a.category === category.value) &&
      (!type.value || a.type === type.value) &&
      (!favorites.value || a.favorite) &&
      `${a.name} ${a.product_name || ""} ${(a.tags || []).join(" ")}`.includes(
        query.value,
      ),
  ),
);
const pageItems = computed(() =>
  items.value.slice(page.value * 9, page.value * 9 + 9),
);
watch([query, category, type, favorites, archived], () => {
  page.value = 0;
  selected.value = [];
});
watch(items, (rows) => {
  if (page.value * 9 >= rows.length)
    page.value = Math.max(0, Math.ceil(rows.length / 9) - 1);
});
function toggle(id) {
  selected.value = selected.value.includes(id)
    ? selected.value.filter((x) => x !== id)
    : [...selected.value, id];
}
function show(asset) {
  detail.value = asset;
  editing.value = false;
  Object.assign(form, {
    name: asset.name,
    category: asset.category,
    tags: (asset.tags || []).join("，"),
    rights: asset.rights || "",
    product_id: asset.product_id || "",
  });
}
async function save() {
  const product = data.value.products.find((p) => p.id === form.product_id);
  const result = await action(
    (s) =>
      s.updateAsset(detail.value.id, {
        ...form,
        tags: form.tags
          .split(/[,，]/)
          .map((x) => x.trim())
          .filter(Boolean),
        product_name: product?.name || "",
      }),
    "素材信息已保存。",
  );
  if (result !== null) {
    const current = data.value.assets.find((a) => a.id === detail.value.id);
    if (current) show(current);
  }
}
async function submitUpload() {
  const product = data.value.products.find((p) => p.id === fields.product_id);
  const result = await action(
    (s) =>
      s.uploadAssets(files.value, {
        ...fields,
        product_name: product?.name || "",
      }),
    // 原提示："素材已保存在此浏览器。"
    "素材已保存。",
  );
  if (result) {
    upload.value = false;
    files.value = [];
  }
}
async function batchMove() {
  const result = await action(async (s) => {
    for (const id of selected.value)
      await s.updateAsset(id, { category: batchCategory.value });
    return true;
  }, "所选素材已移动。");
  if (result) selected.value = [];
}
async function archiveSelection() {
  const result = await action(
    async (s) => {
      for (const id of selected.value)
        await s.archiveAsset(id, !archived.value);
      return true;
    },
    archived.value ? "所选素材已恢复。" : "所选素材已归档。",
  );
  if (result) selected.value = [];
}
async function findExternal() {
  const result = await action((s) => s.searchExternal(networkQuery.value), "");
  if (result) {
    candidates.value = result.items;
    networkNotice.value = result.notice;
  }
}
function download(asset) {
  const url = service.value.mediaURL(asset);
  const a = document.createElement("a");
  a.href = url;
  a.download =
    asset.name +
    (asset.blob?.type === "image/svg+xml"
      ? ".svg"
      : asset.mime === "video/mp4"
        ? ".mp4"
        : asset.type === "video"
          ? ".webm"
          : "");
  a.click();
}
function generateSelected() {
  const assets = data.value.assets.filter((a) => selected.value.includes(a.id));
  const p = data.value.products.find((p) => p.id === assets[0]?.product_id);
  openCreative(
    p || null,
    selected.value,
    selected.value.length > 1 ? "slideshow" : "video",
  );
}
defineExpose({ refresh });
</script>
<!-- 2026-10-13 原双侧栏素材模板，注释保留。
<template>
  <div class="creative-page">
    <div class="creative-toolbar">
      <p>商品原图、生成成品和品牌素材，在一处分类与复用。</p>
      <div class="creative-actions">
        <span
          v-if="CREATIVE_SOURCE === 'mock' || data.source === 'demo'"
          class="creative-mode"
          >本机素材 · 演示生成</span
        ><AppButton
          variant="outline"
          @click="
            network = true;
            findExternal();
          "
          ><Icon name="globe" :size="16" />查找外部素材</AppButton
        ><AppButton variant="primary" @click="upload = true"
          ><Icon name="import" :size="16" />上传素材</AppButton
        >
      </div>
    </div>
    <p v-if="error" role="alert" class="creative-error">
      {{ error }} <button class="creative-link" @click="refresh">重试</button>
    </p>
    <div class="asset-layout">
      <aside class="asset-categories">
        <h2>素材分类</h2>
        <button
          :aria-pressed="category === '' && !favorites && !archived"
          @click="
            category = '';
            favorites = false;
            archived = false;
          "
        >
          全部素材<span>{{
            data.assets.filter((a) => !a.archived).length
          }}</span></button
        ><button
          :aria-pressed="favorites"
          @click="
            favorites = !favorites;
            archived = false;
          "
        >
          我的收藏</button
        ><button
          v-for="name in data.categories"
          :key="name"
          :aria-pressed="category === name"
          @click="
            category = name;
            favorites = false;
            archived = false;
          "
        >
          {{ name
          }}<span>{{
            data.assets.filter((a) => a.category === name && !a.archived).length
          }}</span></button
        ><button
          :aria-pressed="archived"
          @click="
            archived = !archived;
            category = '';
            favorites = false;
          "
        >
          已归档
        </button>
        <form
          @submit.prevent="
            action((s) => s.addCategory(newCategory)).then(
              () => (newCategory = ''),
            )
          "
        >
          <label class="creative-field"
            ><span>新增分类</span
            ><input
              v-model="newCategory"
              maxlength="40"
              required
              placeholder="例如：夏季活动" /></label
          ><AppButton
            type="submit"
            size="sm"
            :disabled="!newCategory.trim() || busy"
            >添加分类</AppButton
          >
        </form>
        <button
          v-if="category && !data.assets.some((a) => a.category === category)"
          class="creative-link"
          @click="
            action((s) => s.removeCategory(category), '分类已移除。').then(
              () => (category = ''),
            )
          "
        >
          删除空分类
        </button>
      </aside>
      <section class="asset-content">
        <div v-if="creativeSelection.assetProductId" class="creative-toolbar">
          <p>商品：{{ creativeSelection.assetProductName }}</p>
          <AppButton
            variant="ghost"
            size="sm"
            @click="
              creativeSelection.assetProductId = '';
              creativeSelection.assetProductName = '';
            "
            >清除商品筛选</AppButton
          >
        </div>
        <div class="creative-filters">
          <label class="creative-search"
            ><span class="sr-only">搜索素材</span
            ><Icon name="search" :size="17" /><input
              v-model="query"
              placeholder="搜索名称、商品或标签" /></label
          ><select v-model="type" aria-label="素材类型">
            <option value="">所有类型</option>
            <option v-for="(label, key) in ASSET_TYPES" :key="key" :value="key">
              {{ label }}
            </option></select
          ><AppButton variant="ghost" size="sm" @click="refresh"
            >刷新</AppButton
          >
        </div>
        <div v-if="selected.length" class="asset-batch">
          <span>已选 {{ selected.length }} 项</span
          ><select v-model="batchCategory" aria-label="批量移动到分类">
            <option value="">移动到分类</option>
            <option v-for="name in data.categories" :key="name">
              {{ name }}
            </option></select
          ><AppButton
            size="sm"
            :disabled="!batchCategory || busy"
            @click="batchMove"
            >移动</AppButton
          ><AppButton size="sm" :disabled="busy" @click="archiveSelection">{{
            archived ? "恢复" : "归档"
          }}</AppButton
          ><AppButton
            v-if="
              !archived &&
              selected.every(
                (id) => data.assets.find((a) => a.id === id)?.type === 'image',
              )
            "
            size="sm"
            variant="primary"
            @click="generateSelected"
            >用于视频创作</AppButton
          ><AppButton size="sm" variant="ghost" @click="selected = []"
            >取消选择</AppButton
          >
        </div>
        <p v-if="loading" role="status" class="creative-muted">正在读取素材…</p>
        <div class="asset-grid">
          <article
            v-for="a in pageItems"
            :key="a.id"
            :class="{ 'is-selected': selected.includes(a.id) }"
          >
            <div class="asset-grid__image">
              <button
                class="asset-grid__open"
                :aria-label="'预览 ' + a.name"
                @click="show(a)"
              >
                <AssetPreview :asset="a" :url="service?.mediaURL(a)" /></button
              ><label class="asset-grid__select"
                ><input
                  type="checkbox"
                  :checked="selected.includes(a.id)"
                  :aria-label="'选中 ' + a.name"
                  @change="toggle(a.id)"
              /></label>
            </div>
            <div class="asset-grid__meta">
              <button class="asset-grid__name" @click="show(a)">
                {{ a.name }}</button
              ><small
                >{{ a.category }} · {{ ASSET_TYPES[a.type]
                }}<span v-if="a.status === 'pending_review'">
                  · 待核对</span
                ></small
              >
              <div>
                <span>{{ a.product_name || "未关联商品" }}</span
                ><button
                  :aria-label="(a.favorite ? '取消收藏 ' : '收藏 ') + a.name"
                  :aria-pressed="a.favorite"
                  @click="
                    action(
                      (s) => s.updateAsset(a.id, { favorite: !a.favorite }),
                      a.favorite ? '已取消收藏。' : '已收藏。',
                    )
                  "
                >
                  <Icon
                    name="spark"
                    :size="16"
                    :weight="a.favorite ? 'fill' : 'regular'"
                  />
                </button>
              </div>
            </div>
          </article>
        </div>
        <p v-if="!items.length && !loading" class="creative-empty">
          没有符合条件的素材。上传文件，或调整搜索与分类。
        </p>
        <div v-if="items.length" class="creative-paging">
          <span
            >{{ items.length }} 项 · 第 {{ page + 1 }} /
            {{ Math.ceil(items.length / 9) }} 页</span
          >
          <div class="creative-actions">
            <AppButton size="sm" :disabled="page === 0" @click="page--"
              >上一页</AppButton
            ><AppButton
              size="sm"
              :disabled="(page + 1) * 9 >= items.length"
              @click="page++"
              >下一页</AppButton
            >
          </div>
        </div>
        <p class="asset-storage-note">
          〈!-- 原说明：首版素材保存在此设备的浏览器中；清除站点数据会删除记录和上传文件。需要跨设备共享时接入服务端存储。 --〉
          {{
            CREATIVE_SOURCE === "mock"
              ? "体验模式：素材仅保存在当前浏览器。"
              : "素材保存在当前工作区；上传文件与确认后的生成成品可分类、收藏和复用。"
          }}
        </p>
      </section>
    </div>
    <AppDialog
      :open="Boolean(detail)"
      title="素材详情"
      :description="detail?.name || ''"
      width="780px"
      @close="detail = null"
      ><template v-if="detail"
        ><AssetPreview
          :asset="detail"
          :url="service?.mediaURL(detail)"
          controls
        />
        <form
          v-if="editing"
          id="asset-edit"
          class="creative-form"
          @submit.prevent="save"
        >
          <label class="creative-field"
            ><span>素材名称</span
            ><input v-model="form.name" required maxlength="120"
          /></label>
          <div class="creative-fields">
            <label class="creative-field"
              ><span>分类</span
              ><select v-model="form.category">
                <option v-for="name in data.categories" :key="name">
                  {{ name }}
                </option>
              </select></label
            ><label class="creative-field"
              ><span>关联演示商品</span
              ><select v-model="form.product_id">
                <option value="">不关联</option>
                <option v-for="p in data.products" :key="p.id" :value="p.id">
                  {{ p.name }}
                </option>
              </select></label
            >
          </div>
          <label class="creative-field"
            ><span>标签（逗号分隔）</span
            ><input v-model="form.tags" maxlength="300" /></label
          ><label class="creative-field"
            ><span>来源与使用权限</span
            ><textarea
              v-model="form.rights"
              required
              maxlength="500"
              rows="2"
            ></textarea>
          </label>
        </form>
        <div v-else class="asset-detail-meta">
          <p><strong>来源</strong>{{ detail.source_label }}</p>
          <p><strong>用途</strong>{{ detail.rights }}</p>
          <p>
            <strong>分类／版本</strong>{{ detail.category }} · v{{
              detail.version
            }}
          </p>
          <p><strong>商品</strong>{{ detail.product_name || "未关联商品" }}</p>
          <p v-if="detail.run_id">
            <strong>生成链路</strong>工作流 v{{ detail.workflow_version }} ·
            模板 v{{ detail.template_version || "—" }}
          </p>
        </div></template
      ><template #footer
        ><AppButton
          v-if="editing"
          type="submit"
          form="asset-edit"
          variant="primary"
          :busy="busy"
          >保存信息</AppButton
        ><AppButton v-else @click="editing = true">编辑信息</AppButton
        ><AppButton @click="download(detail)">下载素材</AppButton
        ><AppButton
          v-if="
            detail?.type === 'image' &&
            !detail?.archived &&
            detail?.status === 'ready'
          "
          variant="primary"
          @click="
            openCreative(
              data.products.find((p) => p.id === detail.product_id) || null,
              [detail.id],
              'video',
            )
          "
          >用此图创作视频</AppButton
        ><AppButton
          variant="ghost"
          @click="
            action(
              (s) => s.archiveAsset(detail.id, !detail.archived),
              detail.archived ? '已恢复。' : '已归档。',
            ).then(() => (detail = null))
          "
          >{{ detail?.archived ? "恢复素材" : "归档素材" }}</AppButton
        ><AppButton
          v-if="detail?.archived"
          variant="danger"
          @click="deleteTarget = { id: detail.id, name: detail.name }"
          >彻底删除</AppButton
        ></template
      ></AppDialog
    >
    <AppDialog
      :open="Boolean(deleteTarget)"
      title="彻底删除归档素材"
      :description="deleteTarget?.name || ''"
      @close="deleteTarget = null"
      ><p class="creative-muted">
        删除后无法恢复。仍被商品、任务或演示计划引用的素材会被拦截，保留历史记录。
      </p>
      <p v-if="error" class="creative-error" role="alert">{{ error }}</p>
      <template #footer
        ><AppButton @click="deleteTarget = null">保留素材</AppButton
        ><AppButton variant="danger" :busy="busy" @click="removeArchived"
          >确认彻底删除</AppButton
        ></template
      ></AppDialog
    >
    <AppDialog
      :open="upload"
      title="上传素材"
      :description="
        '每次最多 12 个文件，每个不超过 25 MB。' +
        (CREATIVE_SOURCE === 'mock'
          ? '体验模式保存于当前浏览器。'
          : '保存后可在工作区复用。')
      "
      width="600px"
      @close="upload = false"
      ><form
        id="asset-upload"
        class="creative-form"
        @submit.prevent="submitUpload"
      >
        <label class="asset-drop"
          ><Icon name="import" :size="30" /><strong>选择图片、视频或音频</strong
          ><span>PNG、JPG、WebP、GIF、MP4、WebM、MP3、WAV、OGG</span
          ><input
            type="file"
            multiple
            accept="image/png,image/jpeg,image/webp,image/gif,video/mp4,video/webm,audio/mpeg,audio/wav,audio/ogg"
            aria-label="选择素材文件"
            @change="files = [...$event.target.files]"
        /></label>
        <p class="creative-muted">
          {{
            files.length
              ? "已选择 " +
                files.length +
                " 个文件：" +
                files.map((f) => f.name).join("、")
              : "还未选择文件"
          }}
        </p>
        <div class="creative-fields">
          <label class="creative-field"
            ><span>素材分类</span
            ><select v-model="fields.category">
              <option v-for="name in data.categories" :key="name">
                {{ name }}
              </option>
            </select></label
          ><label class="creative-field"
            ><span>关联商品</span
            ><select v-model="fields.product_id">
              <option value="">暂不关联</option>
              <option v-for="p in data.products" :key="p.id" :value="p.id">
                {{ p.name }}
              </option>
            </select></label
          >
        </div>
        <label class="creative-field"
          ><span>使用权限说明</span
          ><textarea
            v-model="fields.rights"
            required
            maxlength="500"
            rows="2"
          ></textarea>
        </label>
        <p v-if="error" class="creative-error" role="alert">{{ error }}</p>
      </form>
      <template #footer
        ><AppButton @click="upload = false">取消</AppButton
        ><AppButton
          type="submit"
          form="asset-upload"
          variant="primary"
          :busy="busy"
          :disabled="!files.length || !fields.rights.trim()"
          >保存到素材库</AppButton
        ></template
      ></AppDialog
    >
    <AppDialog
      :open="network"
      title="外部素材候选"
      description="首版只搜索自制公开示例。网络服务的接入位置已预留。"
      width="720px"
      @close="network = false"
      ><form class="creative-search" @submit.prevent="findExternal">
        <span>关键词</span
        ><input
          v-model="networkQuery"
          placeholder="例如：商品、背景、保温杯"
        /><AppButton type="submit" :busy="busy">查找</AppButton>
      </form>
      <p class="creative-muted">{{ networkNotice }}</p>
      <div class="creative-picker">
        <article v-for="a in candidates" :key="a.id">
          <AssetPreview :asset="a" :url="a.url" />
          <p>{{ a.name }}</p>
          <a
            v-if="a.source_url"
            :href="a.source_url"
            target="_blank"
            rel="noopener noreferrer"
            class="creative-link"
            >查看来源与许可</a
          >
          <AppButton
            v-else
            size="sm"
            @click="action((s) => s.importExternal(a), '示例候选已保存。')"
            >加入素材库</AppButton
          >
        </article>
      </div>
      <p v-if="!candidates.length" class="creative-empty">
        没有匹配的示例素材。
      </p>
      <a
        href="https://www.pexels.com/"
        target="_blank"
        rel="noopener noreferrer"
        class="creative-link"
        >打开 Pexels 查询网络素材</a
      ></AppDialog
    >
  </div>
</template>
-->
<template>
  <div class="creative-page">
    <div class="creative-toolbar">
      <p>商品原图、生成成品和品牌素材，在一处分类与复用。</p>
      <div class="creative-actions">
        <span
          v-if="CREATIVE_SOURCE === 'mock' || data.source === 'demo'"
          class="creative-mode"
          >本机素材 · 演示生成</span
        ><AppButton
          variant="outline"
          @click="
            network = true;
            findExternal();
          "
          ><Icon name="globe" :size="16" />查找外部素材</AppButton
        ><AppButton variant="primary" @click="upload = true"
          ><Icon name="import" :size="16" />上传素材</AppButton
        >
      </div>
    </div>
    <p v-if="error" role="alert" class="creative-error">
      {{ error }} <button class="creative-link" @click="refresh">重试</button>
    </p>
    <div class="asset-layout">
      <aside class="asset-categories">
        <h2 class="sr-only">素材分类</h2>
        <button
          :aria-pressed="category === '' && !favorites && !archived"
          @click="
            category = '';
            favorites = false;
            archived = false;
          "
        >
          全部素材<span>{{
            data.assets.filter((a) => !a.archived).length
          }}</span></button
        ><button
          :aria-pressed="favorites"
          @click="
            favorites = !favorites;
            archived = false;
          "
        >
          我的收藏</button
        ><button
          v-for="name in data.categories"
          :key="name"
          :aria-pressed="category === name"
          @click="
            category = name;
            favorites = false;
            archived = false;
          "
        >
          {{ name
          }}<span>{{
            data.assets.filter((a) => a.category === name && !a.archived).length
          }}</span></button
        ><button
          :aria-pressed="archived"
          @click="
            archived = !archived;
            category = '';
            favorites = false;
          "
        >
          已归档
        </button>
        <details class="asset-category-create"><summary><Icon name="plus" :size="15" />新建分类</summary>        <form
          @submit.prevent="
            action((s) => s.addCategory(newCategory)).then(
              () => (newCategory = ''),
            )
          "
        >
          <label class="creative-field"
            ><span>新增分类</span
            ><input
              v-model="newCategory"
              maxlength="40"
              required
              placeholder="例如：夏季活动" /></label
          ><AppButton
            type="submit"
            size="sm"
            :disabled="!newCategory.trim() || busy"
            >添加分类</AppButton
          >
        </form></details>
        <button
          v-if="category && !data.assets.some((a) => a.category === category)"
          class="creative-link"
          @click="
            action((s) => s.removeCategory(category), '分类已移除。').then(
              () => (category = ''),
            )
          "
        >
          删除空分类
        </button>
      </aside>
      <section class="asset-content">
        <div v-if="creativeSelection.assetProductId" class="creative-toolbar">
          <p>商品：{{ creativeSelection.assetProductName }}</p>
          <AppButton
            variant="ghost"
            size="sm"
            @click="
              creativeSelection.assetProductId = '';
              creativeSelection.assetProductName = '';
            "
            >清除商品筛选</AppButton
          >
        </div>
        <header class="asset-results-heading"><h2>{{ favorites ? "我的收藏" : archived ? "已归档" : category || "全部素材" }}<span>{{items.length}}</span></h2><span>点击预览，勾选后批量整理</span></header>
        <div class="creative-filters">
          <label class="creative-search"
            ><span class="sr-only">搜索素材</span
            ><Icon name="search" :size="17" /><input
              v-model="query"
              placeholder="搜索名称、商品或标签" /></label
          ><select v-model="type" aria-label="素材类型">
            <option value="">所有类型</option>
            <option v-for="(label, key) in ASSET_TYPES" :key="key" :value="key">
              {{ label }}
            </option></select
          ><AppButton variant="ghost" size="sm" @click="refresh"
            >刷新</AppButton
          >
        </div>
        <div v-if="selected.length" class="asset-batch">
          <span>已选 {{ selected.length }} 项</span
          ><select v-model="batchCategory" aria-label="批量移动到分类">
            <option value="">移动到分类</option>
            <option v-for="name in data.categories" :key="name">
              {{ name }}
            </option></select
          ><AppButton
            size="sm"
            :disabled="!batchCategory || busy"
            @click="batchMove"
            >移动</AppButton
          ><AppButton size="sm" :disabled="busy" @click="archiveSelection">{{
            archived ? "恢复" : "归档"
          }}</AppButton
          ><AppButton
            v-if="
              !archived &&
              selected.every(
                (id) => data.assets.find((a) => a.id === id)?.type === 'image',
              )
            "
            size="sm"
            variant="primary"
            @click="generateSelected"
            >用于视频创作</AppButton
          ><AppButton size="sm" variant="ghost" @click="selected = []"
            >取消选择</AppButton
          >
        </div>
        <p v-if="loading" role="status" class="creative-muted">正在读取素材…</p>
        <div class="asset-grid">
          <article
            v-for="a in pageItems"
            :key="a.id"
            :class="{ 'is-selected': selected.includes(a.id) }"
          >
            <div class="asset-grid__image">
              <button
                class="asset-grid__open"
                :aria-label="'预览 ' + a.name"
                @click="show(a)"
              >
                <AssetPreview :asset="a" :url="service?.mediaURL(a)" /></button
              ><label class="asset-grid__select"
                ><input
                  type="checkbox"
                  :checked="selected.includes(a.id)"
                  :aria-label="'选中 ' + a.name"
                  @change="toggle(a.id)"
              /></label>
            </div>
            <div class="asset-grid__meta">
              <button class="asset-grid__name" @click="show(a)">
                {{ a.name }}</button
              ><small
                >{{ a.category }} · {{ ASSET_TYPES[a.type]
                }}<span v-if="a.status === 'pending_review'">
                  · 待核对</span
                ></small
              >
              <div>
                <span>{{ a.product_name || "未关联商品" }}</span
                ><button
                  :aria-label="(a.favorite ? '取消收藏 ' : '收藏 ') + a.name"
                  :aria-pressed="a.favorite"
                  @click="
                    action(
                      (s) => s.updateAsset(a.id, { favorite: !a.favorite }),
                      a.favorite ? '已取消收藏。' : '已收藏。',
                    )
                  "
                >
                  <Icon
                    name="spark"
                    :size="16"
                    :weight="a.favorite ? 'fill' : 'regular'"
                  />
                </button>
              </div>
            </div>
          </article>
        </div>
        <p v-if="!items.length && !loading" class="creative-empty">
          没有符合条件的素材。上传文件，或调整搜索与分类。
        </p>
        <DemoDataPanel v-if="!loading && !error && !data.assets.length" scope="assets" />
        <div v-if="items.length" class="creative-paging">
          <span
            >{{ items.length }} 项 · 第 {{ page + 1 }} /
            {{ Math.ceil(items.length / 9) }} 页</span
          >
          <div class="creative-actions">
            <AppButton size="sm" :disabled="page === 0" @click="page--"
              >上一页</AppButton
            ><AppButton
              size="sm"
              :disabled="(page + 1) * 9 >= items.length"
              @click="page++"
              >下一页</AppButton
            >
          </div>
        </div>
        <p class="asset-storage-note">
          <!-- 原说明：首版素材保存在此设备的浏览器中；清除站点数据会删除记录和上传文件。需要跨设备共享时接入服务端存储。 -->
          {{
            CREATIVE_SOURCE === "mock"
              ? "体验模式：素材仅保存在当前浏览器。"
              : "素材保存在当前工作区；上传文件与确认后的生成成品可分类、收藏和复用。"
          }}
        </p>
      </section>
    </div>
    <AppDialog
      :open="Boolean(detail)"
      title="素材详情"
      :description="detail?.name || ''"
      width="780px"
      @close="detail = null"
      ><template v-if="detail"
        ><AssetPreview
          :asset="detail"
          :url="service?.mediaURL(detail)"
          controls
        />
        <form
          v-if="editing"
          id="asset-edit"
          class="creative-form"
          @submit.prevent="save"
        >
          <label class="creative-field"
            ><span>素材名称</span
            ><input v-model="form.name" required maxlength="120"
          /></label>
          <div class="creative-fields">
            <label class="creative-field"
              ><span>分类</span
              ><select v-model="form.category">
                <option v-for="name in data.categories" :key="name">
                  {{ name }}
                </option>
              </select></label
            ><label class="creative-field"
              ><span>关联演示商品</span
              ><select v-model="form.product_id">
                <option value="">不关联</option>
                <option v-for="p in data.products" :key="p.id" :value="p.id">
                  {{ p.name }}
                </option>
              </select></label
            >
          </div>
          <label class="creative-field"
            ><span>标签（逗号分隔）</span
            ><input v-model="form.tags" maxlength="300" /></label
          ><label class="creative-field"
            ><span>来源与使用权限</span
            ><textarea
              v-model="form.rights"
              required
              maxlength="500"
              rows="2"
            ></textarea>
          </label>
        </form>
        <div v-else class="asset-detail-meta">
          <p><strong>来源</strong>{{ detail.source_label }}</p>
          <p><strong>用途</strong>{{ detail.rights }}</p>
          <p>
            <strong>分类／版本</strong>{{ detail.category }} · v{{
              detail.version
            }}
          </p>
          <p><strong>商品</strong>{{ detail.product_name || "未关联商品" }}</p>
          <p v-if="detail.run_id">
            <strong>生成链路</strong>工作流 v{{ detail.workflow_version }} ·
            模板 v{{ detail.template_version || "—" }}
          </p>
        </div></template
      ><template #footer
        ><AppButton
          v-if="editing"
          type="submit"
          form="asset-edit"
          variant="primary"
          :busy="busy"
          >保存信息</AppButton
        ><AppButton v-else @click="editing = true">编辑信息</AppButton
        ><AppButton @click="download(detail)">下载素材</AppButton
        ><AppButton
          v-if="
            detail?.type === 'image' &&
            !detail?.archived &&
            detail?.status === 'ready'
          "
          variant="primary"
          @click="
            openCreative(
              data.products.find((p) => p.id === detail.product_id) || null,
              [detail.id],
              'video',
            )
          "
          >用此图创作视频</AppButton
        ><AppButton
          variant="ghost"
          @click="
            action(
              (s) => s.archiveAsset(detail.id, !detail.archived),
              detail.archived ? '已恢复。' : '已归档。',
            ).then(() => (detail = null))
          "
          >{{ detail?.archived ? "恢复素材" : "归档素材" }}</AppButton
        ><AppButton
          v-if="detail?.archived"
          variant="danger"
          @click="deleteTarget = { id: detail.id, name: detail.name }"
          >彻底删除</AppButton
        ></template
      ></AppDialog
    >
    <AppDialog
      :open="Boolean(deleteTarget)"
      title="彻底删除归档素材"
      :description="deleteTarget?.name || ''"
      @close="deleteTarget = null"
      ><p class="creative-muted">
        删除后无法恢复。仍被商品、任务或演示计划引用的素材会被拦截，保留历史记录。
      </p>
      <p v-if="error" class="creative-error" role="alert">{{ error }}</p>
      <template #footer
        ><AppButton @click="deleteTarget = null">保留素材</AppButton
        ><AppButton variant="danger" :busy="busy" @click="removeArchived"
          >确认彻底删除</AppButton
        ></template
      ></AppDialog
    >
    <AppDialog
      :open="upload"
      title="上传素材"
      :description="
        '每次最多 12 个文件，每个不超过 25 MB。' +
        (CREATIVE_SOURCE === 'mock'
          ? '体验模式保存于当前浏览器。'
          : '保存后可在工作区复用。')
      "
      width="600px"
      @close="upload = false"
      ><form
        id="asset-upload"
        class="creative-form"
        @submit.prevent="submitUpload"
      >
        <label class="asset-drop"
          ><Icon name="import" :size="30" /><strong>选择图片、视频或音频</strong
          ><span>PNG、JPG、WebP、GIF、MP4、WebM、MP3、WAV、OGG</span
          ><input
            type="file"
            multiple
            accept="image/png,image/jpeg,image/webp,image/gif,video/mp4,video/webm,audio/mpeg,audio/wav,audio/ogg"
            aria-label="选择素材文件"
            @change="files = [...$event.target.files]"
        /></label>
        <p class="creative-muted">
          {{
            files.length
              ? "已选择 " +
                files.length +
                " 个文件：" +
                files.map((f) => f.name).join("、")
              : "还未选择文件"
          }}
        </p>
        <div class="creative-fields">
          <label class="creative-field"
            ><span>素材分类</span
            ><select v-model="fields.category">
              <option v-for="name in data.categories" :key="name">
                {{ name }}
              </option>
            </select></label
          ><label class="creative-field"
            ><span>关联商品</span
            ><select v-model="fields.product_id">
              <option value="">暂不关联</option>
              <option v-for="p in data.products" :key="p.id" :value="p.id">
                {{ p.name }}
              </option>
            </select></label
          >
        </div>
        <label class="creative-field"
          ><span>使用权限说明</span
          ><textarea
            v-model="fields.rights"
            required
            maxlength="500"
            rows="2"
          ></textarea>
        </label>
        <p v-if="error" class="creative-error" role="alert">{{ error }}</p>
      </form>
      <template #footer
        ><AppButton @click="upload = false">取消</AppButton
        ><AppButton
          type="submit"
          form="asset-upload"
          variant="primary"
          :busy="busy"
          :disabled="!files.length || !fields.rights.trim()"
          >保存到素材库</AppButton
        ></template
      ></AppDialog
    >
    <AppDialog
      :open="network"
      title="外部素材候选"
      description="首版只搜索自制公开示例。网络服务的接入位置已预留。"
      width="720px"
      @close="network = false"
      ><form class="creative-search" @submit.prevent="findExternal">
        <span>关键词</span
        ><input
          v-model="networkQuery"
          placeholder="例如：商品、背景、保温杯"
        /><AppButton type="submit" :busy="busy">查找</AppButton>
      </form>
      <p class="creative-muted">{{ networkNotice }}</p>
      <div class="creative-picker">
        <article v-for="a in candidates" :key="a.id">
          <AssetPreview :asset="a" :url="a.url" />
          <p>{{ a.name }}</p>
          <a
            v-if="a.source_url"
            :href="a.source_url"
            target="_blank"
            rel="noopener noreferrer"
            class="creative-link"
            >查看来源与许可</a
          >
          <AppButton
            v-else
            size="sm"
            @click="action((s) => s.importExternal(a), '示例候选已保存。')"
            >加入素材库</AppButton
          >
        </article>
      </div>
      <p v-if="!candidates.length" class="creative-empty">
        没有匹配的示例素材。
      </p>
      <a
        href="https://www.pexels.com/"
        target="_blank"
        rel="noopener noreferrer"
        class="creative-link"
        >打开 Pexels 查询网络素材</a
      ></AppDialog
    >
  </div>
</template>
<style scoped>
/* 原布局样式（已由统一样式替代）

.asset-layout {
  display: grid;
  grid-template-columns: 166px minmax(0, 1fr);
  gap: 22px;
}
.asset-categories {
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 12px;
}
.asset-categories h2 {
  font-size: 13px;
  margin: 3px 8px 12px;
}
.asset-categories > button {
  display: flex;
  justify-content: space-between;
  text-align: left;
  padding: 10px;
  border: 1px solid transparent;
  border-radius: 5px;
  color: var(--ink-muted);
}
.asset-categories > button[aria-pressed="true"] {
  background: var(--seal-wash);
  border-color: var(--seal-line);
  color: var(--seal-deep);
}
.asset-categories span {
  font-size: 10px;
}
.asset-categories form {
  display: grid;
  gap: 10px;
  margin-top: 22px;
  padding-top: 16px;
  border-top: 1px solid var(--line-soft);
}
.asset-content {
  min-width: 0;
}
.asset-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin-top: 18px;
}
.asset-grid > article {
  border: 1px solid var(--line);
  border-radius: 7px;
  overflow: hidden;
  background: var(--surface);
}
.asset-grid > article.is-selected {
  border-color: var(--seal);
}
.asset-grid__image {
  position: relative;
  padding: 8px;
}
.asset-grid__open {
  display: block;
  width: 100%;
  text-align: left;
}
.asset-grid__select {
  position: absolute;
  top: 17px;
  left: 17px;
  background: var(--surface);
  border-radius: 4px;
  padding: 3px;
  display: grid;
  place-items: center;
}
.asset-grid__select input {
  accent-color: var(--seal);
  width: 15px;
  height: 15px;
}
.asset-grid__meta {
  padding: 6px 12px 11px;
}
.asset-grid__name {
  font-size: 12px;
  text-align: left;
  line-height: 1.6;
  font-weight: 500;
}
.asset-grid__meta small {
  display: block;
  color: var(--ink-muted);
  font-size: 10px;
  margin-top: 7px;
}
.asset-grid__meta > div {
  display: flex;
  justify-content: space-between;
  align-items: center;
  color: var(--ink-muted);
  font-size: 10px;
  margin-top: 10px;
}
.asset-grid__meta button[aria-pressed="true"] {
  color: var(--seal-deep);
}
.asset-batch {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
  margin-top: 14px;
  padding: 10px;
  background: var(--seal-wash);
  border: 1px solid var(--seal-line);
  border-radius: 5px;
  font-size: 12px;
}
.asset-batch select {
  background: var(--surface);
  color: var(--ink);
  padding: 6px;
  max-width: 150px;
  border: 1px solid var(--line);
  border-radius: 4px;
}
.asset-storage-note {
  font-size: 11px;
  color: var(--ink-muted);
  margin-top: 20px;
}
.asset-detail-meta p {
  display: grid;
  grid-template-columns: 110px 1fr;
  gap: 12px;
  font-size: 12px;
  color: var(--ink-muted);
  margin: 8px 0;
}
.asset-detail-meta strong {
  font-weight: 400;
  color: var(--ink-soft);
}
.asset-drop {
  display: grid;
  gap: 10px;
  place-items: center;
  position: relative;
  min-height: 145px;
  border: 1px dashed var(--line-strong);
  border-radius: 6px;
  background: var(--surface-sunk);
  font-size: 12px;
  color: var(--ink-muted);
  padding: 16px;
  text-align: center;
}
.asset-drop input {
  max-width: 100%;
  font-size: 12px;
}
.asset-drop strong {
  color: var(--ink);
  font-weight: 500;
}
.asset-drop span {
  font-size: 11px;
}
@media (max-width: 1150px) {
  .asset-layout {
    grid-template-columns: 140px minmax(0, 1fr);
    gap: 16px;
  }
  .asset-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 760px) {
  .asset-layout {
    grid-template-columns: 1fr;
  }
  .asset-categories {
    display: flex;
    flex-direction: row;
    flex-wrap: wrap;
    gap: 4px;
  }
  .asset-categories h2 {
    flex-basis: 100%;
  }
  .asset-categories > button {
    padding: 7px 9px;
    gap: 8px;
  }
  .asset-categories form {
    display: flex;
    align-items: end;
    flex-basis: 100%;
    margin-top: 8px;
    padding-top: 10px;
  }
  .asset-categories .creative-field {
    flex: 1;
  }
  .asset-grid {
    gap: 10px;
  }
  .asset-grid__meta {
    padding: 6px 9px 10px;
  }
  .asset-detail-meta p {
    grid-template-columns: 90px 1fr;
  }
}
@media (max-width: 430px) {
  .asset-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .asset-grid__name {
    font-size: 11px;
  }
}

*/
/* 新布局见 styles/atelier.css。 */
</style>
