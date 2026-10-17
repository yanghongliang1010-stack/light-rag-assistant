/** Shared pointer, Escape and navigation dismissal for workspace popovers. */
import {onMounted,onBeforeUnmount} from 'vue';
export function usePopoverDismiss(element,close) {
  function dismiss(event){if(event.type==='keydown'&&event.key!=='Escape')return;if(event.type==='pointerdown'&&element.value?.contains(event.target))return;close();}
  onMounted(()=>{document.addEventListener('pointerdown',dismiss);document.addEventListener('keydown',dismiss);window.addEventListener('qa-core:workspace-navigation',dismiss);});
  onBeforeUnmount(()=>{document.removeEventListener('pointerdown',dismiss);document.removeEventListener('keydown',dismiss);window.removeEventListener('qa-core:workspace-navigation',dismiss);});
}
