/** 明确选择的平台展示；不因HTTP错误开启。 */
import {reactive} from 'vue';
function initial(){try{const query=new URLSearchParams(globalThis.location?.search||'');if(query.has('showcase'))return query.get('showcase')==='1';return sessionStorage.getItem('qa-core-platform-showcase')==='true';}catch{return false;}}
export const presentationState=reactive({enabled:initial(),switching:false});
export function setPresentationEnabled(enabled){presentationState.enabled=Boolean(enabled);try{sessionStorage.setItem('qa-core-platform-showcase',String(presentationState.enabled));const url=new URL(location.href);if(presentationState.enabled)url.searchParams.set('showcase','1');else url.searchParams.delete('showcase');history.replaceState(null,'',url);}catch{}}
export function conversationStorageKey(key){return presentationState.enabled?'qa-core-showcase:'+key:key;}
