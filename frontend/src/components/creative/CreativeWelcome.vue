<script setup>
import { computed, ref } from 'vue';
import Icon from '../ui/DashboardIcon.vue';
import { CREATIVE_SCENES, CREATIVE_TOOLS, SHOWCASE_IMAGES } from '../../services/creative/showcase.js';
import { setView } from '../../state/app.js';
defineProps({ loading: Boolean });
const emit = defineEmits(['start']);
const category = ref('all');
const filters = [{ id: 'all', name: '全部场景' }, { id: 'image', name: '商品图片' }, { id: 'video', name: '商品视频' }, { id: 'promo', name: '品牌宣传' }];
const scenes = computed(() => CREATIVE_SCENES.filter(s => category.value === 'all' || s.category === category.value));
</script>
<template>
  <section class="creative-home" aria-label="创作首页">
    <div class="creative-home__intro"><div><h1>让好商品，拥有好内容。</h1><p>从一张图、一个想法开始，把灵感变成你的下一件作品。</p></div><button class="creative-home__library" @click="setView('assets')"><Icon name="apps" :size="18" />我的素材<Icon name="chevronRight" :size="14" /></button></div>
    <div class="creative-home__features">
      <button class="creative-feature creative-feature--hero" @click="emit('start', CREATIVE_SCENES[0])">
        <img :src="SHOWCASE_IMAGES.perfume" alt="紫色香水的光影摄影创作示例" fetchpriority="high" />
        <span class="creative-feature__copy"><strong>为商品，<br />创造另一种可能。</strong><span>商品视觉创作 · 从文字到画面</span><span class="creative-feature__action">开始图片创作<Icon name="external" :size="17" /></span></span>
        <small class="creative-feature__sample">创作示例</small>
      </button>
      <button class="creative-feature creative-feature--video" @click="emit('start', CREATIVE_SCENES[1])">
        <img :src="SHOWCASE_IMAGES.sneaker" alt="红色运动鞋摄影示例" />
        <span class="creative-feature__play"><Icon name="play" :size="36" /></span>
        <span class="creative-feature__copy"><strong>静止的好图，<br />也能讲故事。</strong><span>图片生成视频<Icon name="external" :size="17" /></span></span><small class="creative-feature__sample">摄影示例</small>
      </button>
    </div>
    <div class="creative-tool-strip" aria-label="创作工具"><button v-for="tool in CREATIVE_TOOLS" :key="tool.mode" @click="emit('start', { mode: tool.mode })"><Icon :name="tool.icon" :size="24" /><span><strong>{{tool.name}}</strong><small>{{tool.description}}</small></span><Icon name="chevronRight" :size="14" /></button></div>
    <section class="creative-discover" aria-label="创作场景">
      <header><div><h2>找一个创作起点</h2><p>应用场景参数，替换为你的商品，就可以开始。</p></div><span class="creative-discover__note">示例展示 · 非业务成品</span></header>
      <div class="creative-scene-filters" aria-label="筛选创作场景"><button v-for="filter in filters" :key="filter.id" :aria-pressed="category === filter.id" @click="category = filter.id">{{filter.name}}</button></div>
      <div class="creative-scene-grid"><button v-for="scene in scenes" :key="scene.id" class="creative-scene" @click="emit('start', scene)"><div class="creative-scene__image"><img :src="scene.image" :alt="scene.title + ' · 视觉示例'" loading="lazy" /><span>{{scene.mode === 'image' ? '图片' : '视频'}}<Icon :name="scene.mode === 'image' ? 'spark' : 'play'" :size="15" /></span><span class="creative-scene__use">使用这个场景<Icon name="external" :size="17" /></span></div><strong>{{scene.title}}</strong><small>{{scene.description}}</small></button></div>
    </section>
    <div class="creative-home__workflow"><Icon name="workflow" :size="24" /><div><strong>把常用步骤，变成自己的工作流</strong><p>连接商品、提示词、生成与审核，下一次创作直接复用。</p></div><button @click="setView('creativeFlows')">打开流程编排<Icon name="external" :size="17" /></button></div>
  </section>
</template>
