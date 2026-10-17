<script setup>
import { onMounted,onBeforeUnmount,ref,watch } from 'vue';
import { init,use } from 'echarts/core';
import { LineChart,BarChart,PieChart } from 'echarts/charts';
import { GridComponent,TooltipComponent,GraphicComponent,AriaComponent } from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import { themeState } from '../../state/account-preferences.js';
use([LineChart,BarChart,PieChart,GridComponent,TooltipComponent,GraphicComponent,AriaComponent,CanvasRenderer]);
const props=defineProps({option:{type:Object,required:true},label:{type:String,required:true}});
const emit=defineEmits(['select']);const element=ref(null);let chart,observer,frame;
/* C方案前图表直接使用固定深色配色：
function draw(){if(!element.value?.clientWidth||!element.value?.clientHeight)return;if(!chart){chart=init(element.value,null,{renderer:'canvas'});chart.on('click',params=>emit('select',{name:params.name,index:params.dataIndex,series:params.seriesName}));}chart.resize();chart.setOption({...props.option,animation:false,aria:{enabled:true,description:props.label}},{notMerge:true});}
*/
function themedOption(){
 const styles=getComputedStyle(element.value),ink=styles.getPropertyValue('--ink').trim(),muted=styles.getPropertyValue('--ink-muted').trim(),line=styles.getPropertyValue('--line').trim(),surface=styles.getPropertyValue('--surface-sunk').trim();
 const axis=value=>Array.isArray(value)?value.map(axis):value?{...value,axisLabel:{...value.axisLabel,color:muted},axisLine:{...value.axisLine,lineStyle:{...value.axisLine?.lineStyle,color:line}},splitLine:{...value.splitLine,lineStyle:{...value.splitLine?.lineStyle,color:line}}}:value;
 const graphics=value=>Array.isArray(value)?value.map(graphics):value?{...value,...(value.type==='text'?{style:{...value.style,fill:ink}}:{}),...(value.children?{children:graphics(value.children)}:{})}:value;
 return {...props.option,xAxis:axis(props.option.xAxis),yAxis:axis(props.option.yAxis),graphic:graphics(props.option.graphic),tooltip:{...props.option.tooltip,backgroundColor:surface,borderColor:line,textStyle:{...props.option.tooltip?.textStyle,color:ink}}};
}
function draw(){if(!element.value?.clientWidth||!element.value?.clientHeight)return;if(!chart){chart=init(element.value,null,{renderer:'canvas'});chart.on('click',params=>emit('select',{name:params.name,index:params.dataIndex,series:params.seriesName}));}chart.resize();chart.setOption({...themedOption(),animation:false,aria:{enabled:true,description:props.label}},{notMerge:true});}
onMounted(()=>{draw();observer=new ResizeObserver(()=>{cancelAnimationFrame(frame);frame=requestAnimationFrame(draw);});observer.observe(element.value);});
watch(()=>props.option,draw,{deep:true,flush:'post'});
watch(()=>themeState.resolved,draw,{flush:'post'});
onBeforeUnmount(()=>{observer?.disconnect();cancelAnimationFrame(frame);chart?.dispose();});
</script>
<template><div ref="element" class="overview-chart" role="img" :aria-label="label"></div></template>
<style scoped>.overview-chart{width:100%;height:100%;min-width:0;min-height:0}</style>
