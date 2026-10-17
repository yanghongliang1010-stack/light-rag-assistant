<script setup>
import { computed,ref } from "vue";

import {
  ledColorOptions,
  applyAppearanceSettings,saveAppearanceSettings,
  setLedColor,
  activeAppearanceMedia,
  appearanceMediaOptions,
  appearanceState,
  closeAppearance,
  resetAppearance,
  setBackground,
  setBackgroundOpacity,
  setCustomAppearanceMedia,
  setSurfaceOpacity,
} from "../state/appearance.js";
import AppearanceCustomization from './AppearanceCustomization.vue';
import {customizationState} from '../state/style-customization.js';
const saving=ref(false);
async function saveSettings(){if(saving.value)return;saving.value=true;try{await saveAppearanceSettings();notify("设置已保存，刷新后仍然保留。","success");}catch(error){notify(error.message||"设置保存失败，请重试。","error");}finally{saving.value=false;}}
function applySettings(){applyAppearanceSettings();notify("设置已应用。","success");closeAppearance();}
const activePanel=ref('led');
const panels=[{id:'led',label:'跑马灯'},{id:'style',label:'全局样式'},{id:'module',label:'单模块'},{id:'background',label:'背景'}];
function moveTab(event){if(!['ArrowLeft','ArrowRight'].includes(event.key))return;event.preventDefault();const index=panels.findIndex(item=>item.id===activePanel.value),next=(index+(event.key==='ArrowRight'?1:-1)+panels.length)%panels.length;activePanel.value=panels[next].id;event.currentTarget.querySelectorAll('[role=tab]')[next]?.focus();}
import { notify } from "../state/app.js";
import AppIcon from "./ui/AppIcon.vue";
import AppDialog from "./ui/AppDialog.vue";

const surfaceDescription = computed(
  () => `导航、顶栏和内容底板为 ${appearanceState.surfaceOpacity}% 不透明；文字与图标保持 100% 清晰。`,
);

function uploadBackground(event) {
  const file = event.target.files?.[0];
  event.target.value = "";
  if (!file) return;
  if (file.size > 100 * 1024 * 1024) {
    notify("本机背景文件不能超过 100 MB。", "error");
    return;
  }
  if (!setCustomAppearanceMedia(file)) {
    notify("请选择图片或视频文件。", "error");
    return;
  }
  notify("背景已预览；点击保存设置可在刷新后保留，不会上传服务器。", "success");
}
</script>

