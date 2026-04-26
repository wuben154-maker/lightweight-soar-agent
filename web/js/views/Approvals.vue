<template>
  <soar-layout title="审批队列">
    <div class="panel">
      <div class="filters">
        <el-select v-model="filters.status" style="width:160px;" @change="load">
          <el-option label="全部" value="" />
          <el-option label="pending" value="pending" />
          <el-option label="approved" value="approved" />
          <el-option label="rejected" value="rejected" />
        </el-select>
        <el-input v-model="comment" placeholder="批注（可选）" style="width:280px;" />
        <el-button type="success" :disabled="!selected.length" @click="decide(selected.map(r => r.id), 'approve')">
          批量同意 ({{ selected.length }})
        </el-button>
        <el-button type="danger" :disabled="!selected.length" @click="decide(selected.map(r => r.id), 'reject')">
          批量拒绝
        </el-button>
        <el-button @click="load">刷新</el-button>
      </div>

      <el-table :data="rows" v-loading="loading" stripe @selection-change="handleSelectionChange">
        <el-table-column type="selection" width="48" />
        <el-table-column prop="id" label="审批ID" width="120" />
        <el-table-column prop="alert_id" label="告警">
          <template #default="s"><router-link :to="'/alerts/' + s.row.alert_id">{{ s.row.alert_id }}</router-link></template>
        </el-table-column>
        <el-table-column prop="action" label="动作" width="140" />
        <el-table-column prop="target" label="目标" width="140" />
        <el-table-column prop="risk" label="风险" width="100">
          <template #default="s">
            <el-tag :type="s.row.risk === 'high' ? 'danger' : s.row.risk === 'medium' ? 'warning' : 'info'" size="small">{{ s.row.risk }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="reason" label="原因" show-overflow-tooltip />
        <el-table-column label="提交时间" width="170">
          <template #default="s">{{ fmt.ts(s.row.requested_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="s">
            <el-button size="small" type="success" :disabled="s.row.status !== 'pending'" @click="decide([s.row.id], 'approve')">同意</el-button>
            <el-button size="small" type="danger" :disabled="s.row.status !== 'pending'" @click="decide([s.row.id], 'reject')">拒绝</el-button>
          </template>
        </el-table-column>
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

export default {
  setup() {
    const rows = ref([]);
    const total = ref(0);
    const loading = ref(false);
    const filters = reactive({ page: 1, page_size: 50, status: 'pending' });
    const selected = ref([]);
    const comment = ref('');

    async function load() {
      loading.value = true;
      try {
        const d = await api.approvals(filters);
        rows.value = d.items;
        total.value = d.total;
      } catch (e) {
        console.error(e);
      } finally {
        loading.value = false;
      }
    }

    async function decide(ids, decision) {
      if (!ids.length) {
        ElMessage.warning('请先选择条目');
        return;
      }
      try {
        await ElMessageBox.confirm(`确认对 ${ids.length} 条审批执行 ${decision}?`, '确认', { type: 'warning' });
        await api.decide(ids, decision, comment.value);
        ElMessage.success('操作成功');
        comment.value = '';
        selected.value = [];
        load();
      } catch (e) {
        if (e !== 'cancel') console.error(e);
      }
    }

    function handleSelectionChange(val) {
      selected.value = val;
    }

    onMounted(load);

    return { rows, total, loading, filters, load, selected, comment, decide, handleSelectionChange, fmt };
  },
};
</script>
