<template>
  <soar-layout title="事件详情">
    <div v-if="loading" class="panel" v-loading="true" style="height:200px;"></div>
    <template v-else-if="incident">
      <div class="panel" style="margin-bottom:16px;">
        <h3>
          {{ incident.id }} · {{ incident.title }}
          <el-tag :type="fmt.sevTag(incident.severity)" size="small" style="margin-left:8px;">{{ incident.severity }}</el-tag>
          <el-tag size="small" style="margin-left:4px;">{{ incident.status }}</el-tag>
        </h3>
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="严重级">{{ incident.severity }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ incident.status }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ fmt.ts(incident.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="更新时间">{{ fmt.ts(incident.updated_at) }}</el-descriptions-item>
          <el-descriptions-item label="关联告警数">{{ incident.alert_count }}</el-descriptions-item>
          <el-descriptions-item label="负责人">{{ incident.assignee }}</el-descriptions-item>
        </el-descriptions>
      </div>

      <div class="panel" style="margin-bottom:16px;">
        <h3>攻击链</h3>
        <el-tag v-for="k in incident.kill_chain" :key="k" size="small" style="margin-right:6px;">{{ k }}</el-tag>
        <el-empty v-if="!incident.kill_chain || !incident.kill_chain.length" description="无攻击链数据" :image-size="60" />
      </div>

      <div class="panel">
        <h3>关联告警</h3>
        <el-table :data="incident.alerts" size="small" stripe>
          <el-table-column prop="id" label="告警ID" width="120">
            <template #default="s"><router-link :to="'/alerts/' + s.row.id">{{ s.row.id }}</router-link></template>
          </el-table-column>
          <el-table-column prop="severity" label="级别" width="80">
            <template #default="s"><el-tag :type="fmt.sevTag(s.row.severity)" size="small">{{ s.row.severity }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="title" label="标题" />
          <el-table-column prop="source" label="来源" width="120" />
          <el-table-column label="时间" width="170">
            <template #default="s">{{ fmt.ts(s.row.timestamp) }}</template>
          </el-table-column>
        </el-table>

        <!-- 响应动作面板 -->
        <div class="panel" style="margin-top:16px;">
          <ResponseActions :incident-id="incident.id" />
        </div>
      </div>
    </template>
    <el-empty v-else description="事件不存在或已删除" />
  </soar-layout>
</template>

<script>
import { ref, onMounted } from 'https://unpkg.com/vue@3/dist/vue.esm-browser.js';
import { useRoute } from 'https://unpkg.com/vue-router@3/dist/vue-router.esm-browser.js';
import { api, fmt } from '/static/js/api.js';
import ResponseActions from '/static/js/views/ResponseActions.vue';

export default {
  components: { ResponseActions },
  setup() {
    const route = useRoute();
    const incident = ref(null);
    const loading = ref(false);

    async function load() {
      const id = route.params.id;
      if (!id) {
        ElMessage.warning('缺少事件ID');
        return;
      }
      loading.value = true;
      try {
        incident.value = await api.incident(decodeURIComponent(id));
      } catch (e) {
        console.error(e);
      } finally {
        loading.value = false;
      }
    }

    onMounted(load);

    return { incident, loading, fmt };
  },
};
</script>
