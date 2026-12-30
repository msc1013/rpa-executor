<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h1 class="page-title">执行记录</h1>
        <p class="page-desc">按流程、定时计划、状态、触发方式与时间范围筛选；查看详情、日志与重跑</p>
      </div>
    </div>

    <div class="card filter-card">
      <div class="filter-row">
        <n-select v-model:value="filters.flow_id" :options="flowOptions" placeholder="全部流程" clearable filterable class="filter-select filter-flow" />
        <n-select
          v-model:value="filters.schedule_id"
          :options="scheduleOptions"
          placeholder="全部定时计划"
          clearable
          filterable
          class="filter-select filter-schedule"
        />
        <n-select v-model:value="filters.status" :options="statusOptions" placeholder="全部状态" clearable class="filter-select filter-status" />
        <n-select v-model:value="filters.trigger_type" :options="triggerOptions" placeholder="全部触发方式" clearable class="filter-select filter-trigger" />
        <n-date-picker
          v-model:value="filters.dateRange"
          type="daterange"
          clearable
          size="medium"
          class="filter-date"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
        />
        <div class="filter-actions">
          <n-button type="primary" @click="search">查询</n-button>
          <n-button @click="reset">重置</n-button>
        </div>
      </div>
    </div>

    <div class="card">
      <div v-if="isCustomWidth" class="table-bar">
        <n-button size="small" @click="resetColumnWidths">恢复默认列宽</n-button>
      </div>
      <div ref="tableWrapRef" class="table-wrap">
      <n-data-table
        :key="tableKey"
        :columns="columns"
        :data="runs"
        :loading="loading"
        :row-key="(row) => row.id"
        :pagination="false"
        :bordered="false"
        :scroll-x="scrollX"
        table-layout="fixed"
        size="small"
        @unstable-column-resize="onColumnResize"
      />
      </div>
      <div class="pager">
        <span class="total-text">共 {{ total }} 条</span>
        <n-pagination
          v-model:page="page"
          v-model:page-size="pageSize"
          :item-count="total"
          :page-sizes="[10, 20, 50]"
          show-size-picker
          @update:page="load"
          @update:page-size="onPageSizeChange"
        />
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, h, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { NButton, NSpace, useDialog, useMessage } from 'naive-ui'
import StatusTag from '../components/StatusTag.vue'
import { apiCall, onEvent } from '../bridge'
import { store } from '../store'
import { RUN_STATUS, TRIGGER_TYPE, formatDateTime, formatDuration } from '../labels'
import { ellipsisLinkButton, useAdaptiveColumns } from '../table'

const message = useMessage()
const dialog = useDialog()

const flows = ref([])
const schedules = ref([])
const runs = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const loading = ref(false)

const filters = reactive({
  flow_id: store.params?.flowId ? Number(store.params.flowId) : null,
  schedule_id: store.params?.scheduleId ? Number(store.params.scheduleId) : null,
  status: null,
  trigger_type: null,
  dateRange: null
})

const flowOptions = computed(() => flows.value.map((f) => ({ label: f.name, value: f.id })))
const scheduleOptions = computed(() =>
  schedules.value.map((s) => ({ label: s.flow_name ? `${s.name}（${s.flow_name}）` : s.name, value: s.id }))
)
const statusOptions = Object.entries(RUN_STATUS).map(([value, meta]) => ({ label: meta.label, value }))
const triggerOptions = Object.entries(TRIGGER_TYPE).map(([value, label]) => ({ label, value }))

