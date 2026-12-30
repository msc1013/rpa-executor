<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h1 class="page-title">定时计划</h1>
        <p class="page-desc">每天 / 每周 / 每月 / 间隔 / Cron 规则，支持多个执行时间；每条计划支持立即启动一次</p>
      </div>
      <div class="page-actions">
        <n-button type="primary" @click="openCreate">
          <template #icon><Plus :size="16" /></template>
          新增计划
        </n-button>
      </div>
    </div>

    <div class="card">
      <div class="toolbar schedule-toolbar">
        <n-input v-model:value="keyword" placeholder="搜索计划名 / 流程 / 规则" clearable class="filter-search">
          <template #prefix><Search :size="15" /></template>
        </n-input>
        <n-select
          v-model:value="flowFilterId"
          :options="flowFilterOptions"
          placeholder="全部流程"
          clearable
          filterable
          class="filter-flow"
        />
        <n-tag v-if="focusScheduleId" type="info" closable :bordered="false" @close="clearScheduleFocus">
          仅显示计划：{{ focusScheduleName || '#' + focusScheduleId }}
        </n-tag>
        <n-button v-if="hasActiveFilters" size="small" @click="clearFilters">清空筛选</n-button>
        <n-button :loading="loading" @click="load">
          <template #icon><RefreshCw :size="15" /></template>
          刷新
        </n-button>
        <n-button v-if="isCustomWidth" size="small" @click="resetColumnWidths">恢复默认列宽</n-button>
      </div>
      <div ref="tableWrapRef" class="table-wrap">
      <div v-if="!loading && schedules.length === 0" class="empty-block">
        <div class="placeholder-icon">
          <Clock :size="26" :stroke-width="1.8" />
        </div>
        <h3>还没有定时计划</h3>
        <p>为已登记的流程添加一个定时规则，例如每天 09:00 或每隔 30 分钟</p>
        <n-button type="primary" @click="openCreate">
          <template #icon><Plus :size="16" /></template>
          新增计划
        </n-button>
      </div>
      <n-data-table
        v-else
        :key="tableKey"
        :columns="columns"
        :data="filteredSchedules"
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

    <n-modal
      v-model:show="modal.show"
      preset="card"
      style="width: min(640px, calc(100vw - 32px))"
      :title="modal.editing ? '编辑定时计划' : '新增定时计划'"
      :mask-closable="false"
    >
      <n-alert v-if="modalError" type="error" :show-icon="true" style="margin-bottom: 12px">
        {{ modalError }}
      </n-alert>
      <n-alert v-if="!flows.length" type="info" :show-icon="true" style="margin-bottom: 12px">
        还没有可用的流程，请先到“流程列表”新增流程；没有流程时无法保存定时计划。
      </n-alert>
      <div class="modal-form">
        <div class="form-row">
          <label class="form-label required">计划名称</label>
          <n-input v-model:value="form.name" placeholder="如：每工作日早九点" :maxlength="80" />
        </div>
        <div class="form-row">
          <label class="form-label required">流程</label>
          <n-select
            v-model:value="form.flow_id"
            :options="flowOptions"
            :placeholder="flows.length ? '选择要定时执行的流程' : '暂无流程，请先到“流程列表”新增'"
            filterable
          />
        </div>
        <div class="form-row">
          <label class="form-label">快速模板</label>
          <div class="preset-box">
            <button
              v-for="p in presets"
              :key="p.label"
              type="button"
              class="preset-chip"
              @click="applyPreset(p)"
            >
              {{ p.label }}
            </button>
          </div>
        </div>
        <div class="form-row">
          <label class="form-label required">规则类型</label>
          <n-radio-group v-model:value="form.rule_type" size="small">
            <n-radio-button value="daily">每天</n-radio-button>
            <n-radio-button value="weekly">每周</n-radio-button>
            <n-radio-button value="monthly">每月</n-radio-button>
            <n-radio-button value="interval">间隔</n-radio-button>
            <n-radio-button value="cron">Cron</n-radio-button>
          </n-radio-group>
        </div>

        <div class="form-row">
          <label class="form-label">规则设置</label>
          <div class="rule-box" :class="{ vertical: showTimes }">
            <template v-if="form.rule_type === 'weekly'">
              <div class="weekly-days">
                <n-checkbox-group v-model:value="form.weeklyDays">
                  <n-checkbox v-for="d in weekDays" :key="d.value" :value="d.value" :label="d.label" />
                </n-checkbox-group>
                <div class="quick-chip-row">
                  <n-button size="tiny" secondary @click="setWeekdays([1, 2, 3, 4, 5])">工作日</n-button>
                  <n-button size="tiny" secondary @click="setWeekdays([6, 7])">周末</n-button>
                  <n-button size="tiny" secondary @click="setWeekdays([1, 2, 3, 4, 5, 6, 7])">每天</n-button>
                </div>
              </div>
            </template>

            <template v-if="form.rule_type === 'monthly'">
              <div class="rule-line">
                <span class="rule-text">每月</span>
                <n-select v-model:value="form.monthDay" :options="monthDayOptions" size="small" style="width: 150px" />
              </div>
            </template>

            <template v-if="showTimes">
              <div class="rule-line">
                <span class="rule-text">{{ timesLabel }}</span>
              </div>
              <div class="times-editor">
                <div v-for="(t, i) in form.times" :key="i" class="time-row">
                  <n-time-picker
                    :formatted-value="t"
                    format="HH:mm"
                    size="small"
                    :clearable="false"
                    :actions="['confirm']"
                    style="width: 140px"
                    @update:formatted-value="(v) => updateTime(i, v)"
                  />
                  <n-button v-if="form.times.length > 1" text type="error" size="small" @click="removeTime(i)">删除</n-button>
                </div>
                <n-button v-if="form.times.length < 6" text type="primary" size="small" @click="addTime">+ 添加时间</n-button>
              </div>
            </template>

            <template v-else-if="form.rule_type === 'interval'">
              <div class="rule-line">
                <span class="rule-text">每隔</span>
                <n-input-number v-model:value="form.intervalValue" :min="1" :max="100000" :precision="0" size="small" style="width: 120px" />
                <n-select v-model:value="form.intervalUnit" :options="unitOptions" size="small" style="width: 100px" />
                <span class="rule-text">执行一次</span>
              </div>
              <div class="quick-chip-row">
                <n-button size="tiny" secondary @click="applyInterval(5, 'minutes')">每 5 分钟</n-button>
                <n-button size="tiny" secondary @click="applyInterval(15, 'minutes')">每 15 分钟</n-button>
                <n-button size="tiny" secondary @click="applyInterval(30, 'minutes')">每 30 分钟</n-button>
                <n-button size="tiny" secondary @click="applyInterval(1, 'hours')">每小时</n-button>
              </div>
            </template>

            <template v-else-if="form.rule_type === 'cron'">
              <div class="rule-line">
                <n-input v-model:value="form.cronExpr" size="small" placeholder="*/10 * * * *" style="width: 220px" />
                <span class="rule-text">分 时 日 月 周，共 5 段</span>
              </div>
              <div class="quick-chip-row">
                <n-button v-for="c in cronPresets" :key="c.expr" size="tiny" secondary @click="form.cronExpr = c.expr">{{ c.label }}</n-button>
              </div>
            </template>
          </div>
        </div>

        <div class="form-row">
          <label class="form-label">预览</label>
          <div class="preview-box">
            <div v-if="preview.error" class="preview-error">{{ preview.error }}</div>
            <template v-else>
              <div class="preview-title">
                规则：{{ preview.text || '—' }}
              </div>
              <div class="preview-times">
                <span v-for="(t, i) in preview.times" :key="i" class="preview-time mono">{{ t }}</span>
                <span v-if="!preview.times.length" class="muted">—</span>
              </div>
            </template>
          </div>
        </div>

        <div class="form-row" v-if="selectedFlowSchema.length">
          <label class="form-label">参数覆盖</label>
          <div class="override-box">
            <div class="override-hint">留空则使用流程默认参数；只覆盖需要修改的项</div>
            <ArgsForm v-model="form.args_override" :schema="selectedFlowSchema" />
          </div>
        </div>

        <div class="form-row">
          <label class="form-label">启用</label>
          <n-switch v-model:value="form.enabled" size="small" />
        </div>
      </div>

      <template #footer>
        <div class="modal-footer">
          <n-button @click="modal.show = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="save">保存</n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<script setup>
