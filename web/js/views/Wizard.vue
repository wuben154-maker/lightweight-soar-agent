<template>
  <soar-layout title="首次部署向导">
    <div class="panel">
      <el-steps :active="active" finish-status="success" simple style="margin-bottom:20px;">
        <el-step title="数据源" />
        <el-step title="降噪规则" />
        <el-step title="通知通道" />
        <el-step title="审批阈值" />
      </el-steps>

      <div v-show="active === 0">
        <h3>数据源配置</h3>
        <el-table :data="sources" border size="small">
          <el-table-column label="名称"><template #default="s"><el-input v-model="s.row.name" /></template></el-table-column>
          <el-table-column label="类型" width="130">
            <template #default="s">
              <el-select v-model="s.row.type"><el-option label="api" value="api"/><el-option label="syslog" value="syslog"/><el-option label="file" value="file"/></el-select>
            </template>
          </el-table-column>
          <el-table-column label="端点"><template #default="s"><el-input v-model="s.row.endpoint" /></template></el-table-column>
          <el-table-column label="Token"><template #default="s"><el-input v-model="s.row.token" show-password /></template></el-table-column>
          <el-table-column label="启用" width="80"><template #default="s"><el-switch v-model="s.row.enabled" /></template></el-table-column>
          <el-table-column label="" width="60"><template #default="s"><el-button size="small" text type="danger" @click="rmSource(s.$index)">删</el-button></template></el-table-column>
        </el-table>
        <el-button size="small" style="margin-top:8px;" @click="addSource">+ 添加数据源</el-button>
      </div>

      <div v-show="active === 1">
        <h3>降噪规则</h3>
        <el-table :data="rules" border size="small">
          <el-table-column label="名称"><template #default="s"><el-input v-model="s.row.name" /></template></el-table-column>
          <el-table-column label="表达式"><template #default="s"><el-input v-model="s.row.expression" placeholder="alert.get('severity')=='low'" /></template></el-table-column>
          <el-table-column label="动作" width="130">
            <template #default="s">
              <el-select v-model="s.row.action"><el-option v-for="a in ['suppress','promote','route']" :key="a" :label="a" :value="a" /></el-select>
            </template>
          </el-table-column>
          <el-table-column label="置信度" width="120"><template #default="s"><el-input-number v-model="s.row.confidence" :min="0" :max="1" :step="0.05" size="small" /></template></el-table-column>
          <el-table-column label="启用" width="80"><template #default="s"><el-switch v-model="s.row.enabled" /></template></el-table-column>
          <el-table-column label="" width="60"><template #default="s"><el-button size="small" text type="danger" @click="rmRule(s.$index)">删</el-button></template></el-table-column>
        </el-table>
        <el-button size="small" style="margin-top:8px;" @click="addRule">+ 添加规则</el-button>
      </div>

      <div v-show="active === 2">
        <h3>通知通道</h3>
        <el-table :data="channels" border size="small">
          <el-table-column label="名称"><template #default="s"><el-input v-model="s.row.name" /></template></el-table-column>
          <el-table-column label="类型" width="140">
            <template #default="s">
              <el-select v-model="s.row.type"><el-option v-for="t in ['email','webhook','feishu','dingtalk']" :key="t" :label="t" :value="t" /></el-select>
            </template>
          </el-table-column>
          <el-table-column label="目标"><template #default="s"><el-input v-model="s.row.target" /></template></el-table-column>
          <el-table-column label="最低级别" width="140">
            <template #default="s">
              <el-select v-model="s.row.severity_min"><el-option v-for="x in ['critical','high','medium','low','info']" :key="x" :label="x" :value="x" /></el-select>
            </template>
          </el-table-column>
          <el-table-column label="" width="60"><template #default="s"><el-button size="small" text type="danger" @click="rmCh(s.$index)">删</el-button></template></el-table-column>
        </el-table>
        <el-button size="small" style="margin-top:8px;" @click="addCh">+ 添加通道</el-button>
      </div>

      <div v-show="active === 3">
        <h3>审批阈值</h3>
        <el-form label-width="160px">
          <el-form-item label="自动化置信度阈值">
            <el-slider v-model="thresholds.auto_threshold" :min="0" :max="1" :step="0.05" show-input style="width:400px;" />
          </el-form-item>
          <el-form-item label="需要人工审批级别">
            <el-checkbox-group v-model="thresholds.approve_severity">
              <el-checkbox v-for="s in ['critical','high','medium','low']" :key="s" :label="s" :value="s" />
            </el-checkbox-group>
          </el-form-item>
        </el-form>
      </div>

      <div style="margin-top:20px; display:flex; gap:8px;">
        <el-button :disabled="active === 0" @click="active--">上一步</el-button>
        <el-button type="primary" @click="saveStep">保存并下一步</el-button>
        <el-button v-if="active === 3" type="success" @click="finish">完成部署</el-button>
      </div>
    </div>
  </soar-layout>
</template>

<script>
import { ref, reactive, onMounted } from 'https://unpkg.com/vue@3/dist/vue.esm-browser.js';
import { api } from '/static/js/api.js';

export default {
  setup() {
    const active = ref(0);
    const state = ref({});

    const sources = reactive([
      { name: 'suricata', type: 'api', endpoint: 'http://localhost:9200', token: '', enabled: true },
    ]);
    const rules = reactive([
      { name: '扫描器白名单', expression: "alert.get('source')=='suricata'", action: 'suppress', confidence: 0.9, enabled: true },
    ]);
    const channels = reactive([
      { name: '默认邮件', type: 'email', target: 'sec@example.com', severity_min: 'medium' },
    ]);
    const thresholds = reactive({ auto_threshold: 0.85, approve_severity: ['critical', 'high'] });

    function addSource() {
      sources.push({ name: '', type: 'api', endpoint: '', token: '', enabled: true });
    }
    function rmSource(i) {
      sources.splice(i, 1);
    }
    function addRule() {
      rules.push({ name: '', expression: '', action: 'suppress', confidence: 0.8, enabled: true });
    }
    function rmRule(i) {
      rules.splice(i, 1);
    }
    function addCh() {
      channels.push({ name: '', type: 'webhook', target: '', severity_min: 'medium' });
    }
    function rmCh(i) {
      channels.splice(i, 1);
    }

    async function saveStep() {
      try {
        if (active.value === 0) state.value = await api.wizardStep('data-sources', sources);
        else if (active.value === 1) state.value = await api.wizardStep('denoise-rules', rules);
        else if (active.value === 2) state.value = await api.wizardStep('notifications', channels);
        else if (active.value === 3) state.value = await api.wizardStep('thresholds', thresholds);
        ElMessage.success('已保存');
        if (active.value < 3) active.value++;
      } catch (e) {
        console.error(e);
      }
    }

    async function finish() {
      try {
        state.value = await api.wizardFinish();
        ElMessageBox.alert('配置向导已完成，进入概览看板', '部署完成', { type: 'success' })
          .then(() => { location.href = '/#/dashboard'; });
      } catch (e) {
        console.error(e);
      }
    }

    onMounted(async () => {
      try {
        state.value = await api.wizardState();
      } catch (_) { /* ignore */ }
    });

    return {
      active,
      state,
      sources,
      rules,
      channels,
      thresholds,
      addSource,
      rmSource,
      addRule,
      rmRule,
      addCh,
      rmCh,
      saveStep,
      finish,
    };
  },
};
</script>