function pad(n) {
  return String(n).padStart(2, '0')
}
function fmtDate(ts) {
  const d = new Date(ts)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

const baseColumns = [
  {
    title: '流程 / 定时计划',
    key: 'identity',
    width: 210,
    minWidth: 210,
    maxWidth: 620,
    flexWeight: 0.62,
    resizable: true,
    render: (row) => {
      const flowNode = row.flow_name
        ? ellipsisLinkButton(row.flow_name, row.flow_name, () => goFlow(row), 'run-flow-link')
        : h('span', { class: 'muted' }, '—')
      let scheduleNode
      if (row.schedule_id && row.schedule_name) {
        scheduleNode = ellipsisLinkButton(row.schedule_name, row.schedule_name, () => goSchedule(row), 'run-schedule-link')
      } else if (row.schedule_id) {
        scheduleNode = h('span', { class: 'muted' }, '定时计划已删除')
      } else {
        scheduleNode = h('span', { class: 'muted' }, '—')
      }
      return h('div', { class: 'run-identity-cell' }, [
        h('div', { class: 'identity-line' }, [flowNode]),
        h('div', { class: 'identity-line' }, [scheduleNode])
      ])
    }
  },
  {
    title: '执行时间',
    key: 'run_time',
    width: 200,
    minWidth: 200,
    maxWidth: 300,
    flexWeight: 0.38,
    resizable: true,
    render: (row) => {
      const startText = row.start_time || row.created_at ? formatDateTime(row.start_time || row.created_at) : '—'
      let endText = '—'
      let endCls = 'muted'
      if (row.end_time) {
        endText = formatDateTime(row.end_time)
        endCls = ''
      } else if (row.status === 'running') {
        endText = '进行中'
        endCls = 'ongoing'
      }
      const timeLine = (label, value, cls = '') =>
        h('div', { class: 'time-line' }, [
          h('span', { class: 'time-label' }, label),
          h('span', { class: ['mono', 'time-value', cls] }, value)
        ])
      return h('div', { class: 'run-time-cell' }, [timeLine('开始', startText), timeLine('结束', endText, endCls)])
    }
  },
  {
    title: '触发 / 耗时',
    key: 'trigger_duration',
    width: 116,
    minWidth: 104,
    resizable: true,
    render: (row) =>
      h('div', { class: 'run-meta-cell' }, [
        h('div', { class: 'meta-line' }, [
          h('span', { class: 'meta-label' }, '触发'),
          h('span', { class: 'meta-value' }, TRIGGER_TYPE[row.trigger_type] || row.trigger_type || '—')
        ]),
        h('div', { class: 'meta-line' }, [
          h('span', { class: 'meta-label' }, '耗时'),
          h('span', { class: 'meta-value' }, formatDuration(row.duration_ms))
        ])
      ])
  },
  {
    title: '状态',
    key: 'status',
    width: 88,
    minWidth: 78,
    align: 'center',
    resizable: true,
    render: (row) => h(StatusTag, { status: row.status })
  },
  {
    title: '操作',
    key: 'actions',
    width: 112,
    minWidth: 104,
    resizable: true,
    render: (row) =>
      h(NSpace, { size: 8, wrap: false }, {
        default: () => {
          const btns = [
            h(NButton, { text: true, type: 'primary', size: 'small', onClick: () => goDetail(row) }, { default: () => '详情' })
          ]
          if (['queued', 'running'].includes(row.status)) {
            btns.push(
              h(NButton, { text: true, type: 'error', size: 'small', onClick: () => confirmCancel(row) }, { default: () => '取消' })
            )
          } else {
            btns.push(
              h(NButton, { text: true, type: 'primary', size: 'small', onClick: () => rerun(row) }, { default: () => '重跑' })
            )
          }
          return btns
        }
      })
  }
]

const {
  containerRef: tableWrapRef,
  columns,
  scrollX,
  custom: isCustomWidth,
  reset: resetColumnWidths,
  onColumnResize,
  tableKey
} = useAdaptiveColumns('rpa-run-list-col-widths-adaptive-v2', baseColumns)

async function loadFlows() {
  try {
    const res = await apiCall('list_flows')
    if (res && res.ok) flows.value = res.flows
  } catch (err) {
    /* ignore */
  }
}

async function loadSchedules() {
  try {
    const res = await apiCall('list_schedules')
    if (res && res.ok) schedules.value = res.schedules
  } catch (err) {
    /* ignore */
  }
}

async function load() {
  loading.value = true
  try {
    const payload = {
      flow_id: filters.flow_id || null,
      schedule_id: filters.schedule_id || null,
      statuses: filters.status ? [filters.status] : [],
      trigger_type: filters.trigger_type || null,
      date_from: filters.dateRange && filters.dateRange[0] ? fmtDate(filters.dateRange[0]) : null,
      date_to: filters.dateRange && filters.dateRange[1] ? fmtDate(filters.dateRange[1]) : null,
      page: page.value,
      page_size: pageSize.value
    }
    const res = await apiCall('list_runs', payload)
    if (res && res.ok) {
      runs.value = res.items
      total.value = res.total
    } else {
      message.error((res && res.message) || '加载失败')
    }
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  } finally {
    loading.value = false
  }
}

function search() {
  page.value = 1
  load()
}

function reset() {
  filters.flow_id = null
  filters.schedule_id = null
  filters.status = null
  filters.trigger_type = null
  filters.dateRange = null
  page.value = 1
  load()
}

function goFlow(row) {
  if (!row.flow_id) return
  store.navigate('flows', { flowId: row.flow_id, flowName: row.flow_name || '' })
}

function goSchedule(row) {
  if (!row.schedule_id || !row.schedule_name) return
  store.navigate('schedules', { scheduleId: row.schedule_id, scheduleName: row.schedule_name })
}

function onPageSizeChange() {
  page.value = 1
  load()
}

function goDetail(row) {
  store.navigate('run-detail', { runId: row.id })
}

function confirmCancel(row) {
  dialog.warning({
    title: '取消任务',
    content: `确定取消「${row.flow_name}」的这次执行吗？`,
    positiveText: '取消任务',
    negativeText: '再想想',
    onPositiveClick: async () => {
      try {
        const res = await apiCall('cancel_run', row.id)
        if (res && res.ok) {
          message.info('已请求取消')
          load()
        } else {
          message.error((res && res.message) || '取消失败')
        }
      } catch (err) {
        message.error(String(err && err.message ? err.message : err))
      }
    }
  })
}

async function rerun(row) {
  try {
    const res = await apiCall('rerun', row.id)
    if (res && res.ok) {
      message.success('已提交重跑')
      load()
    } else {
      message.error((res && res.message) || '重跑失败')
    }
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  }
}

let refreshTimer = null
let unsub = null
onMounted(() => {
  loadFlows()
  loadSchedules()
  load()
  unsub = onEvent('run_updated', () => {
    clearTimeout(refreshTimer)
    refreshTimer = setTimeout(load, 300)
  })
})
onBeforeUnmount(() => {
  clearTimeout(refreshTimer)
  if (typeof unsub === 'function') unsub()
})
</script>

<style scoped>
.filter-card {
  padding: 14px 20px;
}
.filter-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.filter-select {
  flex: 0 1 122px;
  min-width: 108px;
}
.filter-flow {
  flex: 0 1 170px;
}
.filter-schedule {
  flex: 1 1 180px;
  max-width: 260px;
}
.filter-trigger {
  flex: 0 1 122px;
}
.filter-date {
  flex: 0 1 240px;
  width: 240px;
  min-width: 220px;
}
.filter-actions {
  display: flex;
  gap: 8px;
  margin-left: auto;
}
.table-wrap {
  width: 100%;
  min-width: 0;
}
.table-bar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 10px;
}
@media (max-width: 1280px) {
  .filter-schedule {
    max-width: none;
  }
  .filter-actions {
    margin-left: 0;
  }
}
.pager {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 14px;
}
.total-text {
  font-size: 12px;
  color: var(--text-3);
}
:deep(.run-flow-name) {
  font-weight: 600;
  color: var(--text);
}
:deep(.link-btn) {
  padding: 0;
  height: auto;
  font-weight: 600;
}
:deep(.muted) {
  color: var(--text-3);
  font-size: 12px;
}
:deep(.run-identity-cell) {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  min-width: 0;
  max-width: 100%;
  padding: 2px 0;
}
:deep(.identity-line) {
  display: flex;
  align-items: center;
  width: 100%;
  min-width: 0;
  max-width: 100%;
}
:deep(.identity-line .n-button) {
  min-width: 0;
  max-width: 100%;
}
:deep(.run-flow-link) {
  font-size: 13px;
  font-weight: 600;
  height: 20px;
  line-height: 20px;
}
:deep(.run-schedule-link) {
  font-size: 12px;
  font-weight: 400;
  height: 18px;
  line-height: 18px;
}
:deep(.run-time-cell),
:deep(.run-meta-cell) {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  max-width: 100%;
  padding: 2px 0;
}
:deep(.time-line),
:deep(.meta-line) {
  display: flex;
  align-items: baseline;
  gap: 6px;
  white-space: nowrap;
}
:deep(.time-label),
:deep(.meta-label) {
  flex: 0 0 auto;
  font-size: 12px;
  color: var(--text-3);
}
:deep(.time-value),
:deep(.meta-value) {
  font-size: 12px;
  color: var(--text-2);
}
:deep(.time-value.muted) {
  color: var(--text-3);
}
:deep(.time-value.ongoing) {
  color: var(--primary);
}
</style>