import { computed, h, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { NButton, NSpace, NSwitch, useDialog, useMessage } from 'naive-ui'
import { Plus, Clock, Search, RefreshCw } from 'lucide-vue-next'
import ArgsForm from '../components/ArgsForm.vue'
import { apiCall, onEvent } from '../bridge'
import { store } from '../store'
import { formatDateTime } from '../labels'
import { ellipsisLinkButton, ellipsisTip, useAdaptiveColumns } from '../table'

const message = useMessage()
const dialog = useDialog()

const schedules = ref([])
const flows = ref([])
const loading = ref(false)
const saving = ref(false)
const togglingId = ref(null)
const keyword = ref('')
const flowFilterId = ref(store.params?.flowId ? Number(store.params.flowId) : null)
const focusScheduleId = ref(store.params?.scheduleId ? Number(store.params.scheduleId) : null)
const focusScheduleName = ref(store.params?.scheduleName || '')

const modal = reactive({ show: false, editing: null })
const modalError = ref('')
const preview = reactive({ times: [], text: '', error: '' })

const form = reactive({
  id: null,
  name: '',
  flow_id: null,
  rule_type: 'daily',
  times: ['09:30'],
  weeklyDays: [1, 2, 3, 4, 5],
  monthDay: 1,
  intervalValue: 30,
  intervalUnit: 'minutes',
  cronExpr: '0 9 * * 1-5',
  args_override: {},
  enabled: true
})

const weekDays = [
  { value: 1, label: '周一' },
  { value: 2, label: '周二' },
  { value: 3, label: '周三' },
  { value: 4, label: '周四' },
  { value: 5, label: '周五' },
  { value: 6, label: '周六' },
  { value: 7, label: '周日' }
]
const unitOptions = [
  { label: '秒', value: 'seconds' },
  { label: '分钟', value: 'minutes' },
  { label: '小时', value: 'hours' }
]
const monthDayOptions = [
  ...Array.from({ length: 31 }, (_, i) => ({ label: `第 ${i + 1} 日`, value: i + 1 })),
  { label: '最后一天', value: 'last' }
]
const presets = [
  { label: '每天 09:00', rule_type: 'daily', times: ['09:00'] },
  { label: '每天 09:00、18:00', rule_type: 'daily', times: ['09:00', '18:00'] },
  { label: '工作日 09:00', rule_type: 'weekly', weeklyDays: [1, 2, 3, 4, 5], times: ['09:00'] },
  { label: '周末 10:00', rule_type: 'weekly', weeklyDays: [6, 7], times: ['10:00'] },
  { label: '每月 1 日 08:30', rule_type: 'monthly', monthDay: 1, times: ['08:30'] },
  { label: '每月最后一天 18:00', rule_type: 'monthly', monthDay: 'last', times: ['18:00'] },
  { label: '每 30 分钟', rule_type: 'interval', intervalValue: 30, intervalUnit: 'minutes' },
  { label: '每小时', rule_type: 'interval', intervalValue: 1, intervalUnit: 'hours' }
]
const cronPresets = [
  { label: '每 10 分钟', expr: '*/10 * * * *' },
  { label: '每小时整点', expr: '0 * * * *' },
  { label: '工作日 09:00', expr: '0 9 * * 1-5' },
  { label: '每月 1 号 08:00', expr: '0 8 1 * *' }
]

const showTimes = computed(() => ['daily', 'weekly', 'monthly'].includes(form.rule_type))
const timesLabel = computed(() => {
  if (form.rule_type === 'daily') return '每天执行时间（可添加多个）'
  if (form.rule_type === 'weekly') return '执行时间（可添加多个）'
  if (form.rule_type === 'monthly') return '执行时间（可添加多个）'
  return '执行时间'
})

const flowOptions = computed(() =>
  flows.value.map((f) => ({
    label: f.enabled ? f.name : `${f.name}（已停用）`,
    value: f.id
  }))
)
const flowFilterOptions = computed(() => flows.value.map((f) => ({ label: f.name, value: f.id })))
const hasActiveFilters = computed(
  () => !!keyword.value.trim() || flowFilterId.value !== null || focusScheduleId.value !== null
)
const filteredSchedules = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  return schedules.value.filter((s) => {
    if (focusScheduleId.value !== null && Number(s.id) !== Number(focusScheduleId.value)) return false
    if (flowFilterId.value !== null && Number(s.flow_id) !== Number(flowFilterId.value)) return false
    if (!kw) return true
    return [s.name, s.flow_name, s.rule_text].some((v) => String(v || '').toLowerCase().includes(kw))
  })
})

