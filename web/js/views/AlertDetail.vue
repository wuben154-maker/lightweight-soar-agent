<template>
  <soar-layout title="告警详情">
    <div v-if="loading" class="panel" v-loading="true" style="height:200px;"></div>
    <template v-else-if="alert">
      <div class="panel" style="margin-bottom:16px;">
        <h3>
          {{ alert.id }} · {{ alert.title }}
          <el-tag :type="fmt.sevTag(alert.severity)" size="small" style="margin-left:8px;">{{ alert.severity }}</el-tag>
          <el-tag :type="fmt.dispTag(alert.disposition)" size="small" style="margin-left:4px;">{{ alert.disposition }}</el-tag>
        </h3>
        <el-descriptions :column="3" border size="small">
          <el-descriptions-item label="时间">{{ fmt.ts(alert.timestamp) }}</el-descriptions-item>
          <el-descriptions-item label="数据源">{{ alert.source }}</el-descriptions-item>
          <el-descriptions-item label="类别">{{ alert.category }}</el-descriptions-item>
          <el-descriptions-item label="源IP">{{ alert.src_ip }}</el-descriptions-item>
          <el-descriptions-item label="目的IP">{{ alert.dst_ip }}</el-descriptions-item>
          <el-descriptions-item label="用户">{{ alert.user }}</el-descriptions-item>
          <el-descriptions-item label="置信度">{{ (alert.confidence * 100).toFixed(0) }}%</el-descriptions-item>
          <el-descriptions-item label="关联事件">
            <router-link v-if="alert.incident_id" :to="'/incidents/' + alert.incident_id">{{ alert.incident_id }}</router-link>
            <span v-else>-</span>
          </el-descriptions-item>
          <el-descriptions-item label="建议动作">
            {{ alert.recommendation?.suggest_action }}
            <el-tag v-if="alert.recommendation?.needs_approval" type="warning" size="small" style="margin-left:6px;">需审批</el-tag>
          </el-descriptions-item>
        </el-descriptions>
      </div>

      <el-row :gutter="16">
        <el-col :xs="24" :md="14">
          <div class="panel" style="margin-bottom:16px;">
            <h3>原始负载 (JSON)</h3>
            <pre class="json-viewer">{{ JSON.stringify(alert.raw, null, 2) }}</pre>
          </div>
        </el-col>
        <el-col :xs="24" :md="10">
          <div class="panel" style="margin-bottom:16px;">
            <h3>降噪命中规则</h3>
            <el-empty v-if="!alert.rule_hits || !alert.rule_hits.length" description="未命中规则" :image-size="60" />
            <el-table v-else :data="alert.rule_hits" size="small">
              <el-table-column prop="rule" label="规则" width="100" />
              <el-table-column prop="name" label="名称" />
              <el-table-column prop="confidence" label="置信度" width="90">
                <template #default="s">{{ (s.row.confidence * 100).toFixed(0) }}%</template>
              </el-table-column>
            </el-table>
          </div>
          <div class="panel">
            <h3>处置历史</h3>
            <el-timeline>
              <el-timeline-item v-for="(h, i) in alert.history" :key="i" :timestamp="fmt.ts(h.ts)">
                <strong>{{ h.actor }}</strong> · {{ h.action }}<br/>
                <small style="color:#888;">{{ h.detail }}</small>
              </el-timeline-item>
            </el-timeline>
          </div>
        </el-col>
      </el-row>

      <!-- 响应动作面板 -->
      <div class="panel" style="margin-top:16px;">
        <ResponseActions :incident-id="alert.incident_id" />
      </div>
    </template>
    <el-empty v-else description="告警不存在或已删除" />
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
    const alert = ref(null);
    const loading = ref(false);

    async function load() {
      const id = route.params.id;
      if (!id) {
        ElMessage.warning('缺少告警ID');
        return;
      }
      loading.value = true;
      try {
        alert.value = await api.alert(decodeURIComponent(id));
      } catch (e) {
        console.error(e);
      } finally {
        loading.value = false;
      }
    }

    onMounted(load);

    return { alert, loading, fmt };
  },
};
</script>
