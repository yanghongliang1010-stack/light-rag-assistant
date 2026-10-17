<script setup>
import { ref, useId } from "vue";
import Icon from "../ui/DashboardIcon.vue";
defineProps({
  label: { type: String, required: true },
  text: { type: String, required: true },
});
const open = ref(false),
  id = useId();
</script>
<template>
  <span
    class="creative-help"
    @mouseenter="open = true"
    @mouseleave="open = false"
    ><button
      type="button"
      :aria-label="label + '说明'"
      :aria-describedby="open ? id : undefined"
      :aria-expanded="open"
      @focus="open = true"
      @blur="open = false"
      @click="open = true"
      @keydown.esc.prevent="open = false"
    >
      <Icon name="info" :size="15" /></button
    ><span v-if="open" :id="id" role="tooltip">{{ text }}</span></span
  >
</template>
<style scoped>
.creative-help {
  display: inline-flex;
  position: relative;
  vertical-align: middle;
}
.creative-help button {
  display: grid;
  place-items: center;
  width: 23px;
  height: 23px;
  color: var(--ink-muted);
}
.creative-help > span {
  position: absolute;
  top: 28px;
  right: -12px;
  width: min(270px, 72vw);
  padding: 12px;
  z-index: 45;
  background: var(--surface);
  border: 1px solid var(--line-strong);
  border-radius: 6px;
  box-shadow: var(--shadow-pop);
  font-size: 12px;
  line-height: 1.7;
  white-space: normal;
  color: var(--ink);
  font-weight: 400;
  text-align: left;
}
</style>
