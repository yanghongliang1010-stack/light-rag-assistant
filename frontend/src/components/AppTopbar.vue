<script setup>
import {computed,nextTick,onBeforeUnmount,onMounted,ref,watch} from 'vue';
import {appState,pageTitle,authLabel,isSignedIn,notify,performLogout,setView,openStudioSection} from '../state/app.js';
import {navigationForRole} from '../state/account-access.js';
import {WORKSPACE_NAVIGATION} from '../state/labels.js';
import {themeState,applyThemePreference} from '../state/account-preferences.js';
import {openAppearance} from '../state/appearance.js';
import {getSessionOverviewService} from '../services/overview/index.js';
import DashboardIcon from './ui/DashboardIcon.vue';
import {dashboardAsset} from '../state/dashboard-assets.js';
import {usePopoverDismiss} from '../state/popover.js';
const root=ref(null),menu=ref(''),query=ref(''),notifications=ref([]),noticeError=ref(''),cartCount=ref(null);
const service=getSessionOverviewService(appState.authEpoch);
usePopoverDismiss(root,()=>menu.value='');
// 原快捷入口未按账号角色过滤。
const navItems=computed(()=>navigationForRole(WORKSPACE_NAVIGATION,appState.accountRole).flatMap(group=>group.items));
const unread=computed(()=>notifications.value.filter(item=>!item.read).length);
function toggle(name){menu.value=menu.value===name?'':name;}
function search(){if(appState.view==='overview')window.dispatchEvent(new CustomEvent('qa-core:overview-search',{detail:{query:query.value}}));else appState.paletteOpen=true;}
function navigate(item){menu.value='';item.section?openStudioSection(item.section):setView(item.view);}
function theme(value){applyThemePreference(value,{persist:true});menu.value='';}
async function readNotice(item){try{const result=await service.markNotificationRead(item.id);notifications.value=result.items;}catch(error){noticeError.value=error.message;}}
async function pendingOrders(){setView('overview');await nextTick();window.dispatchEvent(new CustomEvent('qa-core:overview-action',{detail:{action:'unpaid'}}));menu.value='';}
async function logout(){menu.value='';try{await performLogout();notify('已退出登录。','info');}catch(error){notify(error.message,'error');}}
async function refreshDemonstration(){const [notices,orders]=await Promise.allSettled([service.listNotifications(),service.listOrders({status:'unpaid',page:1,pageSize:1})]);if(notices.status==='fulfilled')notifications.value=notices.value.items;else noticeError.value=notices.reason.message;if(orders.status==='fulfilled')cartCount.value=orders.value.total;}
watch(()=>appState.view,()=>{menu.value='';query.value='';});
onMounted(async()=>{
 window.addEventListener('qa-core:overview-orders-changed',refreshDemonstration);await refreshDemonstration();
});
onBeforeUnmount(()=>{window.removeEventListener('qa-core:overview-orders-changed',refreshDemonstration);});
</script>
<!-- 原全局购物车式顶栏，注释保留。
<template>
 <div ref="root" class="retail-topbar">
  <form class="retail-topbar__search" role="search" @submit.prevent="search"><DashboardIcon name="search" :size="21" /><input v-model="query" :aria-label="appState.view==='overview'?'搜索演示订单或渠道':'搜索页面或操作'" :placeholder="appState.view==='overview'?'搜索订单、渠道…':'搜索页面或操作…'" type="search" @input="appState.view==='overview'&&search()" /><button v-if="query" type="button" aria-label="清除搜索" @click="query='';search()"><DashboardIcon name="close" :size="14" /></button></form>
  <div class="retail-topbar__actions">
   <div class="dashboard-popover-wrap topbar-theme"><button class="retail-topbar__button" aria-label="选择界面主题" :aria-expanded="menu==='theme'" @click="toggle('theme')"><DashboardIcon :name="themeState.resolved==='dark'?'sun':'moon'" :size="24" weight="fill" /></button><section v-if="menu==='theme'" class="dashboard-popover topbar__popover" aria-label="界面主题"><strong>界面主题</strong><button @click="theme('dark')"><DashboardIcon name="moon" />深色工作台</button><button @click="theme('light')"><DashboardIcon name="sun" />浅色工作台</button><button @click="theme('system')"><DashboardIcon name="sliders" />跟随系统</button><button @click="openAppearance();menu=''"><DashboardIcon name="sliders" />界面外观设置</button></section></div>
   <div class="dashboard-popover-wrap"><button class="retail-topbar__button retail-topbar__apps" aria-label="工作区快捷入口" :aria-expanded="menu==='apps'" @click="toggle('apps')"><DashboardIcon name="grid" :size="23" weight="fill" /></button><section v-if="menu==='apps'" class="dashboard-popover retail-topbar__app-menu" aria-label="快捷入口"><button v-for="item in navItems" :key="item.label" @click="navigate(item)"><DashboardIcon :name="item.icon" :size="18" />{{item.label}}</button></section></div>
   <div class="dashboard-popover-wrap"><button class="retail-topbar__button retail-topbar__notification" aria-label="查看通知" :aria-expanded="menu==='notifications'" @click="toggle('notifications')"><DashboardIcon name="bell" :size="21" /><i v-if="unread"></i></button><section v-if="menu==='notifications'" class="dashboard-popover retail-topbar__notices" aria-label="通知列表"><header><strong>通知</strong><span class="dashboard-source">{{service.source==='mock'?'演示数据':'接口数据'}}</span></header><p v-if="noticeError" role="alert">{{noticeError}}</p><p v-else-if="!notifications.length">暂无通知</p><button v-for="item in notifications" :key="item.id" :class="{'is-read':item.read}" @click="readNotice(item)"><span><b>{{item.title}}</b><small>{{item.description}}</small><small>{{item.read?'已读 · ':''}}{{item.time}}</small></span><i v-if="!item.read"></i></button></section></div>
   <button class="retail-topbar__button retail-topbar__cart" aria-label="查看待付款演示订单" @click="pendingOrders"><DashboardIcon name="cart" :size="23" /><span v-if="cartCount">{{cartCount}}</span></button>
   <div class="dashboard-popover-wrap"><button class="retail-topbar__account" aria-label="打开账号菜单" :aria-expanded="menu==='account'" @click="toggle('account')"><img :src="dashboardAsset('avatar.png')" alt="工作区账号头像" /><i></i></button><section v-if="menu==='account'" class="dashboard-popover topbar__popover"><strong>{{isSignedIn ? `${appState.loginName} · ${appState.accountRole === 'admin' ? '管理员' : '普通用户'}` : '等待登录'}}</strong><button @click="setView('profile');menu=''"><DashboardIcon name="user" />个人中心</button><button @click="logout"><DashboardIcon name="logout" />{{authLabel}}</button></section></div>
  </div>
 </div>
