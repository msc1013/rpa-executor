<template>
  <n-drawer :show="show" :width="780" placement="right" @update:show="(v) => emit('update:show', v)">
    <n-drawer-content :title="`执行日志 · ${flowName || run?.flow_name || ''}`" closable :body-content-style="bodyStyle">
      <div class="log-meta">
        <StatusTag :status="run?.status" />
        <span class="meta-item">退出码：<b>{{ run?.exit_code ?? '—' }}</b></span>
        <span class="meta-item">耗时：<b>{{ formatDuration(run?.duration_ms) }}</b></span>
        <span class="meta-item">开始：<b>{{ formatDateTime(run?.start_time) }}</b></span>
        <span class="meta-item mono run-id">{{ runId }}</span>
      </div>
      <div class="log-toolbar">
        <div class="log-toolbar-left">
          <n-switch v-model:value="autoScroll" size="small" />
          <span>自动滚动</span>
        </div>
        <n-button
          v-if="run && ['queued', 'running'].includes(run.status)"
          size="small"
          type="error"
          ghost
          @click="cancelRun"
        >
          取消任务
        </n-button>
      </div>
      <div ref="logEl" class="log-console">{{ content || '（暂无日志输出）' }}</div>
    </n-drawer-content>
  </n-drawer>
</template>

<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useMessage } from 'naive-ui'
import StatusTag from './StatusTag.vue'
import { apiCall, onEvent } from '../bridge'
import { formatDateTime, formatDuration } from '../labels'

const props = defineProps({
  show: { type: Boolean, default: false },
  runId: { type: String, default: '' },
  flowName: { type: String, default: '' }
})
const emit = defineEmits(['update:show'])
const message = useMessage()
const content = ref('')
const run = ref(null)
const autoScroll = ref(true)
const logEl = ref(null)
const unsubs = []
const bodyStyle = {
  display: 'flex',
  flexDirection: 'column',
  overflow: 'hidden',
  paddingBottom: '16px'
}

function scrollBottom() {
  if (!autoScroll.value) return
  nextTick(() => {
    const el = logEl.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

async function init() {
  if (!props.runId) return
  content.value = ''
  run.value = null
  try {
    const r = await apiCall('get_run', props.runId)
    if (r && r.ok) run.value = r.run
    const log = await apiCall('get_run_log', props.runId, 0)
    if (log && log.ok) content.value = log.content || ''
    scrollBottom()
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  }
}

watch(
  () => [props.show, props.runId],
  ([show]) => {
    if (show) init()
  }
)

async function cancelRun() {
  try {
    const res = await apiCall('cancel_run', props.runId)
    if (res && res.ok) message.info('已请求取消，等待进程结束')
    else message.error((res && res.message) || '取消失败')
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  }
}

onMounted(() => {
  unsubs.push(
    onEvent('log_appended', (d) => {
      if (!props.show || !d || d.run_id !== props.runId) return
      if (Array.isArray(d.lines) && d.lines.length) {
        content.value += d.lines.join('\n') + '\n'
        scrollBottom()
      }
    })
  )
  unsubs.push(
    onEvent('run_updated', async (d) => {
      if (!props.show || !d || d.id !== props.runId) return
      run.value = d
      if (!['queued', 'running'].includes(d.status)) {
        // 终态时整体同步一次日志，防止事件丢失
        try {
          const log = await apiCall('get_run_log', props.runId, 0)
          if (log && log.ok) {
            content.value = log.content || ''
            scrollBottom()
          }
        } catch (err) {
          /* ignore */
        }
      }
    })
  )
})

onBeforeUnmount(() => {
  for (const fn of unsubs) {
    if (typeof fn === 'function') fn()
  }
})
</script>

<style scoped>
.log-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 14px;
  margin-bottom: 10px;
  font-size: 12px;
  color: var(--text-2);
}
.meta-item b {
  color: var(--text);
  font-weight: 600;
}
.run-id {
  margin-left: auto;
  color: var(--text-3);
}
.log-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}
.log-toolbar-left {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--text-2);
}
.log-console {
  flex: 1;
  min-height: 0;
  background: #0e1117;
  color: #d7e0ea;
  border-radius: 8px;
  padding: 12px 14px;
  font-family: 'Cascadia Mono', 'Consolas', 'Courier New', monospace;
  font-size: 12px;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-all;
  overflow-y: auto;
  user-select: text;
}
</style>