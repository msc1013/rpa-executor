<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h1 class="page-title">流程列表</h1>
        <p class="page-desc">登记已有的 Python 脚本：解释器、启动脚本、执行目录与参数</p>
      </div>
      <div class="page-actions">
        <n-button type="primary" @click="goCreate">
          <template #icon><Plus :size="16" /></template>
          新增流程
        </n-button>
      </div>
    </div>

    <div class="card">
      <div class="toolbar">
        <n-input
          v-model:value="keyword"
          placeholder="搜索流程名称或说明"
          clearable
          class="filter-search"
        >
          <template #prefix><Search :size="15" /></template>
        </n-input>
        <n-select v-model:value="statusFilter" :options="statusOptions" class="filter-status" />
        <n-tag v-if="focusFlowId" type="info" closable :bordered="false" @close="clearFocusFlow">
          仅显示流程：{{ focusFlowName || '#' + focusFlowId }}
        </n-tag>
        <n-button :loading="loading" @click="load">
          <template #icon><RefreshCw :size="15" /></template>
          刷新
        </n-button>
        <n-button v-if="isCustomWidth" size="small" @click="resetColumnWidths">恢复默认列宽</n-button>
      </div>

      <div ref="tableWrapRef" class="table-wrap">
      <div v-if="!loading && flows.length === 0" class="empty-block">
        <div class="placeholder-icon">
          <List :size="26" :stroke-width="1.8" />
        </div>
        <h3>还没有流程</h3>
        <p>把一个已有的 Python 脚本登记进来即可定时或手动执行</p>
        <n-button type="primary" @click="goCreate">
          <template #icon><Plus :size="16" /></template>
          新增流程
        </n-button>
      </div>

      <n-data-table
        v-else
        :key="tableKey"
        :columns="columns"
        :data="tableFlows"
        :loading="loading"
        :row-key="(row) => row.id"
        :bordered="false"
        :scroll-x="scrollX"
        table-layout="fixed"
        size="small"
        @unstable-column-resize="onColumnResize"
      />
      </div>
    </div>

    <RunNowModal v-model:show="runModal.show" :flow="runModal.flow" @started="onRunStarted" />
    <RunLogDrawer
      v-model:show="logDrawer.show"
      :run-id="logDrawer.runId"
      :flow-name="logDrawer.flowName"
    />
  </div>
</template>

