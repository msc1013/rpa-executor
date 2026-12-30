<template>
  <div class="page dashboard-page">
    <div class="page-header">
      <div>
        <h1 class="page-title">看板</h1>
        <p class="page-desc">运行概览：今日执行、近 7 天趋势、正在执行的任务与最近记录</p>
      </div>
      <div class="page-actions">
        <n-button size="small" :loading="loading" @click="load">
          <template #icon><RefreshCw :size="15" /></template>
          刷新
        </n-button>
      </div>
    </div>

    <div class="kpi-grid">
      <div class="card kpi-card">
        <div class="kpi-icon blue"><List :size="20" /></div>
        <div class="kpi-body">
          <div class="kpi-label">流程总数</div>
          <div class="kpi-value">{{ kpis.flow_total ?? '—' }}</div>
          <div class="kpi-sub">启用 {{ kpis.flow_enabled ?? 0 }} · 停用 {{ (kpis.flow_total || 0) - (kpis.flow_enabled || 0) }}</div>
        </div>
      </div>
      <div class="card kpi-card">
        <div class="kpi-icon orange"><CalendarClock :size="20" /></div>
        <div class="kpi-body">
          <div class="kpi-label">定时计划</div>
          <div class="kpi-value">{{ kpis.schedule_total ?? '—' }}</div>
          <div class="kpi-sub">启用 {{ kpis.schedule_enabled ?? 0 }} · 停用 {{ (kpis.schedule_total || 0) - (kpis.schedule_enabled || 0) }}</div>
        </div>
      </div>
      <div class="card kpi-card">
        <div class="kpi-icon purple"><Play :size="20" /></div>
        <div class="kpi-body">
          <div class="kpi-label">今日执行</div>
          <div class="kpi-value">{{ kpis.today_runs ?? '—' }}</div>
          <div class="kpi-sub">手动 {{ kpis.today_manual ?? 0 }} · 定时 {{ kpis.today_schedule ?? 0 }}</div>
          <div class="kpi-total">总执行 {{ kpis.total_runs ?? 0 }}</div>
        </div>
      </div>
      <div class="card kpi-card">
        <div class="kpi-icon green"><Check :size="20" /></div>
        <div class="kpi-body">
          <div class="kpi-label">今日成功</div>
          <div class="kpi-value success">{{ kpis.today_success ?? '—' }}</div>
          <div class="kpi-sub">7 天成功率 {{ rateText }}</div>
          <div class="kpi-total">总成功 {{ kpis.total_success ?? 0 }}</div>
        </div>
      </div>
      <div class="card kpi-card">
        <div class="kpi-icon red"><X :size="20" /></div>
        <div class="kpi-body">
          <div class="kpi-label">今日失败</div>
          <div class="kpi-value danger">{{ kpis.today_failed ?? '—' }}</div>
          <div class="kpi-sub">含失败 / 超时 / 异常</div>
          <div class="kpi-total">总失败 {{ kpis.total_failed ?? 0 }}</div>
        </div>
      </div>
      <div class="card kpi-card">
        <div class="kpi-icon blue"><Loader :size="20" /></div>
        <div class="kpi-body">
          <div class="kpi-label">运行中</div>
          <div class="kpi-value primary">{{ kpis.running ?? '—' }}</div>
          <div class="kpi-sub">排队 {{ kpis.queued ?? 0 }} 个</div>
        </div>
      </div>
    </div>

    <div class="charts-row">
      <div class="card chart-card">
        <div class="card-title">
          <span>近 7 天执行趋势</span>
          <span class="chart-sub">执行成功 / 执行失败 / 其他</span>
        </div>
        <div ref="trendEl" class="chart-box"></div>
      </div>
      <div class="card chart-card rank-card">
        <div class="card-title">
          <span>流程执行排行</span>
          <span class="chart-sub">近 7 天 Top 5</span>
        </div>
        <div class="rank-wrap">
          <div v-if="flowTop.length" class="rank-names">
            <div
              v-for="(f, i) in flowTop"
              :key="f.flow_id ?? i"
              class="rank-name"
              @mouseenter="hoverRank(i)"
              @mouseleave="hideRankTip"
            >
              {{ f.name }}
            </div>
          </div>
          <div class="rank-chart-wrap">
            <div ref="rankEl" class="chart-box"></div>
            <div v-if="!flowTop.length" class="chart-empty">近 7 天暂无执行记录</div>
          </div>
        </div>
      </div>
    </div>

    <div class="lists-row">
      <div class="card list-card">
        <div class="card-title">
          <span>正在执行 / 排队中</span>
          <span v-if="running.length" class="count-pill">{{ running.length }}</span>
        </div>
        <div v-if="!running.length" class="list-empty">当前没有正在执行或排队的任务</div>
        <div v-else class="task-list">
          <div v-for="r in running" :key="r.id" class="task-item">
            <div class="task-main">
              <div class="task-name">{{ r.flow_name }}</div>
              <div class="task-sub">
                {{ TRIGGER_TYPE[r.trigger_type] || r.trigger_type }} · 开始 {{ formatDateTime(r.start_time || r.created_at) }}
                <template v-if="r.status === 'running'"> · 已运行 {{ elapsed(r) }}</template>
              </div>
            </div>
            <StatusTag :status="r.status" />
            <n-button text type="error" size="small" @click="cancelRun(r)">{{ r.status === 'running' ? '停止' : '取消' }}</n-button>
          </div>
        </div>
      </div>

      <div class="card list-card">
        <div class="card-title">
          <span>即将执行的定时计划</span>
          <a class="card-link" @click="store.navigate('schedules')">查看全部</a>
        </div>
        <div v-if="!upcoming.length" class="list-empty">暂无启用的定时计划</div>
        <div v-else class="task-list">
          <div v-for="s in upcoming" :key="s.id" class="task-item">
            <div class="task-main">
              <div class="task-name">{{ s.name }}</div>
              <div class="task-sub">{{ s.flow_name }} · {{ s.rule_text }}</div>
            </div>
            <span class="mono next-time">{{ s.next_run_time }}</span>
          </div>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-title">
        <span>最近执行记录</span>
        <a class="card-link" @click="store.navigate('runs')">查看全部</a>
      </div>
      <div v-if="!recent.length" class="list-empty">暂无执行记录</div>
      <div v-else class="recent-table-wrap">
      <table class="recent-table">
        <thead>
          <tr>
            <th style="min-width: 150px">流程名称</th>
            <th style="width: 100px">触发方式</th>
            <th style="width: 170px">开始时间</th>
            <th style="width: 90px">耗时</th>
            <th style="width: 100px">状态</th>
            <th style="width: 80px">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in recent" :key="r.id" @click="goDetail(r)">
            <td class="recent-name">{{ r.flow_name }}</td>
            <td>{{ TRIGGER_TYPE[r.trigger_type] || r.trigger_type }}</td>
            <td class="mono">{{ formatDateTime(r.start_time || r.created_at) }}</td>
            <td>{{ formatDuration(r.duration_ms) }}</td>
            <td><StatusTag :status="r.status" /></td>
            <td>
              <n-button text type="primary" size="small" @click.stop="goDetail(r)">详情</n-button>
            </td>
          </tr>
        </tbody>
      </table>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useMessage } from 'naive-ui'