<template>
  <AppDialog :open="appearanceState.drawerOpen" title="全局外观" width="480px" @close="closeAppearance">
  <div class="appearance" aria-label="全局外观设置">
    <nav class="appearance__tabs" role="tablist" aria-label="外观设置分类" @keydown="moveTab"><button v-for="item in panels" :key="item.id" role="tab" type="button" :aria-selected="activePanel===item.id" :tabindex="activePanel===item.id?0:-1" @click="activePanel=item.id">{{item.label}}</button></nav>
    <AppearanceCustomization :panel="activePanel"/>
    <section v-show="activePanel==='led'" class="appearance__led" aria-labelledby="appearance-led-heading">
      <h3 id="appearance-led-heading">LED 跑马灯颜色</h3>
      <p>输入框、选择框和各业务模块的细边缘反馈，选择后立即生效。</p>
      <div class="appearance__led-colors" aria-label="跑马灯颜色">
        <button v-for="option in ledColorOptions" :key="option.value" type="button" :aria-pressed="!customizationState.customLedColor&&appearanceState.ledColor===option.value" :style="{'--swatch':option.color}" @click="setLedColor(option.value)"><i aria-hidden="true"></i><span>{{option.label}}</span></button>
      </div>
      <div class="appearance__led-preview" aria-label="跑马灯效果预览">细边缘效果预览<span aria-hidden="true"></span></div>
      <small>颜色偏好保存在当前浏览器，刷新后保留。</small>
    </section>
    <div v-show="activePanel==='background'">
    <label class="appearance__range">
      <span><strong>界面底板不透明度</strong><output>{{ appearanceState.surfaceOpacity }}%</output></span>
      <input
        type="range"
        min="18"
        max="100"
        step="1"
        :value="appearanceState.surfaceOpacity"
        @input="setSurfaceOpacity($event.target.value)"
      />
    </label>

    <label class="appearance__range">
      <span><strong>背景图片不透明度</strong><output>{{ appearanceState.backgroundOpacity }}%</output></span>
      <input
        type="range"
        min="0"
        max="100"
        step="1"
        :value="appearanceState.backgroundOpacity"
        @input="setBackgroundOpacity($event.target.value)"
      />
    </label>

    <section class="appearance__clarity">
      <p><strong>文字始终清晰</strong><AppIcon name="info" :size="15" /></p>
      <span>{{ surfaceDescription }}</span>
    </section>

    <div class="appearance__preview">
      <video v-if="activeAppearanceMedia.type === 'video'" :src="activeAppearanceMedia.src" autoplay muted loop playsinline />
      <img v-else-if="activeAppearanceMedia.type === 'image'" :src="activeAppearanceMedia.src" :alt="activeAppearanceMedia.label" />
      <div v-else class="appearance__scene" :style="{ background: activeAppearanceMedia.color }"></div>
      <span>{{ activeAppearanceMedia.label }}</span>
    </div>

    <div class="appearance__choices" aria-label="选择全局背景">
      <button
        v-for="option in appearanceMediaOptions"
        :key="option.value"
        type="button"
        :class="{ 'is-active': appearanceState.backgroundId === option.value }"
        :aria-pressed="appearanceState.backgroundId === option.value"
        @click="setBackground(option.value)"
      >
        <span class="appearance__swatch" :style="{ background: option.color }"></span>
        <span>{{ option.label }}</span>
      </button>
    </div>

    <label class="appearance__upload">
      <AppIcon name="import" :size="17" />
      <span>更换背景图片或视频</span>
      <input type="file" accept="image/*,video/*" @change="uploadBackground" />
    </label>

    </div>
    <p class="appearance__save-help">调整时实时预览；应用设置可返回工作台，保存设置可保留上传背景。</p>
    <div class="appearance__save-actions"><button type="button" :disabled="saving" @click="saveSettings">{{saving?"保存中…":"保存设置"}}</button><button type="button" :disabled="saving" @click="applySettings">应用设置</button></div>
    <button class="appearance__reset" type="button" @click="resetAppearance">恢复默认外观</button>
  </div>
  </AppDialog>
</template>

<style scoped>
.appearance__save-actions{display:flex;gap:12px;justify-content:flex-end;position:sticky;bottom:0;background:var(--surface);padding:12px 0;z-index:2;}
.appearance__save-actions button{padding:8px 16px;border:1px solid var(--seal-line);border-radius:8px;color:var(--seal);font-size:13px;}
.appearance__save-actions button:last-child{background:var(--seal-solid);color:var(--seal-ink);}.appearance__save-help{font-size:12px;color:var(--ink-muted);line-height:1.6;}
.appearance__tabs{display:flex;gap:16px;border-bottom:1px solid var(--line);margin-bottom:12px;overflow-x:auto;}
.appearance__tabs button{font-size:13px;padding:10px 0;white-space:nowrap;color:var(--ink-muted);border-bottom:2px solid transparent;}
.appearance__tabs button[aria-selected=true]{color:var(--seal);border-bottom-color:var(--seal);}