<script setup>
import { computed, h, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { NButton, NSpace, NSwitch, NTag, useDialog, useMessage } from 'naive-ui'
import { Plus, Search, RefreshCw, List } from 'lucide-vue-next'
import RunNowModal from '../components/RunNowModal.vue'
import RunLogDrawer from '../components/RunLogDrawer.vue'
import StatusTag from '../components/StatusTag.vue'
import { apiCall, onEvent } from '../bridge'
import { store } from '../store'
import { formatDateTime } from '../labels'
import { ellipsisTip, useAdaptiveColumns } from '../table'

const message = useMessage()
const dialog = useDialog()

const flows = ref([])
const loading = ref(false)
const keyword = ref('')
const statusFilter = ref('all')
const togglingId = ref(null)
const focusFlowId = ref(store.params?.flowId ? Number(store.params.flowId) : null)
const focusFlowName = ref(store.params?.flowName || '')

const tableFlows = computed(() =>
  focusFlowId.value ? flows.value.filter((f) => f.id === focusFlowId.value) : flows.value
)

function clearFocusFlow() {
  focusFlowId.value = null
  focusFlowName.value = ''
}

function goSchedules(row) {
  store.navigate('schedules', { flowId: row.id, flowName: row.name })
}

function goRuns(row) {
  store.navigate('runs', { flowId: row.id, flowName: row.name })
}

function goRunDetail(run) {
  if (!run || !run.id) return
  store.navigate('run-detail', { runId: run.id })
}

const statusOptions = [
  { label: '全部状态', value: 'all' },
  { label: '已启用', value: 'enabled' },
  { label: '已停用', value: 'disabled' }
]

const runModal = reactive({ show: false, flow: null })
const logDrawer = reactive({ show: false, runId: '', flowName: '' })

const baseName = (p) => {
  if (!p) return '—'
  const parts = String(p).split(/[\\/]/)
  return parts[parts.length - 1] || p
}

const baseColumns = [
  {
    title: '流程名称',
    key: 'name',
    width: 165,
    minWidth: 165,
    maxWidth: 520,
    flexWeight: 0.7,
    resizable: true,
    render: (row) =>
      h('div', { class: 'flow-name-cell' }, [
        ellipsisTip(row.name || '—', { cls: 'flow-name' }),
        row.description ? ellipsisTip(row.description, { cls: 'flow-desc' }) : null
      ])
  },
  {
    title: 'Python / 脚本',
    key: 'script',
    width: 114,
    minWidth: 114,
    maxWidth: 220,
    flexWeight: 0.3,
    resizable: true,
    render: (row) =>
      h('div', { class: 'flow-script-cell' }, [
        ellipsisTip(baseName(row.python_path), { tooltip: row.python_path, cls: 'mono flow-script-line' }),
        ellipsisTip(baseName(row.script_path), { tooltip: row.script_path, cls: 'mono flow-desc' })
      ])
  },
  {
    title: '录屏',
    key: 'record_video',
    width: 44,
    minWidth: 42,
    align: 'center',
    resizable: true,
    render: (row) =>
      h(
        NTag,
        { size: 'small', type: row.record_video ? 'success' : 'default', bordered: false, round: true },
        { default: () => (row.record_video ? '开' : '关') }
      )
  },
  {
    title: '最近执行',
    key: 'last_run',
    width: 134,
    minWidth: 126,
    resizable: true,
    render: (row) => {
      const lr = row.last_run
      if (!lr) return h('span', { class: 'muted' }, '—')
      return h(
        'div',
        {
          class: 'last-run-cell clickable',
          role: 'button',
          tabindex: 0,
          title: '查看执行详情',
          onClick: () => goRunDetail(lr),
          onKeydown: (e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault()
              goRunDetail(lr)
            }
          }
        },
        [
          h(StatusTag, { status: lr.status }),
          h('span', { class: 'muted last-run-time' }, formatDateTime(lr.start_time || lr.created_at))
        ]
      )
    }
  },
  {
    title: '定时计划',
    key: 'schedule_count',
    width: 64,
    minWidth: 60,
    align: 'center',
    resizable: true,
    render: (row) =>
      h(
        NButton,
        {
          text: true,
          type: 'primary',
          size: 'small',
          onClick: () => goSchedules(row)
        },
        { default: () => `${row.schedule_count ?? 0} 个` }
      )
  },
  {
    title: '任务数',
    key: 'run_count',
    width: 58,
    minWidth: 52,
    align: 'center',
    resizable: true,
    render: (row) =>
      h(
        NButton,
        {
          text: true,
          type: 'primary',
          size: 'small',
          onClick: () => goRuns(row)
        },
        { default: () => `${row.run_count ?? 0} 个` }
      )
  },
  {
    title: '启用',
    key: 'enabled',
    width: 44,
    minWidth: 42,
    align: 'center',
    resizable: true,
    render: (row) =>
      h(NSwitch, {
        value: row.enabled,
        size: 'small',
        loading: togglingId.value === row.id,
        'onUpdate:value': (v) => toggleFlow(row, v)
      })
  },
  {
    title: '操作',
    key: 'actions',
    width: 188,
    minWidth: 180,
    resizable: true,
    render: (row) =>
      h(NSpace, { size: 8, wrap: false }, {
        default: () => [
          row.running
            ? h(
                NButton,
                { text: true, type: 'error', size: 'small', onClick: () => stopRunningFlow(row) },
                { default: () => '停止' }
              )
            : h(
                NButton,
                {
                  text: true,
                  type: 'primary',
                  size: 'small',
                  disabled: !row.enabled,
                  onClick: () => openRun(row)
                },
                { default: () => '立即执行' }
              ),
          h(NButton, { text: true, type: 'primary', size: 'small', onClick: () => goEdit(row) }, { default: () => '编辑' }),
          h(NButton, { text: true, type: 'primary', size: 'small', onClick: () => duplicateFlow(row) }, { default: () => '复制' }),
          h(NButton, { text: true, type: 'error', size: 'small', onClick: () => confirmDelete(row) }, { default: () => '删除' })
        ]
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
} = useAdaptiveColumns('rpa-flow-list-col-widths-adaptive-v2', baseColumns)

async function load() {
  loading.value = true
  try {
    const enabled = statusFilter.value === 'all' ? null : statusFilter.value === 'enabled'
    const res = await apiCall('list_flows', keyword.value.trim() || null, enabled)
    if (res && res.ok) flows.value = res.flows
    else message.error((res && res.message) || '加载失败')
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  } finally {
    loading.value = false
  }
}

function applyRunUpdate(run) {
  if (!run) return
  const row = flows.value.find((f) => f.id === run.flow_id)
  if (!row) return
  row.last_run = { id: run.id, status: run.status, start_time: run.start_time, created_at: run.created_at }
  row.running = ['queued', 'running'].includes(run.status)
}

async function stopRunningFlow(row) {
  let runId = row.last_run?.id
  if (!runId) {
    // 兜底：重新拉取最新记录拿到运行中的 run id
    try {
      const res = await apiCall('list_flows', null, null)
      if (res && res.ok) {
        const fresh = (res.flows || []).find((f) => f.id === row.id)
        if (fresh) {
          Object.assign(row, fresh)
          runId = fresh.last_run?.id
        }
      }
    } catch (err) {
      // ignore，下面处理提示
    }
  }
  if (!runId) {
    message.warning('未找到正在执行的任务记录')
    return
  }
  try {
    const res = await apiCall('cancel_run', runId)
    if (res && res.ok) {
      message.success('已请求停止任务')
      setTimeout(load, 500)
    } else {
      message.error((res && res.message) || '停止失败')
    }
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  }
}

async function toggleFlow(row, enabled) {
  togglingId.value = row.id
  try {
    const res = await apiCall('toggle_flow', row.id, enabled)
    if (res && res.ok) {
      row.enabled = res.flow.enabled
      message.success(enabled ? '已启用' : '已停用')
    } else {
      message.error((res && res.message) || '操作失败')
    }
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  } finally {
    togglingId.value = null
  }
}

function openRun(row) {
  if (!row.enabled) {
    message.warning('流程已停用，请先启用后再执行')
    return
  }
  runModal.flow = row
  runModal.show = true
}

function onRunStarted({ runId, flow }) {
  logDrawer.runId = runId
  logDrawer.flowName = flow.name
  logDrawer.show = true
  const row = flows.value.find((f) => f.id === flow.id)
  if (row) row.running = true
}

function goCreate() {
  store.navigate('flow-edit', {})
}

function goEdit(row) {
  store.navigate('flow-edit', { flowId: row.id })
}

async function duplicateFlow(row) {
  try {
    const res = await apiCall('duplicate_flow', row.id)
    if (res && res.ok) {
      message.success(`已复制为「${res.flow.name}」`)
      load()
    } else {
      message.error((res && res.message) || '复制失败')
    }
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  }
}

function confirmDelete(row) {
  dialog.warning({
    title: '删除流程',
    content: `确定删除「${row.name}」吗？关联的定时计划会一并删除，执行记录保留。`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        const res = await apiCall('delete_flow', row.id)
        if (res && res.ok) {
          message.success('已删除')
          load()
        } else {
          message.error((res && res.message) || '删除失败')
        }
      } catch (err) {
        message.error(String(err && err.message ? err.message : err))
      }
    }
  })
}

let searchTimer = null
watch([keyword, statusFilter], () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(load, 250)
})