import * as echarts from 'echarts'
import { List, Play, Check, X, Loader, RefreshCw, CalendarClock } from 'lucide-vue-next'
import StatusTag from '../components/StatusTag.vue'
import { apiCall, onEvent } from '../bridge'
import { store } from '../store'
import { TRIGGER_TYPE, formatDateTime, formatDuration } from '../labels'

const message = useMessage()

const loading = ref(false)
const kpis = ref({})
const trend = ref([])
const flowTop = ref([])
const running = ref([])
const upcoming = ref([])
const recent = ref([])
const nowMs = ref(Date.now())

const trendEl = ref(null)
const rankEl = ref(null)
let trendChart = null
let rankChart = null
let clockTimer = null
let refreshTimer = null
let debounceTimer = null
let chartObserver = null
const unsubs = []

const rateText = computed(() =>
  kpis.value.success_rate_7d === null || kpis.value.success_rate_7d === undefined
    ? '—'
    : `${kpis.value.success_rate_7d}%`
)

function elapsed(r) {
  if (!r || !r.start_time) return '—'
  const t = new Date(String(r.start_time).replace(' ', 'T')).getTime()
  if (Number.isNaN(t)) return '—'
  const diff = Math.max(0, nowMs.value - t)
  const total = Math.floor(diff / 1000)
  if (total < 60) return `${total}s`
  const m = Math.floor(total / 60)
  const s = total % 60
  if (m < 60) return `${m}m${s}s`
  return `${Math.floor(m / 60)}h${m % 60}m`
}

