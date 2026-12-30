<template>
  <div class="page" v-if="run">
    <div class="page-header">
      <div class="detail-head">
        <n-button quaternary circle size="small" @click="back">
          <template #icon><ArrowLeft :size="18" /></template>
        </n-button>
        <div>
          <h1 class="page-title">执行详情</h1>
          <p class="page-desc mono">{{ run.id }}</p>
        </div>
      </div>
      <div class="page-actions">
        <n-button v-if="isActive" type="error" ghost @click="cancelRun">取消任务</n-button>
        <n-button type="primary" :loading="rerunning" :disabled="isActive" @click="doRerun">
          <template #icon><RotateCcw :size="15" /></template>
          重跑
        </n-button>
      </div>
    </div>

    <div class="card overview-card">
      <div class="overview-top">
        <StatusTag :status="run.status" />
        <span class="overview-flow">{{ run.flow_name }}</span>
        <span v-if="run.error_message" class="overview-error">{{ run.error_message }}</span>
      </div>
      <div class="info-grid">
        <div class="info-item">
          <div class="info-label">开始时间</div>
          <div class="info-value mono">{{ formatDateTime(run.start_time) }}</div>
        </div>
        <div class="info-item">
          <div class="info-label">结束时间</div>
          <div class="info-value mono">{{ formatDateTime(run.end_time) }}</div>
        </div>
        <div class="info-item">
          <div class="info-label">耗时</div>
          <div class="info-value">{{ formatDuration(run.duration_ms) }}</div>
        </div>
        <div class="info-item">
          <div class="info-label">退出码</div>
          <div class="info-value">{{ run.exit_code === null || run.exit_code === undefined ? '—' : run.exit_code }}</div>
        </div>
        <div class="info-item">
          <div class="info-label">触发方式</div>
          <div class="info-value">{{ TRIGGER_TYPE[run.trigger_type] || run.trigger_type }}</div>
        </div>
        <div class="info-item">
          <div class="info-label">创建时间</div>
          <div class="info-value mono">{{ formatDateTime(run.created_at) }}</div>
        </div>
      </div>

      <div class="params-line">
        <span class="info-label">参数</span>
        <template v-if="paramEntries.length">
          <n-tag v-for="[k, v] in paramEntries" :key="k" size="small" :bordered="false" round>
            {{ k }}={{ v }}
          </n-tag>
        </template>
        <span v-else class="muted">无</span>
      </div>

      <div class="command-box">
        <span class="command-text mono selectable">{{ commandText }}</span>
        <n-button text type="primary" size="small" @click="copyCommand">复制</n-button>
      </div>
    </div>

    <div class="card tabs-card">
      <n-tabs v-model:value="activeTab" type="line" animated>
        <n-tab-pane name="log" tab="日志">
          <div class="log-toolbar">
            <div class="log-toolbar-left">
              <n-switch v-model:value="autoScroll" size="small" />
              <span>自动滚动</span>
            </div>
            <n-button v-if="run.log_path" text type="primary" size="small" @click="openLogFile">打开日志文件</n-button>
          </div>
          <div ref="logEl" class="log-console">{{ content || '（暂无日志输出）' }}</div>
        </n-tab-pane>
        <n-tab-pane name="video" tab="录屏">
          <div v-if="isActive && run.video_path" class="video-empty">正在录屏，任务结束后可回放…</div>
          <div v-else-if="!run.video_path" class="video-empty">该次执行未开启录屏</div>
          <div v-else class="video-wrap">
            <template v-if="videoError">
              <div class="video-empty">{{ videoError }}</div>
            </template>
            <template v-else>
              <video v-if="videoUrl" class="video-player" controls preload="auto" :src="videoUrl"></video>
              <div v-else class="video-empty">正在加载录屏…</div>
            </template>
            <div class="video-actions">
              <span class="muted mono video-path">{{ run.video_path }}</span>
              <n-button text type="primary" size="small" @click="openVideoFile">用系统播放器打开</n-button>
            </div>
          </div>
        </n-tab-pane>
      </n-tabs>
    </div>
  </div>

  <div v-else class="page">
    <div class="card placeholder-card">
      <p>{{ errorMsg || '加载中…' }}</p>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useMessage } from 'naive-ui'
import { ArrowLeft, RotateCcw } from 'lucide-vue-next'
import StatusTag from '../components/StatusTag.vue'
import { apiCall, onEvent } from '../bridge'
import { store } from '../store'
import { TRIGGER_TYPE, formatDateTime, formatDuration } from '../labels'

const props = defineProps({
  runId: { type: [String, Number], default: '' },
  tab: { type: String, default: 'log' }
})
const message = useMessage()

const run = ref(null)
const content = ref('')
const errorMsg = ref('')
const activeTab = ref(props.tab === 'video' ? 'video' : 'log')
const autoScroll = ref(true)
const rerunning = ref(false)
const logEl = ref(null)
const videoUrl = ref('')
const videoError = ref('')
const unsubs = []

