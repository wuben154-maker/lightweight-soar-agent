<template>
  <soar-layout title="概览看板">
    <div class="card-grid">
      <div class="metric-card">
        <div class="label">24h 告警总量</div>
        <div class="value">{{ summary.total_alerts_24h ?? '-' }}</div>
        <div class="hint">原始事件接入量</div>
      </div>
      <div class="metric-card">
        <div class="label">降噪后保留</div>
        <div class="value">{{ summary.retained_after_denoise ?? '-' }}</div>
        <div class="hint">降噪率 {{ fmt.pct(summary.noise_reduction) }}</div>
      </div>
      <div class="metric-card">
        <div class="label">误报过滤率</div>
        <div class="value">{{ fmt.pct(summary.false_positive_rate) }}</div>
      </div>
      <div class="metric-card">
        <div class="label">自动化处置率</div>
        <div class="value">{{ fmt.pct(summary.auto_disposition_rate) }}</div>
      </div>
      <div class="metric-card">
        <div class="label">待审批</div>
        <div class="value" style="color:#f97316;">{{ summary.pending_approvals ?? '-' }}</div>
        <div class="hint"><router-link to="/approvals">前往处理</router-link></div>
      </div>
      <div class="metric-card">
        <div class="label">开放事件</div>
        <div class="value">{{ summary.open_incidents ?? '-' }}</div>
        <div class="hint"><router-link to="/incidents">查看详情</router-link></div>
      </div>
    </div>

    <div class="chart-row">
      <div class="panel">
        <h3>近 24 小时告警趋势</h3>
        <div id="trend-chart" style="height: 280px;"></div>
      </div>
      <div class="panel">
        <h3>Top5 攻击类别</h3>
        <div id="pie-chart" style="height: 280px;"></div>
      </div>
    </div>

    <div class="panel" style="margin-top:16px;">
      <h3>更新时间：{{ fmt.ts(summary.updated_at) }} <el-button size="small" text @click="load">手动刷新</el-button></h3>
    </div>
  </soar-layout>
</template>

<script>
import { ref, onMounted, onUnmounted, nextTick } from 'https://unpkg.com/vue@3/dist/vue.esm-browser.js';
import { api, fmt } from '/static/js/api.js';

let trendChart = null;
let pieChart = null;

export default {
  setup() {
    const summary = ref({});
    const top = ref([]);
    const trend = ref([]);
    let timer = null;

    async function load() {
      try {
        const [s, t, tr] = await Promise.all([
          api.dashboardSummary(),
          api.dashboardTop(5),
          api.dashboardTrend(24),
        ]);
        summary.value = s || {};
        top.value = t || [];
        trend.value = tr || [];
        await nextTick();
        renderCharts();
      } catch (e) {
        console.error(e);
      }
    }

    function renderCharts() {
      const trendEl = document.getElementById('trend-chart');
      const pieEl = document.getElementById('pie-chart');

      if (trendEl && !trendChart) {
        trendChart = echarts.init(trendEl);
      }
      if (pieEl && !pieChart) {
        pieChart = echarts.init(pieEl);
      }

      if (trendChart) {
        trendChart.setOption({
          tooltip: { trigger: 'axis' },
          grid: { left: 40, right: 20, top: 20, bottom: 30 },
          xAxis: {
            type: 'category',
            data: trend.value.map(p => {
              const d = new Date(p.ts * 1000);
              return `${String(d.getHours()).padStart(2, '0')}:00`;
            }),
          },
          yAxis: { type: 'value' },
          series: [{
            name: '告警量',
            type: 'line',
            smooth: true,
            areaStyle: {},
            data: trend.value.map(p => p.count),
            itemStyle: { color: '#409eff' },
          }],
        });
      }

      if (pieChart) {
        pieChart.setOption({
          tooltip: { trigger: 'item' },
          legend: { bottom: 0, type: 'scroll' },
          series: [{
            type: 'pie',
            radius: ['40%', '70%'],
            data: top.value.map(x => ({ name: x.category, value: x.count })),
            label: { formatter: '{b}: {c}' },
          }],
        });
      }
    }

    onMounted(() => {
      load();
      // Poll every 5 seconds for real-time updates
      timer = setInterval(load, 5000);
      window.addEventListener('resize', () => {
        trendChart && trendChart.resize();
        pieChart && pieChart.resize();
      });
    });

    onUnmounted(() => {
      if (timer) clearInterval(timer);
      if (trendChart) { trendChart.dispose(); trendChart = null; }
      if (pieChart) { pieChart.dispose(); pieChart = null; }
    });

    return { summary, top, trend, fmt, load };
  },
};
</script>