function clearScheduleFocus() {
  focusScheduleId.value = null
  focusScheduleName.value = ''
}

function clearFilters() {
  keyword.value = ''
  flowFilterId.value = null
  clearScheduleFocus()
}

function goFlow(row) {
  if (!row || row.flow_id === null || row.flow_id === undefined) return
  store.navigate('flows', { flowId: row.flow_id, flowName: row.flow_name || '' })
}

function goRuns(row) {
  store.navigate('runs', { scheduleId: row.id, scheduleName: row.name || '' })
}
const selectedFlowSchema = computed(() => {
  const f = flows.value.find((x) => x.id === form.flow_id)
  return (f && f.args_schema) || []
})

function cleanTimes() {
  const list = (form.times || []).map((t) => String(t || '').trim()).filter((t) => /^\d{1,2}:\d{2}$/.test(t))
  return [...new Set(list)].sort()
}

function updateTime(index, value) {
  form.times[index] = value || ''
}

function addTime() {
  if (form.times.length >= 6) return
  form.times.push('18:00')
}

function removeTime(index) {
  if (form.times.length <= 1) return
  form.times.splice(index, 1)
}

function setWeekdays(days) {
  form.weeklyDays = [...days]
}

function applyInterval(value, unit) {
  form.rule_type = 'interval'
  form.intervalValue = value
  form.intervalUnit = unit
}

