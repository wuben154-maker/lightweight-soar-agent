// 统一 API 请求封装。所有请求携带 Authorization，401 跳转登录，403 弹出无权限提示。
import { auth } from './auth.js';

const BASE = '/api/v1';

async function request(path, { method = 'GET', params, body, headers = {}, raw = false } = {}) {
  let url = path.startsWith('http') ? path : BASE + path;
  if (params && Object.keys(params).length) {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) {
      if (v === undefined || v === null || v === '') continue;
      if (Array.isArray(v)) v.forEach(x => qs.append(k, x));
      else qs.append(k, v);
    }
    const q = qs.toString();
    if (q) url += (url.includes('?') ? '&' : '?') + q;
  }

  const token = auth.getToken();
  const finalHeaders = {
    'Accept': 'application/json',
    ...headers,
  };
  if (body && !(body instanceof FormData)) {
    finalHeaders['Content-Type'] = 'application/json';
  }
  if (token) finalHeaders['Authorization'] = `Bearer ${token}`;

  const res = await fetch(url, {
    method,
    headers: finalHeaders,
    body: body && !(body instanceof FormData) ? JSON.stringify(body) : body,
  });

  if (res.status === 401) {
    auth.clear();
    if (!location.pathname.endsWith('/login.html')) {
      const back = encodeURIComponent(location.pathname + location.search);
      location.href = `/login.html?back=${back}`;
    }
    throw new Error('未登录或登录已过期');
  }
  if (res.status === 403) {
    const tid = res.headers.get('X-Trace-Id') || '';
    if (window.ElMessage) ElMessage.error(`无权限执行该操作${tid ? ' · trace=' + tid : ''}`);
    throw Object.assign(new Error('forbidden'), { trace_id: tid, status: 403 });
  }

  if (raw) return res;

  const ct = res.headers.get('content-type') || '';
  if (ct.includes('application/json')) {
    const json = await res.json();
    const tid = json.trace_id || res.headers.get('X-Trace-Id') || '';
    if (json.code !== undefined && json.code !== 0) {
      const msg = `${json.msg || '错误 ' + json.code}${tid ? ' · trace=' + tid : ''}`;
      if (window.ElMessage) ElMessage.error(msg);
      throw Object.assign(new Error(json.msg || 'api error'), { payload: json, trace_id: tid, code: json.code });
    }
    return json.data !== undefined ? json.data : json;
  }
  if (!res.ok) {
    const tid = res.headers.get('X-Trace-Id') || '';
    if (window.ElMessage) ElMessage.error(`HTTP ${res.status}${tid ? ' · trace=' + tid : ''}`);
    throw Object.assign(new Error(`HTTP ${res.status}`), { trace_id: tid, status: res.status });
  }
  if (res.status === 204) return null;
  return res;
}

export const api = {
  get: (p, params) => request(p, { params }),
  post: (p, body) => request(p, { method: 'POST', body }),
  put: (p, body) => request(p, { method: 'PUT', body }),
  del: (p, params) => request(p, { method: 'DELETE', params }),
  raw: (p, opts) => request(p, { ...opts, raw: true }),

  // 语义化封装
  login: (username, password) => request('/auth/login', { method: 'POST', body: { username, password } }),
  me: () => request('/auth/me'),

  dashboardSummary: () => request('/dashboard/summary'),
  dashboardTop: (limit = 5) => request('/dashboard/top-categories', { params: { limit } }),
  dashboardTrend: (hours = 24) => request('/dashboard/trend', { params: { hours } }),

  alerts: (params) => request('/alerts', { params }),
  alert: (id) => request(`/alerts/${id}`),

  incidents: (params) => request('/incidents', { params }),
  incident: (id) => request(`/incidents/${id}`),
  incidentAlerts: (id) => request(`/incidents/${id}/alerts`),

  approvals: (params) => request('/approvals', { params }),
  decide: (ids, decision, comment = '') => request('/approvals/decide', { method: 'POST', body: { ids, decision, comment } }),

  audit: (params) => request('/audit', { params }),
  auditExportUrl: (params) => {
    const qs = new URLSearchParams(Object.entries(params || {}).filter(([, v]) => v !== undefined && v !== null && v !== ''));
    return `${BASE}/audit/export?${qs.toString()}`;
  },

  connectors: () => request('/connectors'),

  // 用户管理
  users: () => request('/users'),
  createUser: (body) => request('/users', { method: 'POST', body }),
  updateUser: (id, body) => request(`/users/${id}`, { method: 'PUT', body }),
  deleteUser: (id) => request(`/users/${id}`, { method: 'DELETE' }),

  // 系统配置
  systemConfigs: () => request('/system-config'),
  systemConfig: (key) => request(`/system-config/${key}`),
  setSystemConfig: (key, body) => request(`/system-config/${key}`, { method: 'PUT', body }),
  deleteSystemConfig: (key) => request(`/system-config/${key}`, { method: 'DELETE' }),

  wizardState: () => request('/config-wizard/state'),
  wizardStep: (step, body) => request(`/config-wizard/step/${step}`, { method: 'POST', body }),
  wizardFinish: () => request('/config-wizard/finish', { method: 'POST' }),

  debugMappings: () => request('/debug/mappings'),
  debugFieldMapping: (source, raw) => request('/debug/field-mapping', { method: 'POST', body: { source, raw } }),
  debugReplay: (alert, rules) => request('/debug/replay', { method: 'POST', body: { alert, rules } }),
  debugRuleTest: (rule, samples) => request('/debug/rule-test', { method: 'POST', body: { rule, samples } }),
  debugSamples: () => request('/debug/sample-payloads'),

  // 响应动作
  suggestedActions: (incident_id) => request('/suggested_actions', { params: { incident_id } }),
  executionMode: () => request('/config/execution_mode'),
  setExecutionMode: (mode) => request('/config/execution_mode', { method: 'POST', body: { mode, operator: auth.getUser()?.name || 'admin' } }),
  rollbackExecution: (execution_id) => request(`/executions/${execution_id}/rollback`, { method: 'POST' }),
};

// 格式化工具
export const fmt = {
  ts(ts) {
    if (!ts) return '-';
    const d = new Date(ts * 1000);
    const pad = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  },
  sevTag(sev) {
    const map = { critical: 'danger', high: 'danger', medium: 'warning', low: 'success', info: 'info' };
    return map[sev] || 'info';
  },
  dispTag(d) {
    const map = { pending: 'warning', auto_closed: 'info', escalated: 'danger', resolved: 'success', false_positive: 'info' };
    return map[d] || 'info';
  },
  pct(v) {
    if (v === null || v === undefined) return '-';
    return (v * 100).toFixed(1) + '%';
  }
};