let unsub = null
onMounted(() => {
  load()
  unsub = onEvent('run_updated', applyRunUpdate)
})
onBeforeUnmount(() => {
  if (typeof unsub === 'function') unsub()
  clearTimeout(searchTimer)
})
</script>

<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 14px;
}
.table-wrap {
  width: 100%;
  min-width: 0;
}
.filter-search {
  width: 260px;
  flex: 1 1 200px;
  max-width: 320px;
  min-width: 170px;
}
.filter-status {
  width: 140px;
  flex: 0 1 140px;
}
@media (max-width: 1280px) {
  .filter-search {
    max-width: none;
  }
}
.empty-block {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 54px 0 46px;
  color: var(--text-3);
  text-align: center;
}
.empty-block h3 {
  margin: 6px 0 0;
  font-size: 15px;
  color: var(--text);
}
.empty-block p {
  margin: 0 0 10px;
  font-size: 12px;
}
:deep(.flow-name-cell) {
  padding: 2px 0;
  min-width: 0;
  max-width: 100%;
}
:deep(.flow-script-cell) {
  min-width: 0;
  max-width: 100%;
}
:deep(.flow-name) {
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
  line-height: 20px;
}
:deep(.flow-desc) {
  font-size: 12px;
  color: var(--text-3);
  line-height: 18px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}
:deep(.flow-script-line) {
  font-size: 12px;
  color: var(--text-2);
  line-height: 20px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
:deep(.last-run-cell) {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  min-width: 0;
  max-width: 100%;
}
:deep(.last-run-cell.clickable) {
  cursor: pointer;
  border-radius: 6px;
  margin: -2px -4px;
  padding: 2px 4px;
  transition: background 0.15s;
}
:deep(.last-run-cell.clickable:hover),
:deep(.last-run-cell.clickable:focus-visible) {
  background: var(--primary-soft);
  outline: none;
}
:deep(.last-run-cell.clickable:hover .last-run-time),
:deep(.last-run-cell.clickable:focus-visible .last-run-time) {
  color: var(--primary);
  text-decoration: underline;
}
:deep(.last-run-time) {
  font-size: 12px;
  white-space: nowrap;
}
:deep(.muted) {
  color: var(--text-3);
  font-size: 12px;
}
</style>