function applyPreset(p) {
  form.rule_type = p.rule_type
  if (p.times) form.times = [...p.times]
  if (p.weeklyDays) form.weeklyDays = [...p.weeklyDays]
  if (p.monthDay !== undefined) form.monthDay = p.monthDay
  if (p.intervalValue !== undefined) form.intervalValue = p.intervalValue
  if (p.intervalUnit !== undefined) form.intervalUnit = p.intervalUnit
  modalError.value = ''
}

function buildRule() {
  if (form.rule_type === 'daily') return { times: cleanTimes() }
  if (form.rule_type === 'weekly') {
    return {
      days: [...(form.weeklyDays || [])].sort((a, b) => a - b),
      times: cleanTimes()
    }
  }
  if (form.rule_type === 'monthly') {
    return { day: form.monthDay === 'last' ? 'last' : Number(form.monthDay || 1), times: cleanTimes() }
  }
  if (form.rule_type === 'interval') return { [form.intervalUnit]: Number(form.intervalValue || 0) }
  return { expr: (form.cronExpr || '').trim() }
}

const baseColumns = [
  {
    title: '计划名 / 规则',
    key: 'plan',
    width: 280,
    minWidth: 280,
    maxWidth: 680,
    flexWeight: 0.5,
    resizable: true,
    render: (row) =>
      h('div', { class: 'plan-cell' }, [
        ellipsisTip(row.name || '—', { cls: 'plan-name' }),
        row.rule_text ? ellipsisTip(row.rule_text, { cls: 'plan-rule' }) : null
      ])
  },
  {
    title: '流程 / 任务数',
    key: 'flow',
    width: 170,
    minWidth: 170,
    maxWidth: 320,
    flexWeight: 0.22,
    resizable: true,
    render: (row) =>
      h('div', { class: 'plan-flow-cell' }, [
        row.flow_name
          ? ellipsisLinkButton(row.flow_name, row.flow_name, () => goFlow(row))
          : h('span', { class: 'muted' }, '—'),
        h(
          NButton,
          { text: true, type: 'primary', size: 'small', class: 'task-link', onClick: () => goRuns(row) },
          { default: () => `${row.run_count ?? 0} 条执行记录` }
        )
      ])
  },
  {
    title: '运行时间',
    key: 'time',
    width: 190,
    minWidth: 190,
    maxWidth: 280,
    flexWeight: 0.28,
    resizable: true,
    render: (row) => {
      const enabled = !!row.enabled
      const nextLabel = enabled ? '下次' : '状态'
      const nextValue = enabled ? (row.next_run_time || '—') : '已停用'
      const lastValue = row.last_run_at ? formatDateTime(row.last_run_at) : '从未触发'
      return h('div', { class: 'schedule-time-cell' }, [
        h('div', { class: 'time-line' }, [
          h('span', { class: 'time-label' }, nextLabel),
          h('span', { class: ['mono time-value', enabled ? '' : 'muted'] }, nextValue)
        ]),
        h('div', { class: 'time-line' }, [
          h('span', { class: 'time-label' }, '上次'),
          h('span', { class: ['mono time-value', row.last_run_at ? '' : 'muted'] }, lastValue)
        ])
      ])
    }
  },
  {
    title: '启用',
    key: 'enabled',
    width: 64,
    minWidth: 56,
    align: 'center',
    resizable: true,
    render: (row) =>
      h(NSwitch, {
        value: row.enabled,
        size: 'small',
        loading: togglingId.value === row.id,
        'onUpdate:value': (v) => toggleSchedule(row, v)
      })
  },
  {
    title: '操作',
    key: 'actions',
    width: 178,
    minWidth: 166,
    resizable: true,
    render: (row) =>
      h(NSpace, { size: 6, wrap: false }, {
        default: () => [
          h(
            NButton,
            {
              text: true,
              type: 'primary',
              size: 'small',
              disabled: !row.enabled,
              onClick: () => runNow(row)
            },
            { default: () => '立即启动一次' }
          ),
          h(NButton, { text: true, type: 'primary', size: 'small', onClick: () => openEdit(row) }, { default: () => '编辑' }),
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
} = useAdaptiveColumns('rpa-schedule-list-col-widths-adaptive-v1', baseColumns)

async function load() {
  loading.value = true
  try {
    const [sRes, fRes] = await Promise.all([apiCall('list_schedules'), apiCall('list_flows')])
    if (sRes && sRes.ok) schedules.value = sRes.schedules
    else message.error((sRes && sRes.message) || '加载计划失败')
    if (fRes && fRes.ok) flows.value = fRes.flows
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  } finally {
    loading.value = false
  }
}

async function toggleSchedule(row, enabled) {
  togglingId.value = row.id
  try {
    const res = await apiCall('toggle_schedule', row.id, enabled)
    if (res && res.ok) {
      Object.assign(row, res.schedule)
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

async function runNow(row) {
  try {
    const res = await apiCall('run_schedule_now', row.id)
    if (res && res.ok) {
      message.success('已提交执行，可在“执行记录”查看')
      load()
    } else {
      message.error((res && res.message) || '启动失败')
    }
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  }
}

function confirmDelete(row) {
  dialog.warning({
    title: '删除定时计划',
    content: `确定删除「${row.name}」吗？`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: async () => {
      try {
        const res = await apiCall('delete_schedule', row.id)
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

function resetForm() {
  form.id = null
  form.name = ''
  form.flow_id = flows.value.length ? flows.value[0].id : null
  form.rule_type = 'daily'
  form.times = ['09:30']
  form.weeklyDays = [1, 2, 3, 4, 5]
  form.monthDay = 1
  form.intervalValue = 30
  form.intervalUnit = 'minutes'
  form.cronExpr = '0 9 * * 1-5'
  form.args_override = {}
  form.enabled = true
  modalError.value = ''
}

function openCreate() {
  resetForm()
  modal.editing = null
  modalError.value = ''
  modal.show = true
}

function openEdit(row) {
  resetForm()
  modal.editing = row
  form.id = row.id
  form.name = row.name || ''
  form.flow_id = row.flow_id
  form.rule_type = row.rule_type || 'daily'
  const rule = row.rule || {}
  const ruleTimes = Array.isArray(rule.times) && rule.times.length
    ? [...rule.times]
    : (rule.time ? [rule.time] : ['09:30'])
  if (form.rule_type === 'daily') {
    form.times = ruleTimes
  } else if (form.rule_type === 'weekly') {
    form.weeklyDays = Array.isArray(rule.days) ? [...rule.days] : [1, 2, 3, 4, 5]
    form.times = ruleTimes
  } else if (form.rule_type === 'monthly') {
    form.monthDay = rule.day === 'last' ? 'last' : Number(rule.day || 1)
    form.times = ruleTimes
  } else if (form.rule_type === 'interval') {
    for (const unit of ['seconds', 'minutes', 'hours']) {
      if (rule[unit]) {
        form.intervalUnit = unit
        form.intervalValue = Number(rule[unit])
      }
    }
  } else {
    form.cronExpr = rule.expr || ''
  }
  form.args_override = row.args_override ? { ...row.args_override } : {}
  form.enabled = !!row.enabled
  modal.show = true
}

async function save() {
  if (saving.value) return
  modalError.value = ''
  if (!form.flow_id) {
    modalError.value = '请选择流程（没有流程时请先到“流程列表”新增流程）'
    message.warning('请选择流程')
    return
  }
  if (!(form.name || '').trim()) {
    modalError.value = '请输入计划名称'
    message.warning('请输入计划名称')
    return
  }
  if (showTimes.value && !cleanTimes().length) {
    modalError.value = '请至少设置一个有效的执行时间（HH:MM）'
    message.warning('请设置执行时间')
    return
  }
  saving.value = true
  try {
    const payload = {
      id: form.id || undefined,
      name: (form.name || '').trim(),
      flow_id: form.flow_id,
      rule_type: form.rule_type,
      rule: buildRule(),
      args_override: form.args_override || {},
      enabled: !!form.enabled
    }
    const res = await apiCall('save_schedule', payload)
    if (res && res.ok) {
      message.success('已保存')
      modal.show = false
      load()
    } else {
      modalError.value = (res && res.message) || '保存失败'
      message.error(modalError.value)
    }
  } catch (err) {
    modalError.value = String(err && err.message ? err.message : err)
    message.error(modalError.value)
  } finally {
    saving.value = false
  }
}

let previewTimer = null
async function refreshPreview() {
  if (!modal.show) return
  try {
    const res = await apiCall('preview_schedule', form.rule_type, buildRule())
    if (res && res.ok) {
      preview.times = res.next_times || []
      preview.text = res.rule_text || ''
      preview.error = ''
    } else {
      preview.times = []
      preview.text = ''
      preview.error = (res && res.errors && res.errors.join('；')) || '规则不正确'
    }
  } catch (err) {
    preview.error = String(err && err.message ? err.message : err)
  }
}

watch(
  () => [modal.show, form.rule_type, [...form.times], form.weeklyDays, form.monthDay, form.intervalValue, form.intervalUnit, form.cronExpr],
  () => {
    clearTimeout(previewTimer)
    previewTimer = setTimeout(refreshPreview, 150)
  },
  { deep: true }
)

let loadTimer = null
let unsub = null
onMounted(() => {
  load()
  unsub = onEvent('schedule_changed', () => {
    clearTimeout(loadTimer)
    loadTimer = setTimeout(load, 300)
  })
})
onBeforeUnmount(() => {
  clearTimeout(previewTimer)
  clearTimeout(loadTimer)
  if (typeof unsub === 'function') unsub()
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
  width: 250px;
  flex: 1 1 190px;
  max-width: 320px;
  min-width: 160px;
}
.filter-flow {
  width: 220px;
  flex: 0 1 220px;
}
@media (max-width: 1050px) {
  .filter-search {
    max-width: none;
  }
}
:deep(.link-btn) {
  padding: 0;
  height: auto;
  font-weight: 600;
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
:deep(.plan-cell) {
  padding: 2px 0;
  min-width: 0;
  max-width: 100%;
}
:deep(.plan-name) {
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
  line-height: 20px;
}
:deep(.plan-rule) {
  font-size: 12px;
  color: var(--text-3);
  line-height: 18px;
}
:deep(.plan-flow-cell) {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  min-width: 0;
  max-width: 100%;
}
:deep(.task-link) {
  height: 18px;
  line-height: 18px;
  padding: 0;
  font-size: 12px;
  font-weight: 400;
}
:deep(.schedule-time-cell) {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  max-width: 100%;
}
:deep(.time-line) {
  display: flex;
  align-items: baseline;
  gap: 6px;
  white-space: nowrap;
}
:deep(.time-label) {
  flex: 0 0 auto;
  font-size: 12px;
  color: var(--text-3);
}
:deep(.time-value) {
  font-size: 12px;
  color: var(--text-2);
}
:deep(.muted) {
  color: var(--text-3);
  font-size: 12px;
}
.modal-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.form-row {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}
.form-label {
  flex: 0 0 80px;
  line-height: 34px;
  font-size: 13px;
  color: var(--text-2);
  text-align: right;
  white-space: nowrap;
}
.form-label.required::before {
  content: '* ';
  color: var(--error);
}
.form-row > .n-input,
.form-row > .n-select {
  flex: 1;
}
.rule-box {
  flex: 1;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  min-height: 34px;
  padding: 6px 10px;
  background: #fafbfc;
  border: 1px solid var(--border);
  border-radius: 8px;
}
.rule-box.vertical {
  flex-direction: column;
  align-items: stretch;
  gap: 8px;
}
.rule-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.times-editor {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
}
.time-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.preset-box {
  flex: 1;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding-top: 3px;
}
.preset-chip {
  border: 1px solid var(--border);
  background: #fff;
  color: var(--text-2);
  border-radius: 14px;
  padding: 4px 10px;
  font-size: 12px;
  line-height: 18px;
  cursor: pointer;
  font-family: inherit;
  transition: all 0.15s;
}
.preset-chip:hover {
  border-color: var(--primary);
  color: var(--primary);
  background: var(--primary-soft);
}
.quick-chip-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}
.weekly-days {
  width: 100%;
}
.weekly-time {
  display: flex;
  align-items: center;
  gap: 8px;
}
.rule-text {
  font-size: 13px;
  color: var(--text-2);
}
.preview-box {
  flex: 1;
  min-height: 34px;
  padding: 8px 10px;
  background: var(--primary-soft);
  border-radius: 8px;
  font-size: 12px;
}
.preview-title {
  color: var(--text);
  font-weight: 600;
  margin-bottom: 4px;
}
.preview-times {
  display: flex;
  flex-direction: column;
  gap: 2px;
  color: var(--text-2);
}
.preview-error {
  color: var(--error);
}
.override-box {
  flex: 1;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 8px 12px;
}
.override-hint {
  font-size: 12px;
  color: var(--text-3);
  margin-bottom: 2px;
}
.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
.muted {
  color: var(--text-3);
}
</style>