</template>
-->
<!-- C工作台修改前模板：
<template>
 <div ref="root" class="retail-topbar">
  <div class="retail-topbar__location"><span>工作空间</span><DashboardIcon name="chevronRight" :size="12" /><strong>{{pageTitle}}</strong></div>
  <form class="retail-topbar__search" role="search" @submit.prevent="search"><DashboardIcon name="search" :size="21" /><input v-model="query" :aria-label="appState.view==='overview'?'搜索演示订单或渠道':'搜索页面或操作'" :placeholder="appState.view==='overview'?'搜索订单、渠道…':'搜索页面或操作…'" type="search" @input="appState.view==='overview'&&search()" /><button v-if="query" type="button" aria-label="清除搜索" @click="query='';search()"><DashboardIcon name="close" :size="14" /></button></form>
  <div class="retail-topbar__actions">
   <div class="dashboard-popover-wrap topbar-theme"><button class="retail-topbar__button" aria-label="选择界面主题" :aria-expanded="menu==='theme'" @click="toggle('theme')"><DashboardIcon :name="themeState.resolved==='dark'?'sun':'moon'" :size="24" weight="fill" /></button><section v-if="menu==='theme'" class="dashboard-popover topbar__popover" aria-label="界面主题"><strong>界面主题</strong><button @click="theme('dark')"><DashboardIcon name="moon" />深色工作台</button><button @click="theme('light')"><DashboardIcon name="sun" />浅色工作台</button><button @click="theme('system')"><DashboardIcon name="sliders" />跟随系统</button><button @click="openAppearance();menu=''"><DashboardIcon name="sliders" />界面外观设置</button></section></div>
   <div class="dashboard-popover-wrap"><button class="retail-topbar__button retail-topbar__apps" aria-label="工作区快捷入口" :aria-expanded="menu==='apps'" @click="toggle('apps')"><DashboardIcon name="grid" :size="23" weight="fill" /></button><section v-if="menu==='apps'" class="dashboard-popover retail-topbar__app-menu" aria-label="快捷入口"><button v-for="item in navItems" :key="item.label" @click="navigate(item)"><DashboardIcon :name="item.icon" :size="18" />{{item.label}}</button></section></div>
   <div class="dashboard-popover-wrap"><button class="retail-topbar__button retail-topbar__notification" aria-label="查看通知" :aria-expanded="menu==='notifications'" @click="toggle('notifications')"><DashboardIcon name="bell" :size="21" /><i v-if="unread"></i></button><section v-if="menu==='notifications'" class="dashboard-popover retail-topbar__notices" aria-label="通知列表"><header><strong>通知</strong><span class="dashboard-source">{{service.source==='mock'?'演示数据':'接口数据'}}</span></header><p v-if="noticeError" role="alert">{{noticeError}}</p><p v-else-if="!notifications.length">暂无通知</p><button v-for="item in notifications" :key="item.id" :class="{'is-read':item.read}" @click="readNotice(item)"><span><b>{{item.title}}</b><small>{{item.description}}</small><small>{{item.read?'已读 · ':''}}{{item.time}}</small></span><i v-if="!item.read"></i></button></section></div>
   <button v-if="appState.view === 'overview'" class="retail-topbar__button retail-topbar__cart" aria-label="查看待付款演示订单" @click="pendingOrders"><DashboardIcon name="cart" :size="23" /><span v-if="cartCount">{{cartCount}}</span></button>
   <div class="dashboard-popover-wrap"><button class="retail-topbar__account" aria-label="打开账号菜单" :aria-expanded="menu==='account'" @click="toggle('account')"><img :src="dashboardAsset('avatar.png')" alt="工作区账号头像" /><i></i></button><section v-if="menu==='account'" class="dashboard-popover topbar__popover"><strong>{{isSignedIn ? `${appState.loginName} · ${appState.accountRole === 'admin' ? '管理员' : '普通用户'}` : '等待登录'}}</strong><button @click="setView('profile');menu=''"><DashboardIcon name="user" />个人中心</button><button @click="logout"><DashboardIcon name="logout" />{{authLabel}}</button></section></div>
  </div>
 </div>
