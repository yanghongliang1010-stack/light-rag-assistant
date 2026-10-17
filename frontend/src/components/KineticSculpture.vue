<script setup>
import { computed, ref } from "vue";
import AppIcon from "./ui/AppIcon.vue";

const rotation = ref({ x: 0, y: 0 });
const dragging = ref(false);
let pointer;
let origin;
const style = computed(() => ({ transform: `perspective(1200px) rotateX(${rotation.value.x}deg) rotateY(${rotation.value.y}deg)` }));

function begin(event) {
  if (event.button !== 0) return;
  dragging.value = true;
  pointer = { x: event.clientX, y: event.clientY };
  origin = { ...rotation.value };
  event.currentTarget.setPointerCapture(event.pointerId);
}

function move(event) {
  if (!dragging.value) return;
  rotation.value = {
    x: Math.max(-35, Math.min(35, origin.x - (event.clientY - pointer.y) * .18)),
    y: Math.max(-55, Math.min(55, origin.y + (event.clientX - pointer.x) * .22)),
  };
}

function reset() {
  rotation.value = { x: 0, y: 0 };
  dragging.value = false;
}

function turn(event) {
  const step = { ArrowLeft: [0, -12], ArrowRight: [0, 12], ArrowUp: [-10, 0], ArrowDown: [10, 0] }[event.key];
  if (!step) return;
  event.preventDefault();
  rotation.value = { x: Math.max(-35, Math.min(35, rotation.value.x + step[0])), y: Math.max(-55, Math.min(55, rotation.value.y + step[1])) };
}
</script>

<template>
  <div class="kinetic" :class="{ 'is-dragging': dragging }">
    <span class="kinetic__backdrop" aria-hidden="true"></span>
    <div
      class="kinetic__stage"
      role="group"
      tabindex="0"
      aria-label="3D 折叠装置。拖动或使用方向键探索，Home 键复位。"
      @pointerdown="begin"
      @pointermove="move"
      @pointerup="dragging = false"
      @pointercancel="dragging = false"
      @lostpointercapture="dragging = false"
      @keydown="turn"
      @keydown.home.prevent="reset"
    >
      <img class="kinetic__sculpture" src="/static/media/kinetic-ribbon.png" alt="酸柠黄与电光蓝交织的立体折叠装置" width="900" height="520" :style="style" draggable="false" />
    </div>
    <div class="kinetic__controls">
      <AppIcon name="grip" :size="17" /><span>拖动探索</span>
      <button type="button" aria-label="复位 3D 装置" title="复位视角" @click="reset"><AppIcon name="refresh" :size="16" /></button>
    </div>
  </div>
</template>

<style scoped>
.kinetic { position: relative; width: 100%; height: 100%; min-height: 240px; isolation: isolate; }
.kinetic__backdrop { position: absolute; z-index: -1; inset: 14% 4% 11% 1%; border-radius: 70px 42px 95px 68px; background: var(--pink); transform: skewX(-20deg); }
.kinetic__stage { display: grid; place-items: center; width: 100%; height: 100%; cursor: grab; touch-action: pan-y; }
.kinetic.is-dragging .kinetic__stage { cursor: grabbing; }
.kinetic__sculpture { display: block; width: 108%; height: 110%; object-fit: contain; pointer-events: none; user-select: none; transition: transform 450ms var(--ease); }
.kinetic.is-dragging .kinetic__sculpture { transition: none; }
.kinetic__controls { position: absolute; bottom: 4px; right: 0; display: flex; align-items: center; gap: 10px; padding: 7px 10px 7px 15px; border: 1px solid rgb(255 255 255 / .45); border-radius: 30px; background: rgb(15 39 160 / .38); color: white; font-size: 11px; pointer-events: none; }
.kinetic__controls button { display: grid; place-items: center; width: 28px; height: 24px; margin-left: 4px; border-left: 1px solid rgb(255 255 255 / .35); pointer-events: auto; }
.kinetic__stage:focus-visible { outline-color: var(--citron); outline-offset: -2px; }
@media (prefers-reduced-motion: reduce) { .kinetic__sculpture { transition: none; } }
</style>
