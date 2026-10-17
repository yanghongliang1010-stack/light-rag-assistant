<!--
  QA Core 模块说明：frontend/src/components/ui/AppIcon.vue
  模块职责：提供运营控制台可复用的展示或交互组件。
  主要流程：由前端或本地运行时装配并完成受控交互。
  使用边界：不承载未授权的数据访问或业务决策。
-->
<script setup>
/** 内联 SVG 图标：线性、端正，不引入图标库。 */
const props = defineProps({
  name: { type: String, required: true },
  size: { type: [Number, String], default: 18 },
});

const PATHS = {
  workflow: ["M12 3a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z", "M5 15a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z", "M19 15a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z", "M12 9v3M12 12 5 15M12 12l7 3"],
  sun: ["M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8Z", "M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5 19 19M19 5l-1.5 1.5M6.5 17.5 5 19"],
  moon: ["M20 15.5A8.5 8.5 0 0 1 8.5 4a8.5 8.5 0 1 0 11.5 11.5Z"],
  play: ["M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z", "M10 8.5 16 12l-6 3.5V8.5Z"],
  send: ["M3 11 21 3l-8 18-3-8-7-2Z", "M10 13 21 3"],
  arrowRight: ["M4 12h16M14 6l6 6-6 6"],
  chat: ["M4 5.5h16v11H8l-4 3v-14Z", "M8 9h8M8 12.5h5"],
  catalog: ["M4.5 5.5h15v14h-15zM8 5.5v14M8 10h11.5M8 15h11.5"],
  book: ["M5 4.5h10.5A3.5 3.5 0 0 1 19 8v11.5H8.5A3.5 3.5 0 0 1 5 16V4.5Z", "M8.5 19.5A3.5 3.5 0 0 1 12 16h7M9 8h6M9 11.5h6"],
  import: ["M12 15.5V3.5M8 7.5l4-4 4 4", "M5 13.5v6.5h14v-6.5"],
  tasks: ["M8.5 5.5h11M8.5 12h11M8.5 18.5h11", "M4.6 5.5h.1M4.6 12h.1M4.6 18.5h.1"],
  agent: ["M12 3.5 4 7v10l8 3.5 8-3.5V7l-8-3.5Z", "M4.6 7.6 12 11l7.4-3.4M12 11v9.2"],
  gauge: ["M4.5 13.5h6v6h-6zM13.5 4.5h6v15h-6zM4.5 4.5h6v6h-6z"],
  feedback: ["M5 5.5h14v10H9l-4 3v-13Z", "M9 9h6M9 12h4"],
  user: ["M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z", "M4.5 20a7.5 7.5 0 0 1 15 0"],
  sliders: ["M5 7h14M5 17h14", "M9 4.5v5M15 14.5v5"],
  search: ["M11 4.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13Z", "M15.8 15.8 20 20"],
  plus: ["M12 5.5v13M5.5 12h13"],
  trash: ["M5.5 7.5h13M9 7.5V5h6v2.5M7.5 7.5l.8 11h7.4l.8-11", "M10 11v4.5M14 11v4.5"],
  close: ["M6 6l12 12M18 6 6 18"],
  stop: ["M7.5 7.5h9v9h-9z"],
  copy: ["M9 9V5.5h9.5V15H15", "M5.5 9H15v9.5H5.5z"],
  refresh: ["M19 12a7 7 0 1 1-2.1-5", "M19 4.5V10h-5.5"],
  chevronRight: ["M9.5 5.5 16 12l-6.5 6.5"],
  chevronDown: ["M5.5 9.5 12 16l6.5-6.5"],
  chevronLeft: ["M14.5 5.5 8 12l6.5 6.5"],
  chevronUp: ["M5.5 14.5 12 8l6.5 6.5"],
  moveUp: ["M12 19V5", "M6.5 10.5 12 5l5.5 5.5"],
  moveDown: ["M12 5v14", "M6.5 13.5 12 19l5.5-5.5"],
  grip: ["M9 7h.1M15 7h.1M9 12h.1M15 12h.1M9 17h.1M15 17h.1"],
  collapse: ["M8 5.5 14.5 12 8 18.5", "M6 5.5v13"],
  check: ["M5 12.5 10 17.5 19 6.5"],
  alert: ["M12 4.5 3 19.5h18L12 4.5Z", "M12 10v4.2M12 17h.1"],
  info: ["M12 4.5a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15Z", "M12 11v5M12 8h.1"],
  lock: ["M6.5 10.5h11v9h-11z", "M9 10.5V8a3 3 0 0 1 6 0v2.5"],
  shield: ["M12 4 5.5 6.5v5c0 4 2.7 6.7 6.5 8 3.8-1.3 6.5-4 6.5-8v-5L12 4Z", "M9.5 11.8l1.8 1.8 3.4-3.6"],
  spark: ["M12 4v4M12 16v4M4 12h4M16 12h4", "M7.5 7.5 10 10M14 14l2.5 2.5M16.5 7.5 14 10M10 14l-2.5 2.5"],
  external: ["M13.5 5.5H18.5V10.5", "M18.5 5.5 11 13", "M9 6.5H5.5v12h12V15"],
  clock: ["M12 4.5a7.5 7.5 0 1 0 0 15 7.5 7.5 0 0 0 0-15Z", "M12 8v4.4l3 1.8"],
  filter: ["M4.5 6.5h15M7 12h10M10 17.5h4"],
  command: ["M8 4.5a2.5 2.5 0 1 1-2.5 2.5H9v10H5.5A2.5 2.5 0 1 0 8 19.5V9h8v10.5", "M16 4.5A2.5 2.5 0 1 0 18.5 7H15"],
};

const paths = () => PATHS[props.name] || PATHS.info;
</script>

<template>
  <svg
    class="icon"
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.6"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
    focusable="false"
  >
    <path v-for="(d, index) in paths()" :key="index" :d="d" />
  </svg>
</template>

<style scoped>
.icon {
  flex: 0 0 auto;
  display: block;
}
</style>