.appearance__led {padding:4px 0 20px;border-bottom:1px solid var(--line);}
.appearance__led h3 {font-size:15px;margin:0 0 8px;font-weight:600;}
.appearance__led p,.appearance__led small {font-size:12px;color:var(--ink-muted);line-height:1.6;}
.appearance__led-colors {display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin:16px 0;}
.appearance__led-colors button {display:flex;flex-direction:column;align-items:center;gap:6px;padding:8px 4px;border:1px solid transparent;border-radius:6px;font-size:11px;color:var(--ink-muted);}
.appearance__led-colors button[aria-pressed="true"] {border-color:var(--swatch);color:var(--ink);background:var(--surface-hover);}
.appearance__led-colors button:hover {background:var(--surface-hover);}
.appearance__led-colors i {width:18px;height:18px;border-radius:50%;background:var(--swatch);}
.appearance__led-preview {position:relative;text-align:center;padding:14px 12px;border:1px solid var(--line);border-radius:8px;background:var(--surface-sunk);font-size:13px;color:var(--ink-soft);margin-bottom:10px;}
.appearance__led-preview span {position:absolute;inset:-1px;border-radius:inherit;padding:1px;pointer-events:none;background:conic-gradient(from var(--composer-led-angle),transparent 0deg 280deg,var(--interaction-led-color,#e7c98a) 340deg,transparent 360deg);-webkit-mask:linear-gradient(#000 0 0) content-box,linear-gradient(#000 0 0);-webkit-mask-composite:xor;mask:linear-gradient(#000 0 0) content-box,linear-gradient(#000 0 0);mask-composite:exclude;animation:composer-led-travel 7s linear infinite;}
@media(prefers-reduced-motion:reduce){.appearance__led-preview span{animation:none;}}

.appearance__scene { width: 100%; height: 100%; }
.appearance__swatch { display: block !important; width: 100%; height: 42px; border-radius: 5px; border: 1px solid var(--line); }
.appearance { min-width: 0; color: var(--ink); }

.appearance__head,
.appearance__range > span,
.appearance__clarity p {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.appearance__head {
  padding-bottom: 14px;
  border-bottom: 1px solid var(--line);
}

.appearance__head h2 {
  font-family: var(--font-sans);
  font-size: 22px;
  font-weight: 760;
}

.appearance__head button {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: 9px;
}

.appearance__head button:hover {
  background: rgb(255 255 255 / 0.45);
}

.appearance__range {
  display: grid;
  gap: 15px;
  padding: 19px 0 18px;
  border-bottom: 1px solid var(--line);
}

.appearance__range strong,
.appearance__range output {
  color: var(--ink);
  font-size: 15px;
  font-weight: 680;
}

.appearance__range input {
  width: 100%;
  accent-color: var(--seal);
}

.appearance__clarity {
  display: grid;
  gap: 11px;
  padding: 18px 0 14px;
}

.appearance__clarity p {
  justify-content: flex-start;
  margin: 0;
  font-size: 15px;
}

.appearance__clarity span {
  display: block;
  padding: 13px;
  border-radius: 10px;
  background: rgb(255 255 255 / 0.38);
  color: var(--ink-soft);
  font-size: 13px;
  line-height: 1.55;
}

.appearance__preview {
  position: relative;
  height: 112px;
  overflow: hidden;
  border-radius: 10px;
  background: rgb(255 255 255 / 0.4);
}

.appearance__preview img,
.appearance__preview video {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.appearance__preview > span {
  position: absolute;
  right: 8px;
  bottom: 8px;
  padding: 4px 8px;
  border-radius: 999px;
  background: rgb(35 25 18 / 0.72);
  color: white;
  font-size: 11px;
}

.appearance__choices {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 7px;
  margin-top: 10px;
}

.appearance__choices button {
  min-width: 0;
  padding: 4px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--surface-warm);
}

.appearance__choices button.is-active {
  border-color: var(--seal);
  box-shadow: inset 0 0 0 1px var(--seal);
}

.appearance__choices img {
  width: 100%;
  height: 42px;
  border-radius: 5px;
  object-fit: cover;
}

.appearance__choices span {
  display: block;
  overflow: hidden;
  margin-top: 3px;
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.appearance__upload,
.appearance__reset {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 100%;
  min-height: 42px;
  margin-top: 11px;
  border: 1px solid var(--line);
  border-radius: 9px;
  background: var(--surface-warm);
  color: var(--ink-soft);
  cursor: pointer;
  font-size: 13px;
  font-weight: 620;
}

.appearance__upload input {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  opacity: 0;
}

.appearance__reset {
  color: var(--seal-deep);
}

</style>