function esc(s) {
  return String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))
}

function renderCharts() {
  if (!trendChart && trendEl.value) trendChart = echarts.init(trendEl.value)
  if (!rankChart && rankEl.value) rankChart = echarts.init(rankEl.value)

  const tipBase = {
    backgroundColor: '#ffffff',
    borderColor: '#e8ecf2',
    borderWidth: 1,
    padding: [10, 12],
    textStyle: { color: '#1f2329', fontSize: 12 },
    extraCssText: 'box-shadow: 0 8px 24px rgba(15, 23, 42, 0.10); border-radius: 10px;'
  }
  const tipRow = (color, name, value) =>
    `<div style="display:flex;align-items:center;gap:6px;line-height:20px"><span style="width:8px;height:8px;border-radius:50%;background:${color};display:inline-block"></span><span style="flex:1;color:#5c6370">${name}</span><span style="font-weight:600;color:#1f2329">${value}</span></div>`

  if (trendChart) {
    const rows = trend.value.map((d) => ({
      ...d,
      total: (d.success || 0) + (d.failed || 0) + (d.other || 0)
    }))
    const barGrad = (topColor, bottomColor) =>
      new echarts.graphic.LinearGradient(0, 0, 0, 1, [
        { offset: 0, color: topColor },
        { offset: 1, color: bottomColor }
      ])

    const mkData = (key) =>
      rows.map((d) => {
        const s = d.success || 0
        const f = d.failed || 0
        const o = d.other || 0
        const value = key === 'success' ? s : key === 'failed' ? f : o
        let radius
        if (key === 'success') {
          radius = f + o > 0 ? [0, 0, 6, 6] : [6, 6, 6, 6]
        } else if (key === 'failed') {
          radius = [o > 0 ? 0 : 6, o > 0 ? 0 : 6, s > 0 ? 0 : 6, s > 0 ? 0 : 6]
        } else {
          radius = s + f > 0 ? [6, 6, 0, 0] : [6, 6, 6, 6]
        }
        const item = { value, itemStyle: { borderRadius: radius } }
        if (key === 'success') {
          item.label = {
            show: value > 0,
            position: 'insideTop',
            offset: [0, 7],
            color: '#ffffff',
            fontSize: 11,
            fontWeight: 600,
            formatter: () => String(value)
          }
        }
        return item
      })

    trendChart.setOption({
      tooltip: {
        ...tipBase,
        trigger: 'axis',
        axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(22, 119, 255, 0.04)' } },
        formatter: (params) => {
          const list = Array.isArray(params) ? params : [params]
          const first = list[0]
          const row = rows.find((r) => r.label === first?.axisValue) || {}
          return (
            `<div style="min-width:150px"><div style="font-weight:600;margin-bottom:4px">${esc(row.date || first?.axisValue || '')}</div>` +
            tipRow('#1677ff', '执行成功', row.success || 0) +
            tipRow('#e07a75', '执行失败', row.failed || 0) +
            tipRow('#cbd5e1', '其他', row.other || 0) +
            `<div style="border-top:1px solid #f0f0f0;margin-top:4px;padding-top:4px;display:flex;justify-content:space-between"><span style="color:#5c6370">合计</span><span style="font-weight:700">${row.total || 0}</span></div></div>`
          )
        }
      },
      legend: {
        data: ['执行成功', '执行失败', '其他'],
        top: 0,
        right: 0,
        icon: 'roundRect',
        itemWidth: 10,
        itemHeight: 10,
        itemGap: 18,
        textStyle: { color: '#5c6370', fontSize: 12 }
      },
      grid: { left: 8, right: 14, top: 42, bottom: 4, containLabel: true },
      xAxis: {
        type: 'category',
        data: rows.map((d) => d.label),
        axisLine: { lineStyle: { color: '#e8ecf2' } },
        axisTick: { show: false },
        axisLabel: { color: '#8a919f', fontSize: 11, margin: 12 }
      },
      yAxis: {
        type: 'value',
        minInterval: 1,
        splitLine: { lineStyle: { color: '#eef2f7' } },
        axisLabel: { color: '#8a919f', fontSize: 11 }
      },
      series: [
        {
          name: '执行成功',
          type: 'bar',
          stack: 'total',
          barWidth: '42%',
          barMaxWidth: 30,
          itemStyle: { color: barGrad('#1f7bff', '#69b3ff') },
          emphasis: { itemStyle: { color: barGrad('#0958d9', '#4096ff') } },
          data: mkData('success')
        },
        {
          name: '执行失败',
          type: 'bar',
          stack: 'total',
          barWidth: '42%',
          barMaxWidth: 30,
          itemStyle: { color: barGrad('#df817c', '#f0b0ab') },
          emphasis: { itemStyle: { color: barGrad('#c96f6a', '#e59a94') } },
          data: mkData('failed')
        },
        {
          name: '其他',
          type: 'bar',
          stack: 'total',
          barWidth: '42%',
          barMaxWidth: 30,
          itemStyle: { color: barGrad('#c4ccd8', '#e2e8f0') },
          emphasis: { itemStyle: { color: barGrad('#9aa5b5', '#cbd5e1') } },
          data: mkData('other')
        },
        {
          name: '总数',
          type: 'line',
          smooth: 0.35,
          symbol: 'circle',
          symbolSize: 4,
          silent: true,
          z: 3,
          lineStyle: { color: '#9ac8ff', width: 1.5 },
          itemStyle: { color: 'rgba(255, 255, 255, 0)' },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: 'rgba(22, 119, 255, 0.10)' },
              { offset: 1, color: 'rgba(22, 119, 255, 0)' }
            ])
          },
          label: {
            show: true,
            position: 'top',
            distance: 8,
            color: '#1f2329',
            fontWeight: 700,
            fontSize: 12,
            formatter: (p) => String(p.value ?? 0)
          },
          tooltip: { show: false },
          data: rows.map((d) => d.total)
        }
      ]
    })
  }

  if (rankChart) {
    const top = [...flowTop.value].reverse()
    rankChart.setOption({
      tooltip: {
        ...tipBase,
        trigger: 'axis',
        axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(22, 119, 255, 0.05)' } },
        formatter: (params) => {
          const list = Array.isArray(params) ? params : [params]
          const p = list[0] || {}
          const item = top[p.dataIndex] || {}
          return (
            `<div style="min-width:170px"><div style="font-weight:600;margin-bottom:4px;white-space:normal;word-break:break-all">${esc(item.name || '')}</div>` +
            tipRow('#1677ff', '执行成功', item.success ?? 0) +
            tipRow('#e07a75', '执行失败', item.failed ?? 0) +
            `<div style="border-top:1px solid #f0f0f0;margin-top:4px;padding-top:4px;display:flex;justify-content:space-between"><span style="color:#5c6370">合计</span><span style="font-weight:700">${item.total ?? 0}</span></div></div>`
          )
        }
      },
      grid: { left: 6, right: 36, top: 8, bottom: 2, containLabel: false },
      xAxis: { type: 'value', show: false, max: (v) => Math.max(1, v.max) },
      yAxis: {
        type: 'category',
        data: top.map((f) => f.name),
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { show: false }
      },
      series: [
        {
          name: '执行次数',
          type: 'bar',
          barWidth: 12,
          showBackground: true,
          backgroundStyle: { color: '#f0f4f9', borderRadius: 8 },
          itemStyle: {
            borderRadius: 8,
            color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
              { offset: 0, color: '#1677ff' },
              { offset: 1, color: '#6fb7ff' }
            ])
          },
          emphasis: {
            itemStyle: {
              color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
                { offset: 0, color: '#0958d9' },
                { offset: 1, color: '#4096ff' }
              ])
            }
          },
          label: {
            show: true,
            position: 'right',
            distance: 10,
            color: '#1f2329',
            fontWeight: 600,
            fontSize: 12,
            formatter: (p) => String(p.value ?? 0)
          },
          data: top.map((f) => f.total)
        }
      ]
    })
  }
}

