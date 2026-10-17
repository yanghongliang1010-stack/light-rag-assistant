<script setup>
import { activeAppearanceMedia, appearanceState } from "../state/appearance.js";
</script>
<template>
  <div class="global-background" :data-scene="activeAppearanceMedia.value" aria-hidden="true">
    <video v-if="activeAppearanceMedia.type === 'video'" :src="activeAppearanceMedia.src" :style="{ opacity: appearanceState.backgroundOpacity / 100 }" autoplay muted loop playsinline />
    <img v-else-if="activeAppearanceMedia.type === 'image'" :src="activeAppearanceMedia.src" alt="" :style="{ opacity: appearanceState.backgroundOpacity / 100 }" />
    <div v-else class="global-background__paper" :style="{ background: activeAppearanceMedia.color, opacity: appearanceState.backgroundOpacity / 100 }"></div>
  </div>
</template>
<style scoped>
.global-background { position: fixed; z-index: -1; inset: 0; overflow: hidden; background: #f6e6cc; pointer-events: none; }
.global-background img, .global-background video { display: block; width: 100%; height: 100%; object-fit: cover; }
.global-background__paper { position: absolute; inset: 0; }
.global-background::after { content: ""; position: absolute; inset: 0; background: linear-gradient(180deg, #fff8ee20, #fff8ee10 60%, #b2683510); }
.global-background[data-scene="dashboard-charcoal"]::after { display:none; }
:root[data-theme="dark"] .global-background { background: #2c241f; }
:root[data-theme="dark"] .global-background::after { background: #211c1bd9; }
</style>
