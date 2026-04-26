<template>
  <soar-layout title="事件列表">
    <div class="panel">
      <div class="filters">
        <el-select v-model="filters.status" placeholder="状态" clearable style="width:160px;" @change="load">
          <el-option v-for="s in ['open','investigating','contained','closed']" :key="s" :label="s" :value="s" />
        </el-select>
        <el-select v-model="filters.severity" placeholder="严重级" clearable style="width:140px;" @change="load">
          <el-option v-for="s in ['critical','high','medium']" :key="s" :label="s" :value="s" />
        </el-select>
        <el-button type="primary" @click="load">查询</el-button>
      </div>

      <el-table :data="rows" v-loading="loading" stripe @row-click="showDetail">
        <el-table-column prop="id" label="事件ID" width="110" />
        <el-table-column prop="title" label="标题" min-width="220" show-overflow-tooltip />
        <el-table-column prop="severity" label="严重级" width="100">
          <template #default="s"><el-tag :type="fmt.sevTag(s.row.severity)" size="small">{{ s.row.severity }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="120" />
        <el-table-column prop="alert_count" label="关联告警" width="100" />
        <el-table-column label="攻击链" min-width="220">
          <template #default="s">
            <el-tag v-for="k in s.row.kill_chain" :key="k" size="small" style="margin-right:4px;">{{ k }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="assignee" label="负责人" width="110" />
        <el-table-column label="更新时间" width="170">
          <template #default="s">{{ fmt.ts(s.row.updated_at) }}</template>
        </el-table-column>
      </el-table>

      <div style="display:flex; justify-content:flex-end; margin-top:12px;">
        <el-pagination background layout="total,prev,pager,next"
          :total="total" :page-size="filters.page_size"
          v-model:current-page="filters.page" @current-change="load" />
      </div>
    </div>

    <el-drawer v-model="drawerOpen" size="50%" :title="detail ? detail.id + ' · ' + detail.title : '加载中'">
      <template v-if="detail">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="严重级">{{ detail.severity }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ detail.status }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ fmt.ts(detail.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="更新时间">{{ fmt.ts(detail.updated_at) }}</el-descriptions-item>
          <el-descriptions-item label="关联告警数">{{ detail.alert_count }}</el-descriptions-item>
          <el-descriptions-item label="负责人">{{ detail.assignee }}</el-descriptions-item>
        </el-descriptions>
        <h3 style="margin-top:16px;">攻击链</h3>
        <el-tag v-for="k in detail.kill_chain" :key="k" size="small" style="margin-right:6px;">{{ k }}</el-tag>
        <h3 style="margin-top:16px;">关联告警 (Top 30)</h3>
        <el-table :data="detail.alerts" size="small">
          <el-table-column prop="id" label="告警ID" width="120">
            <template #default="s"><router-link :to="'/alerts/' + s.row.id">{{ s.row.id }}</router-link></template>
          </el-table-column>
          <el-table-column prop="severity" label="级别" width="80" />
          <el-table-column prop="title" label="标题" />
        </el-table>
      </template>
    </el-drawer>
  </soar-layout>
</template>

<script>
import { ref, reactive, onMounted } from 'https://unpkg.com/vue@3/dist/vue.esm-browser.js';
import { useRoute } from 'https://unpkg.com/vue-router@3/dist/vue-router.esm-browser.js';
import { api, fmt } from '/static/js/api.js';

export default {
  setup() {
    const route = useRoute();
    const rows = ref([]);
    const total = ref(0);
    const loading = ref(false);
    const detail = ref(null);
    const drawerOpen = ref(false);
    const filters = reactive({ page: 1, page_size: 50, status: '', severity: '' });

    async function load() {
      loading.value = true;
      try {
        const d = await api.incidents(filters);
        rows.value = d.items;
        total.value = d.total;
      } catch (e) {
        console.error(e);
      } finally {
        loading.value = false;
      }
    }

    async function showDetail(row) {
      drawerOpen.value = true;
      detail.value = null;
      try {
        detail.value = await api.incident(row.id);
      } catch (e) {
        console.error(e);
      }
    }

    onMounted(() => {
      load();
      const focus = route.query.focus;
      if (focus) {
        showDetail({ id: focus });
      }
    });

    return { rows, total, loading, filters, load, showDetail, detail, drawerOpen, fmt };
  },
};
</script>