async function load() {
  loading.value = true
  try {
    const res = await apiCall('get_dashboard')
    if (res && res.ok) {
      kpis.value = res.kpis || {}
      trend.value = res.trend || []
      flowTop.value = res.flow_top || []
      running.value = res.running || []
      upcoming.value = res.upcoming || []
      recent.value = res.recent || []
      await nextTick()
      renderCharts()
    } else {
      message.error((res && res.message) || '看板数据加载失败')
    }
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  } finally {
    loading.value = false
  }
}

function scheduleReload() {
  clearTimeout(debounceTimer)
  debounceTimer = setTimeout(load, 600)
}

async function cancelRun(r) {
  try {
    const res = await apiCall('cancel_run', r.id)
    if (res && res.ok) message.success(r.status === 'running' ? '已请求停止任务' : '已取消排队任务')
    else message.error((res && res.message) || '停止失败')
    scheduleReload()
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  }
}

function goDetail(r) {
  store.navigate('run-detail', { runId: r.id })
}

// 悬停左侧流程名时，触发右侧对应条形图的 tooltip（显示完整名称与分项数据）
function hoverRank(index) {
  if (!rankChart) return
  const dataIndex = flowTop.value.length - 1 - index
  rankChart.dispatchAction({ type: 'showTip', seriesIndex: 0, dataIndex })
}

