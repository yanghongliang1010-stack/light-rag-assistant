<!-- 旧版展示代码，按要求注释保留。
<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue';
const backdrop = ref(null);
let frame = 0;
const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
const finePointer = window.matchMedia('(pointer: fine)');
function move(event) {
  if (motion.matches || !finePointer.matches || frame) return;
  const x = event.clientX / window.innerWidth - .5;
  const y = event.clientY / window.innerHeight - .5;
  frame = requestAnimationFrame(() => {
    backdrop.value?.style.setProperty('--pointer-x', `${x * 32}px`);
    backdrop.value?.style.setProperty('--pointer-y', `${y * 24}px`);
    frame = 0;
  });
}
function reset() {
  cancelAnimationFrame(frame); frame = 0;
  backdrop.value?.style.setProperty('--pointer-x', '0px');
  backdrop.value?.style.setProperty('--pointer-y', '0px');
}
function visibility() { backdrop.value?.classList.toggle('is-paused', document.hidden); }
onMounted(() => {
  window.addEventListener('pointermove', move, { passive: true });
  window.addEventListener('blur', reset);
  motion.addEventListener('change', reset);
  document.addEventListener('visibilitychange', visibility);
});
onBeforeUnmount(() => {
  cancelAnimationFrame(frame);
  window.removeEventListener('pointermove', move);
  window.removeEventListener('blur', reset);
  motion.removeEventListener('change', reset);
  document.removeEventListener('visibilitychange', visibility);
});
</script>
<template>
  <div ref="backdrop" class="auth-atmosphere" aria-hidden="true">
    <div class="auth-aurora auth-aurora--violet"></div>
    <div class="auth-aurora auth-aurora--blue"></div>
    <div class="auth-aurora auth-aurora--rose"></div>
    <div class="auth-atmosphere__grid"></div>
    <div class="auth-atmosphere__noise"></div>
    <div class="auth-atmosphere__spotlight"></div>
    <i v-for="n in 12" :key="n" class="auth-particle" :style="{ left: `${(n * 29) % 97}%`, top: `${(n * 17) % 93}%`, '--delay': `${n * -1.7}s`, '--duration': `${12 + n % 5}s` }"></i>
  </div>
</template>

-->
<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue';
const backdrop = ref(null);
function visibility() { backdrop.value?.closest('.auth-entry')?.classList.toggle('is-paused', document.hidden); }
onMounted(() => { visibility(); document.addEventListener('visibilitychange', visibility); });
onBeforeUnmount(() => document.removeEventListener('visibilitychange', visibility));
</script>
<template>
  <div ref="backdrop" class="auth-atmosphere" aria-hidden="true">
    <div class="auth-warm-mist auth-warm-mist--gold"></div>
    <div class="auth-warm-mist auth-warm-mist--coral"></div>
    <div class="auth-warm-mist auth-warm-mist--teal"></div>
    <div class="auth-atmosphere__noise"></div>
  </div>
</template>
