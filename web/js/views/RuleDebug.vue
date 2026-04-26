<template>
  <soar-layout title="规则调试工具">
    <div class="panel">
      <el-tabs v-model="tab">
        <el-tab-pane label="字段映射可视化" name="mapping">
          <el-form inline>
            <el-form-item label="数据源">
              <el-select v-model="source" @change="onSrcChange" style="width:180px;">
                <el-option v-for="s in Object.keys(samples)" :key="s" :label="s" :value="s" />
              </el-select>
            </el-form-item>
            <el-button type="primary" @click="runMapping">执行映射</el-button>
          </el-form>
          <el-row :gutter="16">
            <el-col :span="12">
              <h4>原始负载</h4>
              <el-input v-model="rawJson" type="textarea" :rows="16" />
            </el-col>
            <el-col :span="12">
              <h4>映射结果</h4>
              <el-table v-if="mappingResult" :data="Object.entries(mappingResult.resolved).map(([k, v]) => ({ field: k, path: v.path, value: JSON.stringify(v.value) }))" size="small" border>
                <el-table-column prop="field" label="标准字段" width="140" />
                <el-table-column prop="path" label="源字段路径" width="180" />
                <el-table-column prop="value" label="解析值" />
              </el-table>
            </el-col>
          </el-row>
        </el-tab-pane>

        <el-tab-pane label="降噪流程重放" name="replay">
          <el-row :gutter="16">
            <el-col :span="10">
              <h4>告警输入 (JSON)</h4>
              <el-input v-model="replayAlertJson" type="textarea" :rows="10" />
              <el-button type="primary" style="margin-top:8px;" @click="runReplay">开始重放</el-button>
            </el-col>
            <el-col :span="14">
              <h4>流水线阶段</h4>
              <el-timeline v-if="replayResult">
                <el-timeline-item v-for="(s, i) in replayResult.stages" :key="i"
                  :type="s.result === 'matched' ? 'warning' : s.result === 'accepted' || s.result === 'ok' ? 'success' : s.result === 'auto_closed' ? 'primary' : 'info'"
                  :timestamp="s.stage + ' · ' + s.result">
                  <strong>{{ s.detail }}</strong>
                  <pre v-if="s.rules || s.enrichment" class="json-viewer" style="max-height:120px;">{{ JSON.stringify(s.rules || s.enrichment, null, 2) }}</pre>
                </el-timeline-item>
              </el-timeline>
            </el-col>
          </el-row>
        </el-tab-pane>

        <el-tab-pane label="规则测试" name="rule">
          <el-row :gutter="16">
            <el-col :span="10">
              <h4>规则定义</h4>
              <el-form label-width="80px">
                <el-form-item label="名称"><el-input v-model="rule.name" /></el-form-item>
                <el-form-item label="动作">
                  <el-select v-model="rule.action"><el-option v-for="a in ['suppress', 'promote', 'route']" :key="a" :label="a" :value="a" /></el-select>
                </el-form-item>
                <el-form-item label="表达式"><el-input v-model="rule.expression" type="textarea" :rows="3" /></el-form-item>
              </el-form>
              <h4>样本集 (JSON 数组)</h4>
              <el-input v-model="ruleSamplesJson" type="textarea" :rows="8" />
              <el-button type="primary" style="margin-top:8px;" @click="runRuleTest">运行测试</el-button>
            </el-col>
            <el-col :span="14">
              <h4>结果</h4>
              <div v-if="ruleTestResult">
                <el-alert :type="ruleTestResult.summary.errors ? 'warning' : 'success'" :closable="false"
                  :title="'共 ' + ruleTestResult.summary.total + ' 条，命中 ' + ruleTestResult.summary.hits + ' 条，错误 ' + ruleTestResult.summary.errors + ' 条'"
                  style="margin-bottom:12px;" />
                <el-table :data="ruleTestResult.results" size="small" border>
                  <el-table-column label="样本" show-overflow-tooltip>
                    <template #default="s">{{ JSON.stringify(s.row.sample) }}</template>
                  </el-table-column>
                  <el-table-column label="命中" width="80">
                    <template #default="s"><el-tag :type="s.row.hit ? 'success' : 'info'" size="small">{{ s.row.hit }}</el-tag></template>
                  </el-table-column>
                  <el-table-column prop="verdict" label="判决" width="100" />
                  <el-table-column prop="error" label="错误" show-overflow-tooltip />
                </el-table>
              </div>
            </el-col>
          </el-row>
        </el-tab-pane>
      </el-tabs>
    </div>
  </soar-layout>
</template>

<script>
import { ref, reactive, onMounted } from 'https://unpkg.com/vue@3/dist/vue.esm-browser.js';
import { api, fmt } from '/static/js/api.js';

export default {
  setup() {
    const tab = ref('mapping');
    const samples = ref({});
    const source = ref('suricata');
    const rawJson = ref('');
    const mappingResult = ref(null);

    const replayAlertJson = ref('');
    const replayResult = ref(null);

    const rule = reactive({ name: '示例规则', expression: "alert.get('severity') in ('low','info')", action: 'suppress' });
    const ruleSamplesJson = ref('');
    const ruleTestResult = ref(null);

    async function loadSamples() {
      try {
        samples.value = await api.debugSamples();
        rawJson.value = JSON.stringify(samples.value[source.value] || {}, null, 2);
        replayAlertJson.value = JSON.stringify({ severity: 'low', source: 'suricata', category: 'Port Scan' }, null, 2);
        ruleSamplesJson.value = JSON.stringify([
          { severity: 'low', source: 'suricata' },
          { severity: 'high', source: 'wazuh' },
          { severity: 'info', source: 'syslog' },
        ], null, 2);
      } catch (e) {
        console.error(e);
      }
    }

    function onSrcChange() {
      rawJson.value = JSON.stringify(samples.value[source.value] || {}, null, 2);
    }

    function parse(j) {
      try {
        return JSON.parse(j);
      } catch (e) {
        ElMessage.error('JSON 解析失败: ' + e.message);
        throw e;
      }
    }

    async function runMapping() {
      const raw = parse(rawJson.value);
      try {
        mappingResult.value = await api.debugFieldMapping(source.value, raw);
      } catch (e) {
        console.error(e);
      }
    }

    async function runReplay() {
      const alert = parse(replayAlertJson.value);
      try {
        replayResult.value = await api.debugReplay(alert, null);
      } catch (e) {
        console.error(e);
      }
    }

    async function runRuleTest() {
      const sampleList = parse(ruleSamplesJson.value);
      try {
        ruleTestResult.value = await api.debugRuleTest(rule, sampleList);
      } catch (e) {
        console.error(e);
      }
    }

    onMounted(loadSamples);

    return {
      tab,
      source,
      samples,
      rawJson,
      mappingResult,
      onSrcChange,
      runMapping,
      replayAlertJson,
      replayResult,
      runReplay,
      rule,
      ruleSamplesJson,
      ruleTestResult,
      runRuleTest,
      fmt,
    };
  },
};
</script>