function hideRankTip() {
  if (rankChart) rankChart.dispatchAction({ type: 'hideTip' })
}

function handleResize() {
  if (trendChart) trendChart.resize()
  if (rankChart) rankChart.resize()
}

onMounted(async () => {
  await load()
  window.addEventListener('resize', handleResize)
  if (typeof ResizeObserver !== 'undefined') {
    chartObserver = new ResizeObserver(() => handleResize())
    if (trendEl.value) chartObserver.observe(trendEl.value)
    if (rankEl.value) chartObserver.observe(rankEl.value)
  }
  clockTimer = setInterval(() => (nowMs.value = Date.now()), 1000)
  refreshTimer = setInterval(() => {
    if (!document.hidden) load()
  }, 15000)
  unsubs.push(onEvent('run_updated', scheduleReload))
  unsubs.push(onEvent('schedule_changed', scheduleReload))
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  if (chartObserver) {
    chartObserver.disconnect()
    chartObserver = null
  }
  clearInterval(clockTimer)
  clearInterval(refreshTimer)
  clearTimeout(debounceTimer)
  for (const fn of unsubs) {
    if (typeof fn === 'function') fn()
  }
  if (trendChart) trendChart.dispose()
  if (rankChart) rankChart.dispose()
})
</script>

<style scoped>
.dashboard-page {
  min-width: 0;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 10px;
}
.kpi-card {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 13px 12px;
  min-width: 0;
}
.kpi-icon {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 36px;
}
.kpi-icon.orange {
  background: #fff7e6;
  color: #fa8c16;
}
.kpi-icon.blue {
  background: #e6f4ff;
  color: #1677ff;
}
.kpi-icon.purple {
  background: #f3e8ff;
  color: #722ed1;
}
.kpi-icon.green {
  background: #f0f9e8;
  color: #52c41a;
}
.kpi-icon.red {
  background: #fff1f0;
  color: #ff4d4f;
}
.kpi-body {
  min-width: 0;
}
.kpi-label {
  font-size: 12px;
  color: var(--text-3);
}
.kpi-value {
  font-size: 23px;
  font-weight: 700;
  line-height: 30px;
  color: var(--text);
}
.kpi-value.success {
  color: #389e0d;
}
.kpi-value.danger {
  color: #cf1322;
}
.kpi-value.primary {
  color: var(--primary);
}
.kpi-sub {
  font-size: 11px;
  line-height: 16px;
  color: var(--text-3);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.kpi-total {
  margin-top: 2px;
  font-size: 11px;
  line-height: 16px;
  color: var(--text-2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.charts-row {
  display: grid;
  grid-template-columns: 1.45fr 1fr;
  gap: 16px;
}
.chart-card {
  min-width: 0;
  border-radius: 12px;
  padding: 18px 20px 12px;
}
.chart-sub {
  font-size: 12px;
  font-weight: 400;
  color: var(--text-3);
}
.rank-wrap {
  display: flex;
  align-items: stretch;
  height: 262px;
}
.rank-names {
  flex: 0 0 160px;
  display: flex;
  flex-direction: column;
  padding: 8px 8px 2px 0;
  min-width: 0;
}
.rank-name {
  flex: 1;
  display: flex;
  align-items: center;
  font-size: 13px;
  font-weight: 600;
  color: #1f2329;
  text-align: left;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  cursor: default;
}
.rank-chart-wrap {
  position: relative;
  flex: 1;
  min-width: 0;
}
.rank-chart-wrap .chart-box {
  height: 100%;
}
.chart-box {
  height: 262px;
  width: 100%;
}
.chart-empty {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--text-3);
  font-size: 13px;
  background: rgba(255, 255, 255, 0.6);
  pointer-events: none;
}
.lists-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}
.list-card {
  min-width: 0;
}
.count-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 20px;
  padding: 0 6px;
  border-radius: 10px;
  background: var(--primary-soft);
  color: var(--primary);
  font-size: 12px;
  font-weight: 600;
}
.card-link {
  font-size: 12px;
  font-weight: 400;
  color: var(--primary);
  cursor: pointer;
}
.card-link:hover {
  text-decoration: underline;
}
.list-empty {
  padding: 26px 0;
  text-align: center;
  color: var(--text-3);
  font-size: 13px;
}
.task-list {
  display: flex;
  flex-direction: column;
}
.task-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 0;
  border-bottom: 1px solid var(--divider);
}
.task-item:last-child {
  border-bottom: none;
}
.task-main {
  flex: 1;
  min-width: 0;
}
.task-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.task-sub {
  margin-top: 2px;
  font-size: 12px;
  color: var(--text-3);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.next-time {
  font-size: 12px;
  color: var(--text-2);
  white-space: nowrap;
}
.recent-table-wrap {
  width: 100%;
  overflow-x: auto;
}
.recent-table {
  width: 100%;
  min-width: 620px;
  border-collapse: collapse;
}
.recent-table th {
  text-align: left;
  font-weight: 600;
  font-size: 12px;
  color: var(--text-2);
  background: #fafbfc;
  border-bottom: 1px solid var(--border);
  padding: 8px 10px;
  white-space: nowrap;
}
.recent-table td {
  padding: 9px 10px;
  border-bottom: 1px solid var(--divider);
  font-size: 13px;
  color: var(--text-2);
}
.recent-table tbody tr {
  cursor: pointer;
}
.recent-table tbody tr:hover {
  background: #fafcff;
}
.recent-table tr:last-child td {
  border-bottom: none;
}
.recent-name {
  font-weight: 600;
  color: var(--text) !important;
}
:deep(.mono) {
  font-family: 'Cascadia Mono', 'Consolas', 'Courier New', monospace;
  font-size: 12px;
}
@media (max-width: 1320px) {
  .kpi-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
@media (max-width: 1180px) {
  .charts-row,
  .lists-row {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 900px) {
  .page-header {
    flex-wrap: wrap;
  }
  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .chart-box {
    height: 230px;
  }
  .rank-wrap {
    height: 230px;
  }
}
</style>