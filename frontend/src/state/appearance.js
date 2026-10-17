/**
 * 全局外观状态：只保存本机界面偏好，不保存账号、业务数据或上传素材正文。
 * 背景素材与界面底板使用独立透明度，文字和图标始终保持 100% 不透明。
 */
import { computed, reactive } from "vue";
import {resetCustomization,setCustomization,applyCustomization} from "./style-customization.js";

import {saveAppearanceMedia,loadAppearanceMedia,clearAppearanceMedia} from "./appearance-media.js";
let customFile=null;
const STORAGE_KEY = "qa-core-global-appearance-v3";
const DEFAULTS = Object.freeze({
  backgroundId: "dashboard-charcoal",
  backgroundOpacity: 100,
  surfaceOpacity: 100,
  ledColor: "gold",
});

export const appearanceMediaOptions = Object.freeze([
  { value:'dashboard-charcoal',label:'深色工作台',type:'color',src:'',color:'#2a2e31' },
  { value: "warm-watercolor", label: "暖日山色", type: "image", src: "/static/backgrounds/warm-watercolor-v1.png", color: "#f6e6cc" },
  { value: "warm-sand", label: "杏色纸纹", type: "color", src: "", color: "#f5e5d2" },
  { value: "warm-rose", label: "玫瑰暮色", type: "color", src: "", color: "#edd8cf" },
]);

/** LED只影响交互边缘，和主题／告警色分开。 */
export const ledColorOptions=Object.freeze([
 {value:'gold',label:'暖金',color:'#e7c98a'},
 {value:'copper',label:'铜色',color:'#d49b7a'},
 {value:'orange',label:'琥珀橙',color:'#ffad66'},
 {value:'coral',label:'珊瑚红',color:'#ff8d82'},
 {value:'rose',label:'玫瑰粉',color:'#f19ec2'},
 {value:'purple',label:'柔紫',color:'#c5acff'},
 {value:'blue',label:'晴蓝',color:'#8cbfff'},
 {value:'cyan',label:'冰青',color:'#7bdde5'},
 {value:'green',label:'薄荷绿',color:'#9ad6b1'},
 {value:'white',label:'珍珠白',color:'#eee6da'},
]);

function clamp(value, fallback) {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? Math.min(100, Math.max(0, parsed)) : fallback;
}

function loadStoredAppearance() {
  if (typeof window === "undefined") return DEFAULTS;
  try {
    const stored = JSON.parse(window.localStorage.getItem(STORAGE_KEY) || "{}");
    const knownBackground = stored.backgroundId === "custom" || appearanceMediaOptions.some((item) => item.value === stored.backgroundId);
    return {
      backgroundId: knownBackground ? stored.backgroundId : DEFAULTS.backgroundId,
      backgroundOpacity: clamp(stored.backgroundOpacity, DEFAULTS.backgroundOpacity),
      surfaceOpacity: clamp(stored.surfaceOpacity, DEFAULTS.surfaceOpacity),
      ledColor: ledColorOptions.some(option=>option.value===stored.ledColor)?stored.ledColor:DEFAULTS.ledColor,
    };
  } catch {
    return DEFAULTS;
  }
}

const stored = loadStoredAppearance();

export const appearanceState = reactive({
  drawerOpen: false,
  backgroundId: stored.backgroundId,
  backgroundOpacity: stored.backgroundOpacity,
  surfaceOpacity: stored.surfaceOpacity,
  ledColor: stored.ledColor,
  customMediaName: "",
  customMediaType: "image",
  customMediaUrl: "",
});

export const activeAppearanceMedia = computed(() => {
  if (appearanceState.backgroundId === "custom" && appearanceState.customMediaUrl) {
    return {
      value: "custom",
      label: appearanceState.customMediaName || "自定义素材",
      type: appearanceState.customMediaType,
      src: appearanceState.customMediaUrl,
    };
  }
  return (
    appearanceMediaOptions.find((item) => item.value === appearanceState.backgroundId) ||
    appearanceMediaOptions[0]
  );
});

function persist() {
  if (typeof window === "undefined") return;
  // 原custom背景刷新回默认；素材现单独存入IndexedDB。
  const backgroundId = appearanceState.backgroundId;
  try {
    window.localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({
        backgroundId,
        backgroundOpacity: appearanceState.backgroundOpacity,
        surfaceOpacity: appearanceState.surfaceOpacity,
        ledColor: appearanceState.ledColor,
      }),
    );
  } catch {
    return false;
  }
  return true;
}

