<script setup>
import { onMounted, onBeforeUnmount, ref, watch } from "vue";
import { themeState } from "../state/account-preferences.js";
import AppIcon from "./ui/AppIcon.vue";
const emit = defineEmits(["select"]);
const props = defineProps({ active: { type: Boolean, default: true } });
const container = ref(null);
const failed = ref(false);
let pavilion;
let initializing = false;
let active = true;
let motion;
const targets = [
  { id: "knowledge", label: "知识库", icon: "book" },
  { id: "agents", label: "智能体", icon: "user" },
  { id: "workflows", label: "工作流", icon: "workflow" },
];
async function initialize() {
  if (!props.active || pavilion || initializing) return;
  initializing = true;
  try {
    const { createPavilion } = await import("../scene/pavilion.js");
    if (!active) return;
    pavilion = createPavilion(container.value, {
      theme: themeState.resolved === "dark" ? "dark" : "warm",
      reducedMotion: motion.matches,
      onSelect: id => emit("select", id),
      pixelRatio: Math.min(devicePixelRatio, 1.35),
    });
    pavilion.setActive(props.active);
  } catch { failed.value = true; } finally { initializing = false; }
}
function reset() { pavilion?.reset(); }
function topView() { pavilion?.topView(); }
function motionChanged() { pavilion?.dispose(); pavilion = null; initialize(); }
watch(() => props.active, value => { if (value && !pavilion) initialize(); else pavilion?.setActive(value); });
watch(() => themeState.resolved, value => pavilion?.setTheme(value === "dark" ? "dark" : "warm"));
onMounted(() => { motion = matchMedia("(prefers-reduced-motion: reduce)"); motion.addEventListener("change", motionChanged); initialize(); });
onBeforeUnmount(() => { active = false; motion?.removeEventListener("change", motionChanged); pavilion?.dispose(); });
</script>
<template>
  <section class="spatial-scene" aria-label="三维知识展亭">
    <div ref="container" class="spatial-scene__canvas">
      <div v-if="failed" class="spatial-scene__fallback" role="status"><AppIcon name="agent" :size="80" /><p>此浏览器未启用 3D 渲染，仍可使用下方入口。</p></div>
    </div>
    <nav class="spatial-scene__links" aria-label="空间入口">
    <button v-for="target in targets" :key="target.id" class="spatial-scene__label" :class="{ 'is-fallback': failed }" type="button" @click="emit('select', target.id)"><AppIcon :name="target.icon" :size="21" />{{ target.label }}</button>
    </nav>
    <div class="spatial-scene__controls">
      <button type="button" :disabled="failed" @click="topView"><AppIcon name="agent" :size="18" />俯视</button>
      <button type="button" :disabled="failed" @click="reset"><AppIcon name="refresh" :size="18" />还原</button>
      <span>拖动探索空间</span>
    </div>
  </section>
</template>
<style scoped>
.spatial-scene { position: relative; display: grid; grid-template-rows: minmax(0,1fr) auto auto; width: 100%; height: 100%; min-height: 0; gap: 8px; padding-bottom: 8px; }
.spatial-scene__canvas { position: relative; min-height: 0; overflow: hidden; }
.spatial-scene__links { display: flex; justify-content: center; gap: 8px; flex-wrap: wrap; }
.spatial-scene__canvas :deep(canvas) { display: block; width: 100%; height: 100%; cursor: grab; }
.spatial-scene__canvas :deep(canvas:active) { cursor: grabbing; }
.spatial-scene__label { display: flex; align-items: center; gap: 7px; padding: 8px 12px; border: 1px solid var(--glass-line); border-radius: 14px; background: var(--glass-surface); color: var(--ink); backdrop-filter: blur(18px); font-size: 13px; font-weight: 650; min-height: 44px; }
.spatial-scene__label svg { color: var(--seal-solid); }
.spatial-scene__label:hover { background: var(--surface-hover); }
.spatial-scene__controls { display: flex; justify-content: center; align-items: center; gap: 8px; flex-wrap: wrap; }
.spatial-scene__controls button { display: flex; align-items: center; gap: 7px; min-height: 36px; padding: 6px 12px; border: 1px solid var(--glass-line); border-radius: 16px; background: var(--glass-surface); font-size: 12px; }
.spatial-scene__controls span { color: var(--ink-soft); font-size: 11px; }
.spatial-scene__fallback { position: absolute; inset: 12px; display: grid; place-content: center; justify-items: center; gap: 20px; color: var(--ink-soft); text-align: center; }

@media(max-width:640px) { .spatial-scene__label { padding: 7px 9px; font-size: 12px; } .spatial-scene__label svg { width: 17px; }  .spatial-scene__controls span { display: none; } }
</style>
