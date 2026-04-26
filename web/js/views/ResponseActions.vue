<template>
  <div class="panel">
    <!-- 执行模式切换 + 建议动作头部 -->
    <div class="action-header">
      <h3>响应动作</h3>
      <div class="mode-badge">
        <el-tag :type="isDryRun ? 'warning' : 'success'" size="small">
          {{ isDryRun ? '试运行模式' : '生产模式' }}
        </el-tag>
        <el-switch
          v-if="isAdmin"
          v-model="switching"
          active-text="切生产"
          inactive-text="切试运行"
          inline-prompt
          style="margin-left:8px;"
          @change="toggleMode"
        />
        <span v-else-if="isDryRun" class="mode-hint">管理员可切换模式</span>
      </div>
    </div>

    <!-- Dry-run 警告 -->
    <el-alert v-if="isDryRun" type="warning" :closable="false" show-icon
      title="当前为试运行模式，动作仅模拟执行，不会真正操作目标系统"
      style="margin-bottom:12px;" />

    <!-- 建议动作列表 -->
    <div v-loading="loading">
      <el-empty v-if="!loading && !actions.length" description="暂无可用动作" :image-size="60" />
      <el-table v-else :data="actions" size="small" stripe>
        <el-table-column label="风险" width="90">
          <template #default="s">
            <el-tag :type="riskTag(s.row.risk_level)" size="small">{{ s.row.risk_level }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="action_type" label="动作" width="160" />
        <el-table-column prop="target" label="目标" min-width="160" show-overflow-tooltip />
        <el-table-column prop="reason" label="原因" min-width="200" show-overflow-tooltip />
        <el-table-column label="时间" width="170">
          <template #default="s">{{ fmt.ts(s.row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="180" fixed="right">
          <template #default="s">
            <el-button
              v-if="isAdmin"
              size="small"
              type="primary"
              :disabled="s.row.status && s.row.status !== 'pending'"
              @click="executeAction(s.row)"
            >
              {{ isDryRun ? '模拟执行' : '执行' }}
            </el-button>
            <span v-else class="text-muted">无权限</span>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 执行确认对话框 -->
    <el-dialog v-model="confirmVisible" title="确认执行动作" width="480px" append-to-body>
      <template v-if="selectedAction">
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="动作">{{ selectedAction.action_type }}</el-descriptions-item>
          <el-descriptions-item label="目标">{{ selectedAction.target }}</el-descriptions-item>
          <el-descriptions-item label="原因">{{ selectedAction.reason }}</el-descriptions-item>
          <el-descriptions-item label="风险">
            <el-tag :type="riskTag(selectedAction.risk_level)" size="small">{{ selectedAction.risk_level }}</el-tag>
          </el-descriptions-item>
        </el-descriptions>
        <el-alert v-if="isDryRun" type="info" :closable="false"
          title="试运行模式：此操作仅模拟，不会真正执行" style="margin-top:12px;" />
        <el-alert v-if="selectedAction.risk_level === 'High'" type="danger" :closable="false"
          title="高风险动作：建议先在测试环境验证" style="margin-top:12px;" />
      </template>
      <template #footer>
        <el-button @click="confirmVisible = false">取消</el-button>
        <el-button type="primary" @click="confirmExecute">
          {{ isDryRun ? '确认模拟' : '确认执行' }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script>
import { ref, computed, onMounted } from 'https://unpkg.com/vue@3/dist/vue.esm-browser.js';
import { api, fmt } from '/static/js/api.js';
import { auth } from '/static/js/auth.js';

export default {
  props: {
    // 关联的事件ID，用于过滤建议动作
    incidentId: { type: String, default: null },
    // 外部传入的建议动作列表（可选，若不传则内部加载）
    suggestions: { type: Array, default: null },
  },
  setup(props) {
    const loading = ref(false);
    const actions = ref([]);
    const confirmVisible = ref(false);
    const selectedAction = ref(null);
    const isDryRun = ref(true);
    const switching = ref(false);

    const isAdmin = computed(() => auth.isAdmin());

    function riskTag(level) {
      const map = { High: 'danger', Medium: 'warning', Low: 'success' };
      return map[level] || 'info';
    }

    async function loadSuggestions() {
      if (props.suggestions !== null) {
        actions.value = props.suggestions;
        return;
      }
      loading.value = true;
      try {
        const data = await api.suggestedActions(props.incidentId);
        actions.value = Array.isArray(data) ? data : [];
      } catch (e) {
        console.error(e);
      } finally {
        loading.value = false;
      }
    }

    async function loadMode() {
      try {
        const data = await api.executionMode();
        isDryRun.value = (data && data.current_mode) !== 'production';
      } catch (e) {
        isDryRun.value = true;
      }
    }

    async function toggleMode(val) {
      const newMode = val ? 'production' : 'dry_run';
      try {
        await api.setExecutionMode(newMode);
        isDryRun.value = newMode === 'dry_run';
        ElMessage.success(`已切换至${newMode === 'dry_run' ? '试运行' : '生产'}模式`);
      } catch (e) {
        switching.value = !isDryRun.value;
        console.error(e);
      }
    }

    function executeAction(action) {
      selectedAction.value = action;
      confirmVisible.value = true;
    }

    async function confirmExecute() {
      if (!selectedAction.value) return;
      confirmVisible.value = false;
      const action = selectedAction.value;

      // 高风险动作需要额外确认
      if (action.risk_level === 'High') {
        try {
          await ElMessageBox.confirm(
            `即将${isDryRun.value ? '模拟' : ''}执行高风险动作：${action.action_type} -> ${action.target}，请确认`,
            '高风险动作确认',
            { type: 'warning', confirmButtonText: '确认执行', cancelButtonText: '取消' }
          );
        } catch {
          return;
        }
      }

      try {
        // 调用执行接口（后端根据当前模式决定真实执行或模拟）
        await api.post(`/actions/execute`, {
          action_type: action.action_type,
          target: action.target,
          incident_id: props.incidentId || action.incident_id,
          suggestion_id: action.suggestion_id,
        });
        ElMessage.success(`${isDryRun.value ? '模拟' : ''}执行已提交`);
        loadSuggestions();
      } catch (e) {
        console.error(e);
      }
    }

    onMounted(() => {
      loadSuggestions();
      loadMode();
    });

    return {
      loading,
      actions,
      confirmVisible,
      selectedAction,
      isDryRun,
      switching,
      isAdmin,
      riskTag,
      executeAction,
      confirmExecute,
      fmt,
    };
  },
};
</script>

<style scoped>
.action-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}
.action-header h3 { margin: 0; font-size: 14px; font-weight: 600; }
.mode-badge { display: flex; align-items: center; gap: 6px; }
.mode-hint { font-size: 12px; color: var(--el-text-color-secondary); }
.text-muted { font-size: 12px; color: var(--el-text-color-secondary); }
</style>
