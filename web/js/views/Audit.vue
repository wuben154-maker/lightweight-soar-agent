<template>
  <soar-layout title="处置审计">
    <div class="panel">
      <div class="filters">
        <el-input v-model="filters.q" placeholder="ID/执行者/目标" style="width:220px;" clearable @keyup.enter="load" />
        <el-select v-model="filters.action" placeholder="动作" clearable style="width:160px;">
          <el-option v-for="a in ['isolate_host','block_ip','disable_user','kill_process','close_alert','escalate']" :key="a" :label="a" :value="a" />
        </el-select>
        <el-select v-model="filters.result" placeholder="结果" clearable style="width:140px;">
          <el-option v-for="r in ['success','failed','partial']" :key="r" :label="r" :value="r" />
        </el-select>
        <el-date-picker v-model="filters.range" type="datetimerange" start-placeholder="开始" end-placeholder="结束" style="width:360px;" />
        <el-button type="primary" @click="load">查询</el-button>
        <el-button @click="exportCsv">导出 CSV</el-button>
        <el-button @click="exportJson">导出 JSON</el-button>
      </div>

      <el-table :data="rows" v-loading="loading" stripe>
        <el-table-column prop="id" label="审计ID" width="130" />
        <el-table-column label="时间" width="170">
          <template #default="s">{{ fmt.ts(s.row.timestamp) }}</template>
        </el-table-column>
        <el-table-column prop="actor" label="执行者" width="120" />
        <el-table-column prop="action" label="动作" width="140" />
        <el-table-column prop="target" label="目标" width="140" />
        <el-table-column prop="result" label="结果" width="100">
          <template #default="s">
            <el-tag :type="s.row.result === 'success' ? 'success' : s.row.result === 'failed' ? 'danger' : 'warning'" size="small">{{ s.row.result }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="alert_id" label="关联告警" width="130">
          <template #default="s"><router-link v-if="s.row.alert_id" :to="'/alerts/' + s.row.alert_id">{{ s.row.alert_id }}</router-link><span v-else>-</span></template>
        </el-table-column>
        <el-table-column prop="detail" label="详情" show-overflow-tooltip />
      </el-table>

      <div style="display:flex; justify-content:flex-end; margin-top:12px;">
        <el-pagination background layout="total,prev,pager,next"
          :total="total" :page-size="filters.page_size"
          v-model:current-page="filters.page" @current-change="load" />
      </div>
    </div>
  </soar-layout>
</template>

<script>
import { ref, reactive, onMounted } from 'https://unpkg.com/vue@3/dist/vue.esm-browser.js';
import { api, fmt } from '/static/js/api.js';
import { auth } from '/static/js/auth.js';

export default {
  setup() {
    const rows = ref([]);
    const total = ref(0);
    const loading = ref(false);
    const filters = reactive({
      page: 1,
      page_size: 50,
      action: '',
      result: '',
      q: '',
      range: [],
    });

    function buildParams() {
      const p = { ...filters };
      delete p.range;
      if (filters.range && filters.range.length === 2) {
        p.start_ts = Math.floor(new Date(filters.range[0]).getTime() / 1000);
        p.end_ts = Math.floor(new Date(filters.range[1]).getTime() / 1000);
      }
      return p;
    }

    async function load() {
      loading.value = true;
      try {
        const d = await api.audit(buildParams());
        rows.value = d.items;
        total.value = d.total;
      } catch (e) {
        console.error(e);
      } finally {
        loading.value = false;
      }
    }

    function doExport(format) {
      const p = buildParams();
      delete p.page;
      delete p.page_size;
      p.format = format;
      const token = auth.getToken();
      const qs = new URLSearchParams(Object.entries(p).filter(([, v]) => v !== undefined && v !== null && v !== ''));
      fetch(`/api/v1/audit/export?${qs}`, {
        headers: token ? { Authorization: 'Bearer ' + token } : {},
      })
        .then(resp => {
          if (!resp.ok) {
            const tid = resp.headers.get('X-Trace-Id') || '';
            ElMessage.error(`导出失败 HTTP ${resp.status}${tid ? ' · trace=' + tid : ''}`);
            return;
          }
          return resp.blob();
        })
        .then(blob => {
          if (!blob) return;
          const url = URL.createObjectURL(blob);
          const a = document.createElement('a');
          a.href = url;
          a.download = `audit_export.${format}`;
          a.click();
          URL.revokeObjectURL(url);
        })
        .catch(e => {
          console.error(e);
          ElMessage.error('导出失败');
        });
    }

    function exportCsv() {
      doExport('csv');
    }

    function exportJson() {
      doExport('json');
    }

    onMounted(load);

    return { rows, total, loading, filters, load, exportCsv, exportJson, fmt };
  },
};
</script>