function applyCssVariables() {
  if (typeof document === "undefined") return;
  document.documentElement.dataset.appearanceMedia = activeAppearanceMedia.value.type === "color" ? "color" : "media";
  document.documentElement.style.setProperty("--interaction-led-color",(ledColorOptions.find(option=>option.value===appearanceState.ledColor)||ledColorOptions[0]).color);
  document.documentElement.style.setProperty(
    "--app-background-opacity",
    String(appearanceState.backgroundOpacity / 100),
  );
  document.documentElement.style.setProperty(
    "--app-surface-alpha",
    String(appearanceState.surfaceOpacity / 100),
  );
}

export function setLedColor(value) {
  if(!ledColorOptions.some(option=>option.value===value))return;
  setCustomization('customLedColor','');
  appearanceState.ledColor=value;
  applyCssVariables();persist();
}

export function setBackground(value) {
  if (!appearanceMediaOptions.some((item) => item.value === value)) return;
  appearanceState.backgroundId = value;
  if(activeAppearanceMedia.value.type!=="color")appearanceState.surfaceOpacity=Math.min(appearanceState.surfaceOpacity,75);
  applyCssVariables();
  persist();
}

export function setBackgroundOpacity(value) {
  appearanceState.backgroundOpacity = clamp(value, DEFAULTS.backgroundOpacity);
  applyCssVariables();
  persist();
}

export function setSurfaceOpacity(value) {
  appearanceState.surfaceOpacity = clamp(value, DEFAULTS.surfaceOpacity);
  applyCssVariables();
  persist();
}

export function setCustomAppearanceMedia(file) {
  if (!file || (!file.type.startsWith("image/") && !file.type.startsWith("video/"))) return false;
  if (appearanceState.customMediaUrl) URL.revokeObjectURL(appearanceState.customMediaUrl);
  customFile=file;
  appearanceState.customMediaUrl = URL.createObjectURL(file);
  appearanceState.customMediaName = file.name;
  appearanceState.customMediaType = file.type.startsWith("video/") ? "video" : "image";
  appearanceState.backgroundId = "custom";
  appearanceState.surfaceOpacity=Math.min(appearanceState.surfaceOpacity,75);
  applyCssVariables();
  return true;
}

export function applyAppearanceSettings(){applyCssVariables();applyCustomization();}
export async function saveAppearanceSettings(){
 if(appearanceState.backgroundId==="custom"){if(!customFile)throw new Error("请重新选择要保存的背景文件。");await saveAppearanceMedia(customFile);}
 if(!persist())throw new Error("浏览器存储不可用，设置已应用但未保存。");
 applyAppearanceSettings();
}
let mediaRevision=0;
export async function restoreAppearanceMedia(){
 const revision=++mediaRevision;
 if(appearanceState.backgroundId!=="custom")return;
 try{const saved=await loadAppearanceMedia();if(revision!==mediaRevision||customFile||appearanceState.backgroundId!=="custom")return;
 if(saved?.file){customFile=saved.file;appearanceState.customMediaUrl=URL.createObjectURL(saved.file);appearanceState.customMediaName=saved.name;appearanceState.customMediaType=saved.type.startsWith("video/")?"video":"image";applyCssVariables();}
 else{appearanceState.backgroundId=DEFAULTS.backgroundId;applyCssVariables();}
 }catch{appearanceState.backgroundId=DEFAULTS.backgroundId;applyCssVariables();}
}

export function resetAppearance() {
  mediaRevision++;customFile=null;
  if(appearanceState.customMediaUrl)URL.revokeObjectURL(appearanceState.customMediaUrl);
  appearanceState.customMediaUrl="";appearanceState.customMediaName="";
  clearAppearanceMedia().catch(()=>{});
  resetCustomization();
  appearanceState.ledColor = DEFAULTS.ledColor;
  appearanceState.backgroundId = DEFAULTS.backgroundId;
  appearanceState.backgroundOpacity = DEFAULTS.backgroundOpacity;
  appearanceState.surfaceOpacity = DEFAULTS.surfaceOpacity;
  applyCssVariables();
  persist();
}

export function openAppearance() {
  appearanceState.drawerOpen = true;
}

export function closeAppearance() {
  appearanceState.drawerOpen = false;
}

export function disposeAppearance() {
  if (!appearanceState.customMediaUrl) return;
  URL.revokeObjectURL(appearanceState.customMediaUrl);
  appearanceState.customMediaUrl = "";
}

applyCssVariables();

restoreAppearanceMedia();
