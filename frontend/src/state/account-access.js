/** 菜单与路由使用同一角色目录；实际权限由后端再次校验。 */
// 原资料和接入也被归为平台管理，现恢复为普通用户业务模块。
// export const ADMIN_VIEWS = new Set(['knowledge', 'import', 'studio', 'dashboard', 'accounts']);
export const ADMIN_VIEWS = new Set(['studio', 'dashboard', 'accounts']);
export function canAccessView(view, role) { return role === 'admin' || !ADMIN_VIEWS.has(view); }
export function navigationForRole(groups, role) {
  return groups.map(group => ({ ...group, label: role !== 'admin' && group.label === '管理' ? '个人' : group.label, items: group.items.filter(item => canAccessView(item.view, role)) }))
    .filter(group => group.items.length).sort((a, b) => Number(a.label === '管理员') - Number(b.label === '管理员'));
}
