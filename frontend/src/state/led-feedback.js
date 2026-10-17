/** 全局细边缘反馈：装饰层不参与布局，不修改输入、选项或点击行为。 */
import {ledSettingsFor} from './style-customization.js';
export function installLedFeedback() {
  const inputSelector='input:not([type="checkbox"]):not([type="radio"]):not([type="range"]):not([type="file"]):not([type="color"]):not([type="hidden"]):not([type="submit"]):not([type="button"]):not([type="reset"]),select,textarea';
  // 原只覆盖监控：const monitorSelector='.dashboard-page .metric,.dashboard-page .dash__dependency,.dashboard-page button,.dashboard-page summary';
  const monitorSelector='.workbench-root :is(.card,.metric,.dash__dependency,.creative-section,.overview-card,.flow-node,.asset-grid>article,.product-dossier,button,summary,tbody tr)';
  let focused=null, hovered=null;
  function decorate(target,field=false){
    const layer=document.createElement('span');layer.className='led-outline';layer.dataset.ledKind=field?'field':'region';layer.setAttribute('aria-hidden','true');
    const dialog=target.closest('dialog');(dialog||document.body).append(layer);
    if(field)target.classList.add('led-field-active');
    let timer;
    function update(){
      const rect=target.getBoundingClientRect(),style=getComputedStyle(target),settings=ledSettingsFor(target);
      if(!settings.enabled){layer.style.display='none';if(field&&target.classList.contains('led-field-active'))target.classList.remove('led-field-active');return;}
      if(field&&!target.classList.contains('led-field-active'))target.classList.add('led-field-active');
      layer.style.padding=`${settings.width}px`;layer.style.animationDuration=`${settings.speed}s`;layer.style.opacity=String(settings.opacity);
      if(!target.isConnected||!rect.width||!rect.height){layer.style.display='none';return;}
      layer.style.display='block';
      // 原生dialog在顶层且可能带transform，装饰层使用其局部坐标。
      const host=dialog?.getBoundingClientRect();
      layer.style.position=dialog?'absolute':'fixed';
      layer.style.left=`${dialog?rect.left-host.left-dialog.clientLeft+dialog.scrollLeft:rect.left}px`;
      layer.style.top=`${dialog?rect.top-host.top-dialog.clientTop+dialog.scrollTop:rect.top}px`;
      layer.style.width=`${rect.width}px`;layer.style.height=`${rect.height}px`;layer.style.borderRadius=style.borderRadius;
      const invalid=target.getAttribute('aria-invalid')==='true'||target.closest('.field.is-invalid');
      layer.style.setProperty('--led-color',invalid?(style.getPropertyValue('--brick').trim()||'#edaaaa'):settings.color||style.getPropertyValue('--effective-led-color').trim()||style.getPropertyValue('--interaction-led-color').trim()||'#e7c98a');
    }
    const resize=new ResizeObserver(update);resize.observe(target);
    const attributes=new MutationObserver(update);attributes.observe(target,{attributes:true,attributeFilter:['aria-invalid','class','disabled']});
    update();timer=setTimeout(update,350);
    return{target,update,remove(){clearTimeout(timer);resize.disconnect();attributes.disconnect();layer.remove();if(field)target.classList.remove('led-field-active');}};
  }
  function focus(event){
    focused?.remove();focused=null;
    const target=event.target;
    if(target instanceof HTMLElement&&target.closest('.app-root')&&target.matches(inputSelector)&&!target.disabled&&!target.closest('.chat__composer-shell'))focused=decorate(target,true);
  }
  function blur(event){if(focused?.target===event.target){focused.remove();focused=null;}}
  function hover(event){
    const target=event.target instanceof Element?event.target.closest(monitorSelector):null;
    if(target===hovered?.target)return;
    hovered?.remove();hovered=null;
    if(target&&!target.disabled)hovered=decorate(target);
  }
  function leave(event){if(hovered&&!hovered.target.contains(event.relatedTarget)){hovered.remove();hovered=null;}}
  const update=()=>{focused?.update();hovered?.update();};
  const theme=new MutationObserver(update);theme.observe(document.documentElement,{attributes:true,attributeFilter:['data-theme','style']});
  document.addEventListener('focusin',focus);document.addEventListener('focusout',blur);
  document.addEventListener('pointerover',hover);document.addEventListener('pointerout',leave);
  window.addEventListener('qa-core:led-preferences',update);
  window.addEventListener('resize',update);window.addEventListener('scroll',update,true);
  const dispose=()=>{focused?.remove();hovered?.remove();theme.disconnect();window.removeEventListener('qa-core:led-preferences',update);document.removeEventListener('focusin',focus);document.removeEventListener('focusout',blur);document.removeEventListener('pointerover',hover);document.removeEventListener('pointerout',leave);window.removeEventListener('resize',update);window.removeEventListener('scroll',update,true);};
  return dispose;
}
