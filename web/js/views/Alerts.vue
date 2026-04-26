<template>
  <soar-layout title="告警列表">
    <div class="panel">
      <div class="filters">
        <el-input v-model="filters.q" placeholder="ID/标题/IP 搜索" clearable style="width:220px;" @keyup.enter="load" />
        <el-select v-model="filters.severity" placeholder="严重级" clearable style="width:140px;">
          <el-option label="critical" value="critical" />
          <el-option label="high" value="high" />
          <el-option label="medium" value="medium" />
          <el-option label="low" value="low" />
          <el-option label="info" value="info" />
        </el-select>
        <el-select v-model="filters.source" placeholder="数据源" clearable style="width:160px;">
          <el-option v-for="s in ['suricata','wazuh','syslog','cloudtrail','edr-agent']" :key="s" :label="s" :value="s" />
        </el-select>
        <el-select v-model="filters.disposition" placeholder="处置结果" clearable style="width:160px;">
          <el-option v-for="d in ['pending','auto_closed','escalated','resolved','false_positive']" :key="d" :label="d" :value="d" />
        </el-select>
        <el-date-picker v-model="filters.range" type="datetimerange" start-placeholder="开始" end-placeholder="结束" style="width:360px;" />
        <el-button type="primary" @click="load">查询</el-button>
        <el-button @click="reset">重置</el-button>
      </div>

      <el-table :data="rows" v-loading="loading" stripe @row-click="go" @sort-change="sortChange" style="width:100%;">
        <el-table-column prop="id" label="告警ID" width="140" />
        <el-table-column prop="timestamp" label="时间" width="170" sortable="custom">
          <template #default="s">{{ fmt.ts(s.row.timestamp) }}</template>
        </el-table-column>
        <el-table-column prop="severity" label="严重级" width="100" sortable="custom">
          <template #default="s"><el-tag :type="fmt.sevTag(s.row.severity)" size="small">{{ s.row.severity }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="source" label="数据源" width="120" />
        <el-table-column prop="category" label="类别" width="140" />
        <el-table-column prop="title" label="标题" min-width="220" show-overflow-tooltip />
        <el-table-column prop="src_ip" label="源IP" width="140" />
        <el-table-column prop="disposition" label="处置" width="130">
          <template #default="s"><el-tag :type="fmt.dispTag(s.row.disposition)" size="small">{{ s.row.disposition }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="confidence" label="置信度" width="100" sortable="custom">
          <template #default="s">{{ (s.row.confidence * 100).toFixed(0) }}%</template>
        </el-table-column>
      </el-table>

      <div style="display:flex; justify-content:flex-end; margin-top:12px;">
        <el-pagination
          background layout="total,sizes,prev,pager,next,jumper"
          :total="total" :page-sizes="[20,50,100,200]"
          v-model:current-page="filters.page" v-model:page-size="filters.page_size"
          @current-change="load" @size-change="load" />
      </div>
    </div>
  </soar-layout>
</template>

<script>
import { ref, reactive, onMounted } from 'https://unpkg.com/vue@3/dist/vue.esm-browser.js';
import { useRouter } from 'https://unpkg.com/vue-router@3/dist/vue-router.esm-browser.js';
import { api, fmt } from '/static/js/api.js';

export default {
  setup() {
    const router = useRouter();
    const rows = ref([]);
    const total = ref(0);
    const loading = ref(false);
    const filters = reactive({
      page: 1,
      page_size: 50,
      severity: '',
      source: '',
      disposition: '',
      q: '',
      range: [],
      sort: 'timestamp',
      order: 'desc',
    });

    async function load() {
      loading.value = true;
      try {
        const params = { ...filters };
        delete params.range;
        if (filters.range && filters.range.length === 2) {
          params.start_ts = Math.floor(new Date(filters.range[0]).getTime() / 1000);
          params.end_ts = Math.floor(new Date(filters.range[1]).getTime() / 1000);
        }
        const data = await api.alerts(params);
        rows.value = data.items;
        total.value = data.total;
      } catch (e) {
        console.error(e);
      } finally {
        loading.value = false;
      }
    }

    function reset() {
      Object.assign(filters, { page: 1, severity: '', source: '', disposition: '', q: '', range: [] });
      load();
    }

    function sortChange({ prop, order }) {
      if (!prop || !order) return;
      filters.sort = prop;
      filters.order = order === 'ascending' ? 'asc' : 'desc';
      load();
    }

    function go(row) {
      router.push('/alerts/' + encodeURIComponent(row.id));
    }

    onMounted(load);

    return { rows, total, loading, filters, load, reset, sortChange, go, fmt };
  },
};
</script>
