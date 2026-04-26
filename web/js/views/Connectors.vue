<template>
  <soar-layout title="连接器状态">
    <div class="panel">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
        <span style="color:var(--el-text-color-secondary); font-size:13px;">状态每 15 秒自动刷新</span>
        <el-button size="small" @click="load">手动刷新</el-button>
      </div>
      <el-table :data="rows" v-loading="loading" stripe>
        <el-table-column prop="name" label="数据源名称" />
        <el-table-column prop="type" label="类型" width="120" />
        <el-table-column label="状态" width="140">
          <template #default="s">
            <el-tag :type="s.row.status === 'healthy' ? 'success' : s.row.status === 'degraded' ? 'warning' : 'danger'">
              {{ s.row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="最后接收时间" width="200">
          <template #default="s">{{ fmt.ts(s.row.last_received_at) }}</template>
        </el-table-column>
        <el-table-column prop="alert_count_24h" label="24h 告警数" width="140" />
        <el-table-column prop="error" label="异常信息" />
      </el-table>
    </div>
  </soar-layout>
</template>

<script>
import { ref, onMounted, onUnmounted } from 'https://unpkg.com/vue@3/dist/vue.esm-browser.js';
import { api, fmt } from '/static/js/api.js';

export default {
  setup() {
    const rows = ref([]);
    const loading = ref(false);
    let timer = null;

    async function load() {
      loading.value = true;
      try {
        rows.value = await api.connectors();
      } catch (e) {
        console.error(e);
      } finally {
        loading.value = false;
      }
    }

    onMounted(() => {
      load();
      timer = setInterval(load, 15000);
    });

    onUnmounted(() => {
      if (timer) clearInterval(timer);
    });

    return { rows, loading, load, fmt };
  },
};
</script>