</template>
-->
<template>
 <div ref="root" class="retail-topbar">
  <div class="retail-topbar__location"><span>工作空间</span><DashboardIcon name="chevronRight" :size="12" /><strong>{{pageTitle}}</strong></div>
  <form class="retail-topbar__search" role="search" @submit.prevent="search"><DashboardIcon name="search" :size="21" /><input v-model="query" :aria-label="appState.view==='overview'?'搜索演示订单或渠道':'搜索页面或操作'" :placeholder="appState.view==='overview'?'搜索订单、渠道…':'搜索页面或操作…'" type="search" @input="appState.view==='overview'&&search()" /><button v-if="query" type="button" aria-label="清除搜索" @click="query='';search()"><DashboardIcon name="close" :size="14" /></button></form>
  <div class="retail-topbar__actions">
   <div class="dashboard-popover-wrap topbar-theme"><button class="retail-topbar__button" aria-label="选择界面主题" v-explain="'选择界面主题'" :aria-expanded="menu==='theme'" @click="toggle('theme')"><DashboardIcon :name="themeState.resolved==='dark'?'sun':'moon'" :size="24" weight="regular" /></button><section v-if="menu==='theme'" class="dashboard-popover topbar__popover" aria-label="界面主题"><strong>界面主题</strong><button @click="theme('dark')"><DashboardIcon name="moon" />深色工作台</button><button @click="theme('light')"><DashboardIcon name="sun" />浅色工作台</button><button @click="theme('system')"><DashboardIcon name="sliders" />跟随系统</button><button @click="openAppearance();menu=''"><DashboardIcon name="sliders" />界面外观设置</button></section></div>
   <div class="dashboard-popover-wrap"><button class="retail-topbar__button retail-topbar__apps" aria-label="工作区快捷入口" v-explain="'工作区快捷入口'" :aria-expanded="menu==='apps'" @click="toggle('apps')"><DashboardIcon name="grid" :size="23" weight="regular" /></button><section v-if="menu==='apps'" class="dashboard-popover retail-topbar__app-menu" aria-label="快捷入口"><button v-for="item in navItems" :key="item.label" @click="navigate(item)"><DashboardIcon :name="item.icon" :size="18" />{{item.label}}</button></section></div>
   <div class="dashboard-popover-wrap"><button class="retail-topbar__button retail-topbar__notification" aria-label="查看通知" v-explain="'查看通知'" :aria-expanded="menu==='notifications'" @click="toggle('notifications')"><DashboardIcon name="bell" :size="21" /><i v-if="unread"></i></button><section v-if="menu==='notifications'" class="dashboard-popover retail-topbar__notices" aria-label="通知列表"><header><strong>通知</strong><span class="dashboard-source">{{service.source==='mock'?'演示数据':'接口数据'}}</span></header><p v-if="noticeError" role="alert">{{noticeError}}</p><p v-else-if="!notifications.length">暂无通知</p><button v-for="item in notifications" :key="item.id" :class="{'is-read':item.read}" @click="readNotice(item)"><span><b>{{item.title}}</b><small>{{item.description}}</small><small>{{item.read?'已读 · ':''}}{{item.time}}</small></span><i v-if="!item.read"></i></button></section></div>
   <button v-if="appState.view === 'overview'" class="retail-topbar__button retail-topbar__cart" aria-label="查看待付款演示订单" @click="pendingOrders"><DashboardIcon name="cart" :size="23" /><span v-if="cartCount">{{cartCount}}</span></button>
   <div class="dashboard-popover-wrap"><button class="retail-topbar__account" aria-label="打开账号菜单" v-explain="'打开账号菜单'" :aria-expanded="menu==='account'" @click="toggle('account')"><img :src="dashboardAsset('avatar.png')" alt="工作区账号头像" /><i></i></button><section v-if="menu==='account'" class="dashboard-popover topbar__popover"><strong>{{isSignedIn ? `${appState.loginName} · ${appState.accountRole === 'admin' ? '管理员' : '普通用户'}` : '等待登录'}}</strong><button @click="setView('profile');menu=''"><DashboardIcon name="user" />个人中心</button><button @click="logout"><DashboardIcon name="logout" />{{authLabel}}</button></section></div>
  </div>
 </div>
