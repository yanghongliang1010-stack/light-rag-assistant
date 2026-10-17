<script setup>
import Icon from "../ui/DashboardIcon.vue";
defineProps({
  asset: { type: Object, required: true },
  url: { type: String, default: "" },
  controls: { type: Boolean, default: false },
});
</script>
<template>
  <div class="creative-preview">
    <img
      v-if="asset.type === 'image'"
      :src="url"
      :alt="asset.name"
      loading="lazy"
    /><video
      v-else-if="asset.type === 'video'"
      :src="url"
      :poster="asset.poster"
      :controls="controls"
      muted
      playsinline
      preload="metadata"
      :aria-label="asset.name"
    ></video>
    <div v-else class="creative-preview__audio">
      <Icon name="play" :size="36" /><audio
        v-if="controls"
        :src="url"
        controls
        :aria-label="asset.name"
      ></audio
      ><span v-else>音频素材</span>
    </div>
    <span
      v-if="asset.source === 'generated_demo'"
      class="creative-preview__label"
      >示例成品</span
    >
  </div>
</template>
<style scoped>
.creative-preview {
  position: relative;
  background: var(--surface-sunk);
  aspect-ratio: 4/3;
  overflow: hidden;
  border-radius: 5px;
  display: grid;
  place-items: center;
}
.creative-preview img,
.creative-preview video {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.creative-preview__audio {
  display: grid;
  gap: 12px;
  place-items: center;
  color: var(--ink-muted);
}
.creative-preview__audio audio {
  max-width: 100%;
}
.creative-preview__label {
  position: absolute;
  bottom: 8px;
  left: 8px;
  padding: 4px 7px;
  font-size: 10px;
  color: #fff;
  background: #252a30e8;
  border-radius: 3px;
}
</style>
