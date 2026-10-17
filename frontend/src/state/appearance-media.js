/** 背景文件留在本机IndexedDB；复用项目Dexie，按需加载不扩大首页包。 */
let database;
async function db(){
 if(!database)database=import('dexie').then(({default:Dexie})=>{const instance=new Dexie('qa-core-appearance-media-v1');instance.version(1).stores({media:'id'});return instance;});
 return database;
}
export async function saveAppearanceMedia(file){await (await db()).media.put({id:'background',file,name:file.name||'自定义背景',type:file.type});}
export async function loadAppearanceMedia(){return (await db()).media.get('background');}
export async function clearAppearanceMedia(){await (await db()).media.delete('background');}
