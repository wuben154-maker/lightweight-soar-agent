// 公共布局：注册全局 <soar-layout> 组件；页面用 `<soar-layout title="..."><内容/></soar-layout>` 包裹。
import { auth } from './auth.js';

export const NAV = [
  { path: '/dashboard', name: '概览看板', feature: null },
  { path: '/alerts', name: '告警列表', feature: null },
  { path: '/incidents', name: '事件列表', feature: null },
  { path: '/approvals', name: '审批队列', feature: 'approvals' },
  { path: '/audit', name: '处置审计', feature: null },
  { path: '/connectors', name: '连接器状态', feature: null },
  { path: '/users', name: '用户管理', feature: 'user_mgmt' },
  { path: '/sys-config', name: '系统配置', feature: 'sys_config' },
  { path: '/rule-debug', name: '规则调试', feature: 'debug_tools' },
  { path: '/wizard', name: '配置向导', feature: 'wizard' },
];

const THEME_KEY = 'soar_theme';

export function applyTheme(theme) {
  const t = theme || localStorage.getItem(THEME_KEY) || 'light';
  document.documentElement.classList.toggle('dark', t === 'dark');
  localStorage.setItem(THEME_KEY, t);
  return t;
}

export function toggleTheme() {
  const cur = document.documentElement.classList.contains('dark') ? 'dark' : 'light';
  return applyTheme(cur === 'dark' ? 'light' : 'dark');
}

export const SoarLayout = {
  props: { title: { type: String, default: '' } },
  setup(props) {
    const user = auth.getUser();
    const nav = NAV.filter(n => !n.feature || auth.can(n.feature));

    function isActive(path) {
      return window.location.hash.startsWith('#' + path);
    }

    function handleToggleTheme() {
      toggleTheme();
    }

    function handleLogout() {
      auth.logout();
    }

    return { nav, user, isActive, handleToggleTheme, handleLogout };
  },
  template: `
    <div class="soar-layout">
      <aside class="soar-sidebar">
        <div class="brand">SOAR Console</div>
        <nav class="menu">
          <router-link v-for="n in nav" :key="n.path" :to="n.path"
             class="nav-item" :class="{ active: isActive(n.path) }">{{ n.name }}</router-link>
        </nav>
        <div style="padding:12px; font-size:12px; color:#9ca3af; border-top:1px solid #374151;">v0.1.0</div>
      </aside>
      <section class="soar-main">
        <header class="soar-header">
          <h2>{{ title }}</h2>
          <div style="display:flex; align-items:center; gap:12px;">
            <el-button size="small" @click="handleToggleTheme">切换主题</el-button>
            <span style="font-size:13px; color: var(--el-text-color-secondary);">
              {{ user ? user.name : '未登录' }}
            </span>
            <el-button v-if="user" size="small" type="primary" @click="handleLogout">退出</el-button>
            <router-link v-else size="small" type="primary" to="/login">
              <el-button size="small" type="primary">登录</el-button>
            </router-link>
          </div>
        </header>
        <main class="soar-content"><slot></slot></main>
      </section>
    </div>
  `,
};

export function installLayout(app) {
  app.component('soar-layout', SoarLayout);
}
