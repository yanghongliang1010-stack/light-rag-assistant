<script setup>
import { computed, ref } from "vue";
import AppDialog from "../ui/AppDialog.vue";
import AppButton from "../ui/AppButton.vue";
import AssetPreview from "./AssetPreview.vue";
const props = defineProps({
  open: Boolean,
  assets: { type: Array, default: () => [] },
  service: Object,
  selected: { type: Array, default: () => [] },
  multiple: { type: Boolean, default: true },
});
const emit = defineEmits(["close", "select"]);
const query = ref("");
const items = computed(() =>
  props.assets.filter(
    (a) =>
      !a.archived &&
      a.status === "ready" &&
      a.type === "image" &&
      a.name.includes(query.value),
  ),
);
function toggle(id) {
  emit(
    "select",
    props.multiple
      ? props.selected.includes(id)
        ? props.selected.filter((x) => x !== id)
        : [...props.selected, id]
      : [id],
  );
}
</script>
<template>
  <AppDialog
    :open="open"
    title="选择参考图片"
    description="仅显示已确认的图片。选定素材与任务一起保存。"
    width="780px"
    @close="emit('close')"
    ><label class="creative-search"
      ><span>搜索素材</span><input v-model="query" placeholder="输入素材名称"
    /></label>
    <div class="creative-picker">
      <button
        v-for="asset in items"
        :key="asset.id"
        type="button"
        :aria-label="'选择 ' + asset.name"
        :aria-pressed="selected.includes(asset.id)"
        @click="toggle(asset.id)"
      >
        <AssetPreview
          :asset="asset"
          :url="service?.mediaURL(asset)"
        /><strong>{{ asset.name }}</strong
        ><small>{{
          selected.includes(asset.id) ? "已选择" : "点击选择"
        }}</small>
      </button>
    </div>
    <p v-if="!items.length" class="creative-empty">
      没有可选择的图片，请先到素材库上传。
    </p>
    <template #footer
      ><span class="creative-muted">已选 {{ selected.length }} 张</span
      ><AppButton variant="primary" @click="emit('close')"
        >完成选择</AppButton
      ></template
    ></AppDialog
  >
</template>
