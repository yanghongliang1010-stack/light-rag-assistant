<!-- 旧版展示代码，按要求注释保留。
<script setup>
import { PhBrain, PhBooks, PhFlowArrow, PhSparkle } from '@phosphor-icons/vue';
</script>
<template>
  <div class="agent-orbit" aria-hidden="true">
    <div class="agent-orbit__halo"></div>
    <svg class="agent-orbit__links" viewBox="0 0 560 310" fill="none"><path d="M80 155L280 155L453 71M280 155L410 250M280 155L155 51"/><path class="agent-orbit__data" d="M80 155L280 155L453 71M280 155L410 250"/></svg>
    <div v-for="n in 4" :key="n" class="agent-orbit__ring" :class="`agent-orbit__ring--${n}`"><span class="agent-orbit__traveler"><i></i></span></div>
    <div class="agent-orbit__core"><span>Q<span class="agent-orbit__core-spark"></span></span></div>
    <div class="agent-orbit__node agent-orbit__node--knowledge"><PhBooks :size="19"/><span>授权知识</span><i></i></div>
    <div class="agent-orbit__node agent-orbit__node--agent"><PhBrain :size="19"/><span>智能体</span><i></i></div>
    <div class="agent-orbit__node agent-orbit__node--flow"><PhFlowArrow :size="19"/><span>工作流</span><i></i></div>
    <span class="agent-orbit__satellite"><PhSparkle :size="18"/></span>
  </div>
</template>

-->
<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue';
import { PhBooks, PhChatCircleDots, PhFlowArrow, PhGear } from '@phosphor-icons/vue';
const network = ref(null);
let resize;
onMounted(() => {
  resize = new ResizeObserver(([entry]) => network.value?.style.setProperty('--network-scale', entry.contentRect.width / 700));
  resize.observe(network.value);
});
onBeforeUnmount(() => resize?.disconnect());
const branches = [
  { name: 'knowledge', path: 'M350 205 C285 179 251 120 115 85', delay: '-2s' },
  { name: 'qa', path: 'M350 205 C445 180 497 117 568 85', delay: '-5s' },
  { name: 'flow', path: 'M350 205 C245 215 178 291 83 335', delay: '-8s' },
  { name: 'execute', path: 'M350 205 C463 230 508 307 612 339', delay: '-11s' },
];
</script>
<template>
  <div ref="network" class="agent-orbit dream-network" aria-hidden="true">
    <img class="dream-network__plate" src="/art/auth/living-core.webp" alt="" width="1602" height="982" fetchpriority="high" />
    <div class="dream-network__breath"></div>
    <svg class="dream-network__signals" viewBox="0 0 700 430" fill="none">
      <path v-for="branch in branches" :key="branch.name" :d="branch.path" class="dream-network__path" />
    </svg>
    <div class="dream-network__packets"><i v-for="branch in branches" :key="branch.name" class="dream-network__packet" :style="{ offsetPath: `path('${branch.path}')`, '--signal-delay': branch.delay }"></i></div>
    <div class="dream-node dream-node--knowledge"><span><PhBooks :size="22" /></span><strong>知识</strong></div>
    <div class="dream-node dream-node--qa"><span><PhChatCircleDots :size="22" /></span><strong>问答</strong></div>
    <div class="dream-node dream-node--flow"><span><PhFlowArrow :size="22" /></span><strong>流程</strong></div>
    <div class="dream-node dream-node--execute"><span><PhGear :size="22" /></span><strong>执行</strong></div>
    <div class="dream-network__fireflies">
      <i v-for="n in 18" :key="n" class="dream-firefly" :style="{ left: `${4 + (n * 37) % 90}%`, '--rise': `${90 + n % 5 * 24}px`, '--drift': `${n % 2 ? 16 : -12}px`, '--delay': `${n * -1.3}s`, '--duration': `${16 + n % 7}s`, '--size': `${n % 4 === 0 ? 4 : 2}px` }"></i>
    </div>
  </div>
</template>
