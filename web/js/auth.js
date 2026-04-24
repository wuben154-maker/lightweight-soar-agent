// JWT Token 管理 + RBAC 辅助
const TOKEN_KEY = 'soar_token';
const USER_KEY = 'soar_user';

export const auth = {
  getToken() { return localStorage.getItem(TOKEN_KEY) || ''; },
  setToken(t) { localStorage.setItem(TOKEN_KEY, t || ''); },
  clear() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  },
  getUser() {
    try { return JSON.parse(localStorage.getItem(USER_KEY) || 'null'); }
    catch { return null; }
  },
  setUser(u) { localStorage.setItem(USER_KEY, JSON.stringify(u || null)); },
  isLoggedIn() { return !!this.getToken(); },
  roles() {
    const u = this.getUser();
    return (u && Array.isArray(u.roles)) ? u.roles : [];
  },
  isAdmin() { return this.roles().includes('admin'); },
  can(feature) {
    // admin 拥有全部权限；analyst 不可见审批/规则配置/规则调试/用户管理/系统配置
    const denyForAnalyst = new Set([
      'approvals', 'rule_config', 'debug_tools', 'user_mgmt', 'sys_config', 'wizard',
    ]);
    if (this.isAdmin()) return true;
    return !denyForAnalyst.has(feature);
  },
  requireLogin() {
    if (!this.isLoggedIn()) {
      const back = encodeURIComponent(location.pathname + location.search);
      location.href = `/login.html?back=${back}`;
      return false;
    }
    return true;
  },
  requireRole(feature, redirect = '/dashboard.html') {
    if (!this.requireLogin()) return false;
    if (!this.can(feature)) {
      if (window.ElMessage) ElMessage.error('无权限访问该页面');
      location.href = redirect;
      return false;
    }
    return true;
  },
  logout() {
    this.clear();
    location.href = '/login.html';
  }
};