</template>
<style scoped>
.retail-topbar{display:flex;align-items:center;gap:20px;min-width:0;width:100%;height:65px;color:var(--dashboard-text)}
.retail-topbar__search{display:flex;align-items:center;width:310px;min-width:0;height:39px;border:1px solid #65686c;border-radius:25px;padding:0 12px;gap:10px;margin-right:auto;color:#d5d7d9}
.retail-topbar__search input{background:transparent!important;border:0!important;padding:0!important;min-height:0!important;box-shadow:none!important;outline:none!important;font-size:13px;width:100%;min-width:0;color:var(--dashboard-text);border-radius:0!important}
.retail-topbar__search input::placeholder{color:#85898d}.retail-topbar__search input::-webkit-search-cancel-button{display:none}
.retail-topbar__search>button{padding:0}
.retail-topbar__actions{display:flex;align-items:center;gap:20px}
.retail-topbar__button{display:grid;place-items:center;width:24px;height:32px;padding:0;color:#d9dbdc;position:relative}
.retail-topbar__button:hover{color:white}
.retail-topbar__notification>i{position:absolute;top:7px;right:3px;width:4px;height:4px;background:#ed009c;border-radius:50%}
.retail-topbar__cart>span{position:absolute;top:4px;right:-1px;padding:0 3px;min-width:10px;border-radius:8px;font-size:8px;line-height:11px;background:#f6009a;color:white}
.retail-topbar__account{position:relative;margin-left:6px;width:39px;height:39px;padding:0;border-radius:50%;overflow:visible}
.retail-topbar__account img{width:39px;height:39px;display:block;border-radius:50%;object-fit:cover}
.retail-topbar__account>i{position:absolute;right:1px;top:3px;width:6px;height:6px;border:1px solid var(--surface);border-radius:50%;background:#00c880}
.retail-topbar .dashboard-popover strong{font-size:13px;display:block;padding:6px 9px 8px}
.retail-topbar__app-menu{display:grid;grid-template-columns:1fr 1fr;width:300px}
.retail-topbar__app-menu button{font-size:11px;padding:10px 6px;gap:7px}
.retail-topbar__notices{width:300px}.retail-topbar__notices header{display:flex;align-items:center;justify-content:space-between;padding:0 5px 7px}
.retail-topbar__notices button{border-top:1px solid var(--line-soft);align-items:flex-start;justify-content:space-between;padding:12px 8px;line-height:1.5}
.retail-topbar__notices b{font-weight:500;font-size:12px}.retail-topbar__notices small{display:block;color:var(--ink-muted);font-size:10px;margin-top:4px}
.retail-topbar__notices button>i{flex:none;width:5px;height:5px;border-radius:50%;background:#ed009c;margin-top:5px}.retail-topbar__notices .is-read{opacity:.65}
@media(max-width:1200px){.retail-topbar__actions{gap:15px}.retail-topbar__search{width:min(310px,38vw)}}
@media(max-width:540px){.retail-topbar{gap:12px}.retail-topbar__search{flex:1;width:auto;height:34px;padding:0 10px;gap:7px}.retail-topbar__search input{font-size:11px}.retail-topbar__actions{gap:13px}.retail-topbar__apps,.retail-topbar__cart,.retail-topbar__actions>div:first-child{display:none}.retail-topbar__account,.retail-topbar__account img{width:31px;height:31px}.retail-topbar__account{margin-left:0}.retail-topbar__notices{right:-48px;width:270px}}

/* 原手机隐藏第一个操作区域，把主题入口也藏掉；保留主题与外观设置。 */
@media(max-width:540px){.retail-topbar__actions>.topbar-theme{display:block!important;}}
</style>
