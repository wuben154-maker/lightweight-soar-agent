// 公共布局：注册全局 <soar-layout> 组件；页面用 `<soar-layout title="..."><内容/></soar-layout>` 包裹。
import { auth } from './auth.js';

export const NAV = [
  { path: '/dashboard.html', name: '概览看板', feature: null },
  { path: '/alerts.html', name: '告警列表', feature: null },
  { path: '/incidents.html', name: '事件列表', feature: null },
  { path: '/approvals.html', name: '审批队列', feature: 'approvals' },
  { path: '/audit.html', name: '处置审计', feature: null },
  { path: '/connectors.html', name: '连接器状态', feature: null },
  { path: '/debug-tools.html', name: '规则调试', feature: 'debug_tools' },
  { path: '/setup-wizard.html', name: '配置向导', feature: 'wizard' },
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
  data() {
    applyTheme();
    const user = auth.getUser();
    return {
      nav: NAV.filter(n => !n.feature || auth.can(n.feature)),
      here: location.pathname.toLowerCase(),
      user,
    };
  },
  methods: {
    isActive(path) { return this.here.endsWith(path.toLowerCase()); },
    toggleTheme() { toggleTheme(); },
    logout() { auth.logout(); },
    login() { location.href = '/login.html'; },
  },
  template: `
    <div class="soar-layout">
      <aside class="soar-sidebar">
        <div class="brand">SOAR Console</div>
        <nav class="menu">
          <a v-for="n in nav" :key="n.path" :href="n.path"
             class="nav-item" :class="{ active: isActive(n.path) }">{{ n.name }}</a>
        </nav>
        <div style="padding:12px; font-size:12px; color:#9ca3af; border-top:1px solid #374151;">v0.1.0</div>
      </aside>
      <section class="soar-main">
        <header class="soar-header">
          <h2>{{ title }}</h2>
          <div style="display:flex; align-items:center; gap:12px;">
            <el-button size="small" @click="toggleTheme">切换主题</el-button>
            <span style="font-size:13px; color: var(--el-text-color-secondary);">
              {{ user ? user.name : '未登录' }}
            </span>
            <el-button v-if="user" size="small" type="primary" @click="logout">退出</el-button>
            <el-button v-else size="small" type="primary" @click="login">登录</el-button>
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