const isActive = computed(() => !!run.value && ['queued', 'running'].includes(run.value.status))
const paramEntries = computed(() => {
  const params = (run.value && run.value.params) || {}
  return Object.entries(params).map(([k, v]) => [k, typeof v === 'boolean' ? (v ? '是' : '否') : v])
})
const commandText = computed(() => {
  const cmd = (run.value && run.value.command) || []
  return cmd.length ? cmd.join(' ') : '—'
})

function scrollBottom() {
  if (!autoScroll.value) return
  nextTick(() => {
    const el = logEl.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

async function loadLog() {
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

async function loadVideo() {
  videoError.value = ''
  videoUrl.value = ''
  if (!run.value || !run.value.video_path) return
  try {
    const res = await apiCall('get_run_video_url', props.runId)
    if (res && res.ok) {
      videoUrl.value = res.url
    } else {
      videoError.value = (res && res.message) || '录屏加载失败'
    }
  } catch (err) {
    videoError.value = String(err && err.message ? err.message : err)
  }
}

async function openVideoFile() {
  try {
    const res = await apiCall('open_path', run.value.video_path)
    if (res && !res.ok) message.error(res.message || '打开失败')
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  }
}

async function load() {
  errorMsg.value = ''
  try {
    const res = await apiCall('get_run', props.runId)
    if (res && res.ok) {
      run.value = res.run
      await loadLog()
      if (run.value.video_path && !['queued', 'running'].includes(run.value.status)) {
        loadVideo()
      }
    } else {
      errorMsg.value = (res && res.message) || '执行记录不存在'
    }
  } catch (err) {
    errorMsg.value = String(err && err.message ? err.message : err)
  }
}

watch(activeTab, (tab) => {
  if (tab === 'video' && run.value && run.value.video_path && !videoUrl.value && !videoError.value && !isActive.value) {
    loadVideo()
  }
})

function back() {
  store.navigate('runs')
}

async function cancelRun() {
  try {
    const res = await apiCall('cancel_run', props.runId)
    if (res && res.ok) message.info('已请求取消，等待进程结束')
    else message.error((res && res.message) || '取消失败')
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  }
}

async function doRerun() {
  if (rerunning.value) return
  rerunning.value = true
  try {
    const res = await apiCall('rerun', props.runId)
    if (res && res.ok) {
      message.success('已提交重跑')
      store.navigate('run-detail', { runId: res.run_id })
    } else {
      message.error((res && res.message) || '重跑失败')
    }
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  } finally {
    rerunning.value = false
  }
}

async function copyCommand() {
  const ok = await apiCall('copy_text', commandText.value)
  if (ok) message.success('命令行已复制')
  else message.error('复制失败')
}

async function openLogFile() {
  try {
    const res = await apiCall('open_path', run.value.log_path)
    if (res && !res.ok) message.error(res.message || '打开失败')
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  }
}

onMounted(async () => {
  await load()
  unsubs.push(
    onEvent('log_appended', (d) => {
      if (!d || d.run_id !== props.runId) return
      if (Array.isArray(d.lines) && d.lines.length) {
        content.value += d.lines.join('\n') + '\n'
        scrollBottom()
      }
    })
  )
  unsubs.push(
    onEvent('run_updated', async (d) => {
      if (!d || d.id !== props.runId) return
      run.value = d
      if (!['queued', 'running'].includes(d.status)) {
        await loadLog()
        if (d.video_path) loadVideo()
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
.detail-head {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}
.overview-card {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.overview-top {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.overview-flow {
  font-size: 18px;
  font-weight: 700;
  color: var(--text);
}
.overview-error {
  font-size: 12px;
  color: var(--error);
}
.info-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 12px 16px;
}
.info-item {
  min-width: 0;
}
.info-label {
  font-size: 12px;
  color: var(--text-3);
  margin-bottom: 4px;
}
.info-value {
  font-size: 13px;
  color: var(--text);
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.params-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.params-line .info-label {
  margin-bottom: 0;
}
.command-box {
  display: flex;
  align-items: center;
  gap: 10px;
  background: #f5f7fa;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 8px 12px;
}
.command-text {
  flex: 1;
  min-width: 0;
  font-size: 12px;
  color: var(--text-2);
  word-break: break-all;
  user-select: text;
}
.tabs-card {
  padding-top: 6px;
}
.log-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding: 4px 0 10px;
}
.log-toolbar-left {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--text-2);
}
.log-console {
  height: clamp(280px, 48vh, 480px);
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
.video-empty {
  padding: 36px 0;
  text-align: center;
  color: var(--text-3);
  font-size: 13px;
  background: #fafbfc;
  border-radius: 8px;
}
.video-wrap {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.video-player {
  width: 100%;
  max-height: 460px;
  background: #000;
  border-radius: 8px;
  outline: none;
}
.video-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 12px;
}
.video-path {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.muted {
  color: var(--text-3);
  font-size: 12px;
}
@media (max-width: 1280px) {
  .info-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
@media (max-width: 900px) {
  .info-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 600px) {
  .info-grid {
    grid-template-columns: 1fr;
  }
}
</style>