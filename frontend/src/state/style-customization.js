/** 本机样式偏好：只接受白名单字段与合法颜色，不执行任意CSS／HTML。 */
import {reactive} from 'vue';
const KEY='qa-core-style-customization-v1';
export const MODULE_IDS=['overview','question','catalog','creative','assets','creativeFlows','ads','knowledge','import','tasks','studio','dashboard','feedback','profile','accounts'];
const defaults={themeColor:'',customLedColor:'',ledEnabled:true,ledSpeed:7,ledWidth:1,ledOpacity:.85,density:'compact',fontSize:14,radius:8,spacing:24,panelStyle:'open',moduleLed:{}};
const hex=value=>typeof value==='string'&&/^#[0-9a-f]{6}$/i.test(value)?value.toLowerCase():'';
const number=(value,min,max,fallback)=>Number.isFinite(Number(value))?Math.min(max,Math.max(min,Number(value))):fallback;
function normalize(value={}){
 if(!value||typeof value!=='object')value={};
 const modules={};
 for(const id of MODULE_IDS){const item=value.moduleLed?.[id];if(!item||typeof item!=='object'||!item.override)continue;modules[id]={override:true,enabled:item.enabled!==false,color:hex(item.color),speed:number(item.speed,3,20,7),width:number(item.width,1,3,1),opacity:number(item.opacity,.2,1,.85)};}
 return{themeColor:hex(value.themeColor),customLedColor:hex(value.customLedColor),ledEnabled:value.ledEnabled!==false,ledSpeed:number(value.ledSpeed,3,20,7),ledWidth:number(value.ledWidth,1,3,1),ledOpacity:number(value.ledOpacity,.2,1,.85),density:['compact','comfortable'].includes(value.density)?value.density:'compact',fontSize:number(value.fontSize,12,16,14),radius:number(value.radius,0,16,8),spacing:number(value.spacing,8,32,24),panelStyle:value.panelStyle==='panel'?'panel':'open',moduleLed:modules};
}
function load(){try{return normalize(JSON.parse(localStorage.getItem(KEY)||'{}'));}catch{return normalize();}}
export const customizationState=reactive(load());
function persist(){try{localStorage.setItem(KEY,JSON.stringify(customizationState));}catch{}}
function foreground(color){const rgb=color.slice(1).match(/../g).map(v=>parseInt(v,16)/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);const luminance=rgb[0]*.2126+rgb[1]*.7152+rgb[2]*.0722;return luminance>.179?'#1b1310':'#ffffff';}
export function ledSettingsFor(target){const id=target?.closest('[data-workspace-view],[data-led-module]')?.getAttribute('data-workspace-view')||target?.closest('[data-led-module]')?.dataset.ledModule;const local=customizationState.moduleLed[id];return local?.override?{...local,color:local.color||customizationState.customLedColor}:{enabled:customizationState.ledEnabled,color:customizationState.customLedColor,speed:customizationState.ledSpeed,width:customizationState.ledWidth,opacity:customizationState.ledOpacity};}
export function applyCustomization(){
 if(typeof document==='undefined')return;
 const root=document.documentElement, state=customizationState;
 if(state.customLedColor)root.style.setProperty('--custom-led-color',state.customLedColor);else root.style.removeProperty('--custom-led-color');
 for(const [key,value]of Object.entries({'--user-led-speed':`${state.ledSpeed}s`,'--user-led-width':`${state.ledWidth}px`,'--user-led-opacity':state.ledOpacity,'--user-led-visible':state.ledEnabled?1:0,'--user-control-height':state.density==='compact'?'32px':'36px','--user-font-size':`${state.fontSize}px`,'--user-radius':`${state.radius}px`,'--user-spacing':`${state.spacing}px`}))root.style.setProperty(key,String(value));
 root.dataset.panelStyle=state.panelStyle;
 const accentKeys=['--seal','--seal-deep','--seal-solid','--seal-ink','--seal-hover-ink','--seal-wash','--seal-line'];
 for(const workspace of document.querySelectorAll('.workbench-root')){
  if(state.themeColor){const ink=foreground(state.themeColor);for(const key of ['--seal','--seal-deep','--seal-solid'])workspace.style.setProperty(key,state.themeColor);workspace.style.setProperty('--seal-ink',ink);workspace.style.setProperty('--seal-hover-ink',ink);workspace.style.setProperty('--seal-wash',`color-mix(in srgb,${state.themeColor} 15%,var(--surface))`);workspace.style.setProperty('--seal-line',`color-mix(in srgb,${state.themeColor} 60%,var(--line))`);}else for(const key of accentKeys)workspace.style.removeProperty(key);
 }
 for(const panel of document.querySelectorAll('[data-workspace-view]')){
  const settings=ledSettingsFor(panel);
  panel.style.setProperty('--module-led-color',settings.color||'var(--effective-led-color)');panel.style.setProperty('--module-led-speed',`${settings.speed}s`);panel.style.setProperty('--module-led-width',`${settings.width}px`);panel.style.setProperty('--module-led-opacity',settings.opacity);panel.style.setProperty('--module-led-visible',settings.enabled?1:0);
 }
 window.dispatchEvent(new Event('qa-core:led-preferences'));
}
export function setCustomization(key,value){if(!(key in defaults)||key==='moduleLed')return;Object.assign(customizationState,normalize({...customizationState,[key]:value}));applyCustomization();persist();}
export function setModuleLed(id,key,value){if(!MODULE_IDS.includes(id))return;const previous=customizationState.moduleLed[id]||{override:true,enabled:customizationState.ledEnabled,color:customizationState.customLedColor,speed:customizationState.ledSpeed,width:customizationState.ledWidth,opacity:customizationState.ledOpacity};Object.assign(customizationState,normalize({...customizationState,moduleLed:{...customizationState.moduleLed,[id]:{...previous,[key]:value}}}));applyCustomization();persist();}
export function resetModuleLed(id){if(!MODULE_IDS.includes(id))return;delete customizationState.moduleLed[id];applyCustomization();persist();}
export function resetCustomization(){Object.assign(customizationState,normalize());applyCustomization();persist();}
export function initializeCustomization(){applyCustomization();let frame;const observer=new MutationObserver(records=>{if(!records.some(record=>[...record.addedNodes].some(node=>node.nodeType===1&&(node.matches?.('.workbench-root,[data-workspace-view]')||node.querySelector?.('.workbench-root,[data-workspace-view]')))))return;cancelAnimationFrame(frame);frame=requestAnimationFrame(applyCustomization);});observer.observe(document.body,{childList:true,subtree:true});return()=>{observer.disconnect();cancelAnimationFrame(frame);};}
