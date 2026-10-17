<script setup>
import { computed, reactive, ref } from "vue";
import { MODES } from "../../services/creative/contract.js";
import AppButton from "../ui/AppButton.vue";
import AppDialog from "../ui/AppDialog.vue";
import HelpTip from "./HelpTip.vue";
const props = defineProps({ workspace: { type: Object, required: true } });
const managerError = ref("");
const search = ref(""),
  showArchived = ref(false),
  editor = ref(false),
  duplicate = ref(false),
  page = ref(0),
  pluginQuery = ref("");
const data = computed(() => props.workspace.data),
  form = reactive({
    id: "",
    name: "",
    mode: "image",
    body: "",
    description: "",
    source: "个人模板",
    license: "自用原创",
  });
const history = reactive({ open: false, title: "", items: [] });
async function versions(row) {
  const list = await props.workspace.action(
    (s) => s.definitionVersions("template", row.id),
    "",
  );
  if (list) {
    history.items = list;
    history.title = row.name;
    history.open = true;
  }
}
const items = computed(() =>
  data.value.templates.filter(
    (t) =>
      Boolean(t.archived) === showArchived.value &&
      `${t.name} ${t.body}`.includes(search.value),
  ),
);
const plugins = computed(() =>
  data.value.plugins.filter((p) =>
    `${p.name} ${p.description}`
      .toLowerCase()
      .includes(pluginQuery.value.toLowerCase()),
  ),
);
function edit(row = null, clone = false) {
  duplicate.value = clone;
  Object.assign(
    form,
    row
      ? { ...row, name: clone ? row.name + " · 副本" : row.name }
      : {
          id: "",
          name: "",
          mode: "image",
          body: "商品：{{product}}。确认事实：{{facts}}。风格：{{style}}，比例：{{ratio}}。",
          description: "",
          source: "个人模板",
          license: "自用原创",
        },
  );
  editor.value = true;
}
async function save() {
  const row = await props.workspace.action(
    (s) => s.saveTemplate({ ...form }, { duplicate: duplicate.value }),
    "模板已保存，后续运行使用新版本。",
  );
  if (row) editor.value = false;
}
function exportTemplate(row) {
  const blob = new Blob(
    [JSON.stringify({ schema_version: "creative-v1", template: row }, null, 2)],
    { type: "application/json" },
  );
  const url = URL.createObjectURL(blob),
    a = document.createElement("a");
  a.href = url;
  a.download = "提示词模板.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
async function importTemplate(event) {
  const file = event.target.files?.[0];
  event.target.value = "";
  if (!file) return;
  try {
    if (file.size > 100000) throw new Error("模板文件不能超过 100 KB。");
    const body = JSON.parse(await file.text());
    if (body.schema_version !== "creative-v1" || !body.template)
      throw new Error("模板格式不符合 creative-v1 合同。");
    const t = body.template;
    edit(
      {
        id: "",
        name: t.name,
        mode: t.mode,
        body: t.body,
        description: String(t.description || "").slice(0, 500),
        source: "文件导入",
        license: String(t.license || "待确认").slice(0, 100),
      },
      true,
    );
  } catch (e) {
    managerError.value = e.message;
  }
}
</script>
<template>
  <div class="template-manager">
    <p v-if="managerError" class="creative-error" role="alert">
      {{ managerError }}
    </p>
    <section class="creative-section">
      <header>
        <h2>
          我的提示词模板<HelpTip
            label="模板变量"
            text="product=商品名称；facts=事实；style=风格；background=背景；motion=镜头；duration=时长；ratio=比例。运行固定模板版本，修改不会改写历史任务。"
          />
        </h2>
        <div class="creative-actions">
          <label class="creative-link"
            >导入模板<input
              type="file"
              accept=".json,application/json"
              class="sr-only"
              @change="importTemplate" /></label
          ><AppButton variant="primary" size="sm" @click="edit()"
            >新增模板</AppButton
          >
        </div>
      </header>
      <div class="creative-filters">
        <label class="creative-search"
          ><span>搜索</span
          ><input
            v-model="search"
            placeholder="名称或提示词"
            @input="page = 0" /></label
        ><label class="creative-check"
          ><input
            v-model="showArchived"
            type="checkbox"
            @change="page = 0"
          />查看已归档</label
        >
      </div>
      <div class="template-list">
        <article v-for="t in items.slice(page * 6, page * 6 + 6)" :key="t.id">
          <div>
            <h3>{{ t.name }}</h3>
            <small
              >{{ MODES.find((m) => m.value === t.mode)?.label || "创作" }} ·
              v{{ t.version }} · {{ t.source }}</small
            >
            <p>{{ t.body }}</p>
          </div>
          <div class="creative-actions">
            <AppButton variant="ghost" size="sm" @click="edit(t)"
              >编辑</AppButton
            ><AppButton variant="ghost" size="sm" @click="edit(t, true)"
              >复制</AppButton
            ><AppButton variant="ghost" size="sm" @click="versions(t)"
              >版本</AppButton
            ><AppButton variant="ghost" size="sm" @click="exportTemplate(t)"
              >导出</AppButton
            ><AppButton
              variant="ghost"
              size="sm"
              @click="
                workspace.action(
                  (s) => s.archiveTemplate(t.id, !t.archived),
                  t.archived ? '已恢复。' : '已归档，历史运行保留。',
                )
              "
              >{{ t.archived ? "恢复" : "归档" }}</AppButton
            >
          </div>
        </article>
      </div>
      <p v-if="!items.length" class="creative-empty">没有符合条件的模板。</p>
      <div v-if="items.length > 6" class="creative-paging">
        <span>第 {{ page + 1 }} 页 · {{ items.length }} 个模板</span>
        <div class="creative-actions">
          <AppButton size="sm" :disabled="page === 0" @click="page--"
            >上一页</AppButton
          ><AppButton
            size="sm"
            :disabled="(page + 1) * 6 >= items.length"
            @click="page++"
            >下一页</AppButton
          >
        </div>
      </div>
    </section>
    <section class="creative-section">
      <header>
        <h2>网上模板与插件候选</h2>
        <label class="creative-search"
          ><span class="sr-only">查找插件</span
          ><input v-model="pluginQuery" placeholder="搜索已核实的候选"
        /></label>
      </header>
      <p class="creative-inline-note">
        候选目录来自官方文档和插件市场。点击打开来源；使用前核实许可与依赖，不会自动安装或运行。
      </p>
      <div class="template-plugin-list">
        <article v-for="p in plugins" :key="p.name">
          <div>
            <h3>{{ p.name }}</h3>
            <small>{{ p.type }} · {{ p.publisher }}</small>
            <p>{{ p.description }}</p>
          </div>
          <a
            :href="p.url"
            target="_blank"
            rel="noopener noreferrer"
            class="creative-link"
            >查看来源</a
          >
        </article>
      </div>
      <p v-if="!plugins.length" class="creative-empty">
        目录内未匹配。可到官方插件市场继续查找。
      </p>
      <a
        href="https://marketplace.dify.ai/"
        target="_blank"
        rel="noopener noreferrer"
        class="creative-link"
        >打开 Dify 插件市场</a
      >
      <a
        :href="
          'https://github.com/search?type=repositories&amp;q=' +
          encodeURIComponent(pluginQuery || 'dify image video plugin')
        "
        target="_blank"
        rel="noopener noreferrer"
        class="creative-link"
        >到 GitHub 搜索开源插件</a
      >
    </section>
    <AppDialog
      :open="editor"
      :title="form.id && !duplicate ? '编辑模板' : '新增模板'"
      width="670px"
      @close="editor = false"
      ><form id="template-editor" class="creative-form" @submit.prevent="save">
        <p v-if="workspace.error" class="creative-error" role="alert">
          {{ workspace.error }}
        </p>
        <div class="creative-fields">
          <label class="creative-field"
            ><span>模板名称</span
            ><input v-model="form.name" required maxlength="80" /></label
          ><label class="creative-field"
            ><span>适用功能</span
            ><select v-model="form.mode">
              <option
                v-for="mode in MODES"
                :key="mode.value"
                :value="mode.value"
              >
                {{ mode.label }}
              </option>
            </select></label
          >
        </div>
        <label class="creative-field"
          ><span>提示词内容</span
          ><textarea
            v-model="form.body"
            required
            maxlength="5000"
            rows="7"
          ></textarea
          ><small v-pre
            >可用变量：{{ product }} {{ facts }} {{ style }} {{ background }}
            {{ motion }} {{ duration }} {{ ratio }}</small
          ></label
        ><label class="creative-field"
          ><span>使用说明</span
          ><textarea
            v-model="form.description"
            maxlength="500"
            rows="2"
          ></textarea>
        </label>
      </form>
      <template #footer
        ><AppButton @click="editor = false">取消</AppButton
        ><AppButton
          type="submit"
          form="template-editor"
          variant="primary"
          :busy="workspace.busy"
          >保存模板</AppButton
        ></template
      ></AppDialog
    ><AppDialog
      :open="history.open"
      title="提示词模板版本"
      :description="history.title"
      width="650px"
      @close="history.open = false"
      ><article v-for="version in history.items" :key="version.version">
        <h3>v{{ version.version }}</h3>
        <div class="creative-doc">{{ version.snapshot.body }}</div>
      </article></AppDialog
    >
  </div>
</template>
<style scoped>
.template-manager {
  display: grid;
  gap: 18px;
}
.template-list {
  display: grid;
  margin-top: 14px;
}
.template-list article,
.template-plugin-list article {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 18px;
  padding: 16px 0;
  border-bottom: 1px solid var(--line-soft);
}
.template-list article > div:first-child {
  min-width: 0;
  flex: 1;
}
.template-list small,
.template-plugin-list small {
  display: block;
  margin-top: 7px;
  font-size: 11px;
  color: var(--ink-muted);
}
.template-list p,
.template-plugin-list p {
  font-size: 12px;
  color: var(--ink-muted);
  margin: 9px 0 0;
  overflow-wrap: anywhere;
}
.template-list .creative-actions {
  flex-shrink: 0;
  gap: 2px;
}
.template-plugin-list {
  margin-top: 8px;
}
.template-plugin-list article {
  align-items: center;
}
@media (max-width: 760px) {
  .template-list article {
    display: grid;
    gap: 10px;
  }
  .template-plugin-list article {
    gap: 10px;
  }
  .template-list .creative-actions {
    flex-wrap: wrap;
  }
}
</style>
