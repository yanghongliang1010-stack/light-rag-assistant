<script setup>
import {computed,ref,watch} from 'vue';
import {namedColors,colorName} from '../state/color-names.js';
import {customizationState as prefs,setCustomization,setModuleLed,resetModuleLed,resetCustomization} from '../state/style-customization.js';
import {appState} from '../state/app.js';
import {navigationForRole} from '../state/account-access.js';
import {WORKSPACE_NAVIGATION} from '../state/labels.js';
defineProps({panel:String});
const modules=computed(()=>[...new Map(navigationForRole(WORKSPACE_NAVIGATION,appState.accountRole).flatMap(group=>group.items).map(item=>[item.view,{value:item.view,label:item.label}])).values()]);
const selected=ref(appState.view);
watch(modules,items=>{if(!items.some(item=>item.value===selected.value))selected.value=items[0]?.value||'catalog';},{immediate:true});
const local=computed(()=>prefs.moduleLed[selected.value]||{override:false,enabled:prefs.ledEnabled,color:prefs.customLedColor,speed:prefs.ledSpeed,width:prefs.ledWidth,opacity:prefs.ledOpacity});
function moduleValue(key,value){setModuleLed(selected.value,key,value);}
const colorError=ref('');
function color(key,value,module=false){if(value&&!/^#[0-9a-f]{6}$/i.test(value)){colorError.value='请输入完整的颜色代码，例如 #E7C98A。';return;}colorError.value='';module?moduleValue(key,value):setCustomization(key,value);}
</script>
<template>
 <section v-if="panel==='style'" class="custom-style" aria-label="全局模块样式设置">
  <h3>全局模块样式</h3><p>所有业务模块跟随此设置，不改变功能顺序或权限。</p>
  <label>自定义主题强调色<div class="custom-color"><input type="color" aria-label="选择主题强调色" :value="prefs.themeColor||'#e7c98a'" @input="color('themeColor',$event.target.value)"/><select aria-label="主题颜色名称" :value="prefs.themeColor" @change="color('themeColor',$event.target.value)"><option value="">跟随原主题</option><option v-if="prefs.themeColor&&!namedColors.some(c=>c.value===prefs.themeColor)" :value="prefs.themeColor">{{colorName(prefs.themeColor)}}</option><option v-for="item in namedColors" :key="item.value" :value="item.value">{{item.name}}</option></select><button type="button" @click="setCustomization('themeColor','')">跟随原主题</button></div></label>
  <label>界面密度<select aria-label="界面密度" :value="prefs.density" @change="setCustomization('density',$event.target.value)"><option value="compact">紧凑 · 32px控件</option><option value="comfortable">舒适 · 36px控件</option></select></label>
  <label>内容字号 <output>{{prefs.fontSize}}px</output><input type="range" min="12" max="16" step="1" :value="prefs.fontSize" @input="setCustomization('fontSize',$event.target.value)"/></label>
  <label>模块圆角 <output>{{prefs.radius}}px</output><input type="range" min="0" max="16" step="1" :value="prefs.radius" @input="setCustomization('radius',$event.target.value)"/></label>
  <label>模块间距 <output>{{prefs.spacing}}px</output><input type="range" min="8" max="32" step="4" :value="prefs.spacing" @input="setCustomization('spacing',$event.target.value)"/></label>
  <label>内容区域样式<select aria-label="内容区域样式" :value="prefs.panelStyle" @change="setCustomization('panelStyle',$event.target.value)"><option value="open">开放分区</option><option value="panel">独立面板</option></select></label>
  <button type="button" class="custom-reset" @click="resetCustomization">恢复默认样式与跑马灯</button>
 </section>
 <section v-else-if="panel==='led'" class="custom-style" aria-label="全局跑马灯设置">
  <h3>全局跑马灯</h3><label class="custom-check"><input type="checkbox" :checked="prefs.ledEnabled" @change="setCustomization('ledEnabled',$event.target.checked)"/>启用全局跑马灯</label>
  <label>自定义跑马灯颜色<div class="custom-color"><input type="color" aria-label="选择自定义跑马灯颜色" :value="prefs.customLedColor||'#e7c98a'" @input="color('customLedColor',$event.target.value)"/><select aria-label="跑马灯颜色名称" :value="prefs.customLedColor" @change="color('customLedColor',$event.target.value)"><option value="">使用预设颜色</option><option v-if="prefs.customLedColor&&!namedColors.some(c=>c.value===prefs.customLedColor)" :value="prefs.customLedColor">{{colorName(prefs.customLedColor)}}</option><option v-for="item in namedColors" :key="item.value" :value="item.value">{{item.name}}</option></select><button type="button" @click="setCustomization('customLedColor','')">使用预设色</button></div></label>
  <label>运行周期 <output>{{prefs.ledSpeed}}秒 / 圈</output><input type="range" min="3" max="20" step="1" :value="prefs.ledSpeed" @input="setCustomization('ledSpeed',$event.target.value)"/></label>
  <label>边缘粗细 <output>{{prefs.ledWidth}}px</output><input type="range" min="1" max="3" step="1" :value="prefs.ledWidth" @input="setCustomization('ledWidth',$event.target.value)"/></label>
  <label>亮度 <output>{{Math.round(prefs.ledOpacity*100)}}%</output><input type="range" min="20" max="100" step="5" :value="prefs.ledOpacity*100" @input="setCustomization('ledOpacity',Number($event.target.value)/100)"/></label>
 </section>
 <section v-else-if="panel==='module'" class="custom-style" aria-label="单模块跑马灯设置">
  <h3>单模块跑马灯</h3><p>仅覆盖选中业务模块；其他模块继续使用全局设置。</p>
  <label>选择业务模块<select v-model="selected" aria-label="选择业务模块"><option v-for="item in modules" :key="item.value" :value="item.value">{{item.label}}</option></select></label>
  <label class="custom-check"><input type="checkbox" :checked="local.override" @change="moduleValue('override',$event.target.checked)"/>此模块使用独立设置</label>
  <fieldset :disabled="!local.override">
   <label class="custom-check"><input type="checkbox" :checked="local.enabled" @change="moduleValue('enabled',$event.target.checked)"/>启用此模块跑马灯</label>
   <label>独立颜色<div class="custom-color"><input type="color" aria-label="单模块跑马灯颜色" :value="local.color||prefs.customLedColor||'#e7c98a'" @input="color('color',$event.target.value,true)"/><select aria-label="单模块颜色名称" :value="local.color" @change="color('color',$event.target.value,true)"><option value="">跟随全局颜色</option><option v-if="local.color&&!namedColors.some(c=>c.value===local.color)" :value="local.color">{{colorName(local.color)}}</option><option v-for="item in namedColors" :key="item.value" :value="item.value">{{item.name}}</option></select></div></label>
   <label>运行周期 <output>{{local.speed}}秒 / 圈</output><input type="range" min="3" max="20" step="1" :value="local.speed" @input="moduleValue('speed',$event.target.value)"/></label>
   <label>边缘粗细 <output>{{local.width}}px</output><input type="range" min="1" max="3" step="1" :value="local.width" @input="moduleValue('width',$event.target.value)"/></label>
   <label>亮度 <output>{{Math.round(local.opacity*100)}}%</output><input type="range" min="20" max="100" step="5" :value="local.opacity*100" @input="moduleValue('opacity',Number($event.target.value)/100)"/></label>
  </fieldset>
  <button type="button" class="custom-reset" @click="resetModuleLed(selected)">此模块恢复跟随全局</button>
 </section>
 <p v-if="colorError" role="alert" class="custom-color-error">{{colorError}}</p>
</template>
<style scoped>
.custom-style{display:grid;gap:16px;padding:12px 0 20px;border-bottom:1px solid var(--line);font-size:13px;}
.custom-style h3{font-size:15px;margin:0;font-weight:600;}.custom-style p{margin:0;font-size:12px;line-height:1.6;color:var(--ink-muted);}
.custom-style label{display:grid;gap:8px;min-width:0;color:var(--ink-soft);}.custom-style label output{color:var(--ink-muted);font-size:12px;}
.custom-style .custom-check{display:flex;align-items:center;gap:8px;}.custom-check input{width:16px;height:16px;}
.custom-color{display:flex;align-items:center;gap:8px;min-width:0;}.custom-color input[type=color]{width:36px;height:32px;padding:2px;background:var(--surface-sunk);border:1px solid var(--line);border-radius:6px;flex:none;}.custom-color select{flex:1;min-width:0;}.custom-color button{font-size:12px;white-space:nowrap;color:var(--seal);}
.custom-style select,.custom-color select{border:1px solid var(--line);background:var(--surface-sunk);color:var(--ink);border-radius:6px;padding:6px 10px;min-height:32px;}
.custom-style input[type=range]{width:100%;accent-color:var(--seal);}.custom-style fieldset{border:0;padding:0;margin:0;display:grid;gap:16px;min-width:0;}.custom-style fieldset:disabled{opacity:.5;}.custom-reset{font-size:12px;text-align:left;color:var(--seal);}.custom-color-error{color:var(--brick);font-size:12px;}
</style>
