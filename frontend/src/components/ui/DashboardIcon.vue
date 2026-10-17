<script setup>
import { computed } from 'vue';
import { PhHouse,PhSquaresFour,PhGridNine,PhBell,PhShoppingCart,PhList,PhMagnifyingGlass,PhCaretDown,PhCaretUp,PhCaretRight,PhCaretLeft,PhDotsThreeVertical,PhArrowsClockwise,PhChatCircleDots,PhPackage,PhBookOpen,PhUploadSimple,PhListChecks,PhRobot,PhTreeStructure,PhPlayCircle,PhCheckCircle,PhChartBar,PhUserCircle,PhGear,PhSignOut,PhMoon,PhSun,PhTrendUp,PhTrendDown,PhCalendarBlank,PhX,PhPlus,PhDownloadSimple,PhGlobe,PhDeviceMobile,PhStorefront,PhHandbag,PhSparkle,PhInfo,PhFunnel,PhArrowUpRight,PhEnvelope,PhEye,PhPencilSimple } from '@phosphor-icons/vue';
const props=defineProps({name:{type:String,required:true},size:{type:[Number,String],default:20},weight:{type:String,default:'regular'}});
const icons={home:PhHouse,grid:PhGridNine,apps:PhSquaresFour,bell:PhBell,cart:PhShoppingCart,menu:PhList,search:PhMagnifyingGlass,chevronDown:PhCaretDown,chevronRight:PhCaretRight,chevronLeft:PhCaretLeft,more:PhDotsThreeVertical,refresh:PhArrowsClockwise,chat:PhChatCircleDots,catalog:PhPackage,book:PhBookOpen,import:PhUploadSimple,tasks:PhListChecks,agent:PhRobot,workflow:PhTreeStructure,play:PhPlayCircle,check:PhCheckCircle,gauge:PhChartBar,user:PhUserCircle,sliders:PhGear,logout:PhSignOut,lock:PhSignOut,moon:PhMoon,sun:PhSun,trendUp:PhTrendUp,trendDown:PhTrendDown,calendar:PhCalendarBlank,close:PhX,plus:PhPlus,download:PhDownloadSimple,globe:PhGlobe,phone:PhDeviceMobile,store:PhStorefront,bag:PhHandbag,spark:PhSparkle,info:PhInfo,filter:PhFunnel,external:PhArrowUpRight,mail:PhEnvelope,eye:PhEye,edit:PhPencilSimple,feedback:PhChatCircleDots};
const icon=computed(()=>icons[props.name]||PhInfo);
icons.chevronUp=PhCaretUp;
</script>
<template><component :is="icon" :size="size" :weight="weight" aria-hidden="true" class="dashboard-icon" /></template>
<style scoped>.dashboard-icon{display:block;flex-shrink:0}</style>
