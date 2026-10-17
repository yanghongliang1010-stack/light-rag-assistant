<script setup>
import { onMounted, reactive, ref } from 'vue';
import { api } from '../api/client.js';
import { appState, isAdmin, notify } from '../state/app.js';
import AppCard from '../components/ui/AppCard.vue';
import AppButton from '../components/ui/AppButton.vue';
const rows = ref([]), busy = ref(false), error = ref('');
const drafts = reactive({}), saving = ref('');
async function refresh() {
  if (!isAdmin.value || busy.value) return;
  const owner = appState.signedInUserId, epoch = appState.authEpoch;
  busy.value = true; error.value = '';
  try {
    const data = await api.adminAccounts();
    if (owner !== appState.signedInUserId || epoch !== appState.authEpoch) return;
    rows.value = data;
    for (const row of data) drafts[row.user_id] = { role: row.role, account_state: row.account_state };
  } catch (failure) { if (epoch === appState.authEpoch) error.value = failure.message; }
  finally { busy.value = false; }
}
async function save(row) {
  if (!isAdmin.value || saving.value || row.user_id === appState.signedInUserId) return;
  const epoch = appState.authEpoch;
  saving.value = row.user_id; error.value = '';
  try {
    await api.updateAccountAccess(row.user_id, drafts[row.user_id]);
    if (epoch !== appState.authEpoch) return;
    notify('账号权限已更新，对方需要重新登录。', 'success'); await refresh();
  } catch (failure) { if (epoch === appState.authEpoch) error.value = failure.message; }
  finally { saving.value = ''; }
}
onMounted(refresh);
defineExpose({ refresh });
</script>
<template>
  <div v-if="isAdmin" class="view-root account-directory">
    <AppCard title="账号管理" description="新注册账号默认为普通用户。角色或状态调整后，旧登录会话立即失效。">
      <div class="account-directory__tools"><span>共 {{ rows.length }} 个账号</span><AppButton :busy="busy" @click="refresh">刷新列表</AppButton></div>
      <p v-if="error" role="alert">{{ error }}</p>
      <div class="account-directory__table"><table><thead><tr><th>用户名</th><th>角色</th><th>账号状态</th><th>创建日期</th><th>操作</th></tr></thead><tbody>
        <tr v-for="row in rows" :key="row.user_id"><td>{{ row.login_name }}<small v-if="row.user_id === appState.signedInUserId">当前账号</small></td>
          <td><select v-model="drafts[row.user_id].role" :disabled="row.user_id === appState.signedInUserId || !!saving" :aria-label="`${row.login_name}的角色`"><option value="user">普通用户</option><option value="admin">管理员</option></select></td>
          <td><select v-model="drafts[row.user_id].account_state" :disabled="row.user_id === appState.signedInUserId || !!saving" :aria-label="`${row.login_name}的账号状态`"><option value="active">正常</option><option value="disabled">停用</option></select></td>
          <td>{{ new Date(row.created_at).toLocaleDateString('zh-CN') }}</td><td><AppButton size="sm" :busy="saving === row.user_id" :disabled="row.user_id === appState.signedInUserId || !!saving || (drafts[row.user_id].role === row.role && drafts[row.user_id].account_state === row.account_state)" @click="save(row)">保存</AppButton></td></tr>
      </tbody></table></div>
    </AppCard>
  </div>
</template>
<style scoped>
.account-directory__tools {display:flex;justify-content:space-between;align-items:center;gap:16px;margin-bottom:24px;}
.account-directory__table {overflow:auto;}.account-directory table {width:100%;border-collapse:collapse;text-align:left;}.account-directory th,.account-directory td {padding:16px 12px;border-bottom:1px solid var(--line-soft);}.account-directory th {color:var(--ink-muted);font-size:13px;font-weight:500;}.account-directory td {font-size:14px;}.account-directory td small {display:block;color:var(--ink-muted);font-size:12px;margin-top:4px;}.account-directory select {min-width:100px;min-height:36px;padding:8px 12px;background:var(--surface);border:1px solid var(--line);border-radius:8px;color:var(--ink);}
</style>
