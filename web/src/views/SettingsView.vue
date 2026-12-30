<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h1 class="page-title">设置</h1>
        <p class="page-desc">运行参数、录屏、数据保留与激活信息</p>
      </div>
      <div class="page-actions">
        <n-button type="primary" :loading="saving" @click="save">保存设置</n-button>
      </div>
    </div>

    <div class="settings-grid">
      <div class="card">
        <h3 class="card-title">运行与调度</h3>
        <div class="setting-row">
          <div>
            <div class="setting-label">并发数</div>
            <div class="setting-desc">同时执行的任务数（录屏时建议保持 1）</div>
          </div>
          <div class="setting-control">
            <n-input-number v-model:value="form.concurrency" :min="1" :max="16" size="small" style="width: 120px" />
          </div>
        </div>
        <div class="setting-row">
          <div>
            <div class="setting-label">关闭窗口最小化到托盘</div>
            <div class="setting-desc">关闭主窗口后保持后台运行，定时任务不受影响</div>
          </div>
          <div class="setting-control">
            <n-switch v-model:value="form.close_to_tray" size="small" />
          </div>
        </div>
        <div class="setting-row">
          <div>
            <div class="setting-label">开机自启</div>
            <div class="setting-desc">写入当前用户启动项，无需管理员权限</div>
          </div>
          <div class="setting-control">
            <n-switch v-model:value="form.auto_start" size="small" />
          </div>
        </div>
      </div>

      <div class="card">
        <h3 class="card-title">录屏</h3>
        <div class="setting-row">
          <div>
            <div class="setting-label">录屏帧率</div>
            <div class="setting-desc">fps，越高越流畅、文件越大</div>
          </div>
          <div class="setting-control">
            <n-input-number v-model:value="form.record_fps" :min="1" :max="30" size="small" style="width: 120px" />
          </div>
        </div>
        <div class="setting-row">
          <div>
            <div class="setting-label">录制屏幕</div>
            <div class="setting-desc">任务开启录屏时由执行器自动录制</div>
          </div>
          <div class="setting-control">
            <n-select v-model:value="form.record_screen" size="small" :options="screenOptions" style="width: 120px" />
          </div>
        </div>
      </div>

      <div class="card">
        <h3 class="card-title">数据保留</h3>
        <div class="setting-row">
          <div>
            <div class="setting-label">日志保留天数</div>
            <div class="setting-desc">超期的 run.log 将被自动清理</div>
          </div>
          <div class="setting-control">
            <n-input-number v-model:value="form.log_retention_days" :min="1" :max="3650" size="small" style="width: 120px" />
          </div>
        </div>
        <div class="setting-row">
          <div>
            <div class="setting-label">录屏保留天数</div>
            <div class="setting-desc">超期的 screen.mp4 将被自动清理</div>
          </div>
          <div class="setting-control">
            <n-input-number v-model:value="form.video_retention_days" :min="0" :max="3650" size="small" style="width: 120px" />
          </div>
        </div>
        <div class="setting-row">
          <div>
            <div class="setting-label">数据目录</div>
            <div class="setting-desc">{{ dataDirText }}</div>
          </div>
          <div class="setting-control">
            <n-button size="small" @click="openDataDir">打开数据目录</n-button>
          </div>
        </div>
      </div>

      <div class="card">
        <h3 class="card-title">激活</h3>
        <div class="setting-row">
          <div>
            <div class="setting-label">状态</div>
            <div class="setting-desc">激活后永久有效，卸载重装需重新激活</div>
          </div>
          <div class="setting-control">
            <n-tag v-if="status.activated" type="success" size="small" :bordered="false" round>已激活</n-tag>
            <n-tag v-else type="warning" size="small" :bordered="false" round>未激活</n-tag>
          </div>
        </div>
        <div class="setting-row">
          <div>
            <div class="setting-label">安装码</div>
            <div class="setting-desc">{{ status.customer || '本机安装标识' }}</div>
          </div>
          <div class="setting-control">
            <span class="mono install-code-inline selectable">{{ status.install_code }}</span>
            <n-button size="small" @click="copyInstallCode">复制</n-button>
          </div>
        </div>
        <div class="setting-row">
          <div>
            <div class="setting-label">重新激活</div>
            <div class="setting-desc">更换激活码或重新粘贴激活码</div>
          </div>
          <div class="setting-control">
            <n-button size="small" type="primary" ghost @click="store.showActivation = true">重新激活</n-button>
          </div>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-title" style="margin-bottom: 4px">
        <span>演示数据</span>
        <n-tag v-if="demoStatus.has_demo" type="info" size="small" :bordered="false" round>
          已生成 {{ demoStatus.flows }} 个流程 · {{ demoStatus.schedules }} 个计划 · {{ demoStatus.runs }} 条记录
        </n-tag>
      </div>
      <div class="setting-row">
        <div>
          <div class="setting-label">一键生成演示数据</div>
          <div class="setting-desc">生成演示用的流程、定时计划和近 7 天执行记录（含日志），仅用于界面演示；可随时一键清除，不影响真实数据</div>
        </div>
        <div class="setting-control demo-actions">
          <n-button size="small" type="primary" :loading="demoLoading" @click="loadDemo">生成演示数据</n-button>
          <n-button size="small" type="error" ghost :disabled="!demoStatus.has_demo || demoLoading" @click="confirmClearDemo">清除演示数据</n-button>
        </div>
      </div>
    </div>

    <div class="card">
      <h3 class="card-title">关于</h3>
      <div class="setting-row">
        <div class="setting-label">版本</div>
        <div class="setting-control mono">{{ version }}</div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useDialog, useMessage } from 'naive-ui'
import { apiCall } from '../bridge'
import { store } from '../store'

const message = useMessage()
const dialog = useDialog()
const saving = ref(false)
const demoLoading = ref(false)
const demoStatus = reactive({ has_demo: false, flows: 0, schedules: 0, runs: 0 })

async function refreshDemoStatus() {
  try {
    const res = await apiCall('get_demo_status')
    if (res && res.ok) {
      demoStatus.has_demo = !!res.has_demo
      demoStatus.flows = res.flows || 0
      demoStatus.schedules = res.schedules || 0
      demoStatus.runs = res.runs || 0
    }
  } catch (err) {
    // 状态读取失败不打断设置页
  }
}

async function loadDemo() {
  if (demoLoading.value) return
  demoLoading.value = true
  try {
    const res = await apiCall('load_demo_data')
    if (res && res.ok) {
      const c = res.counts || {}
      message.success(`演示数据已生成：${c.flows || 0} 个流程、${c.schedules || 0} 个计划、${c.runs || 0} 条执行记录（运行中 ${c.running || 0} · 排队 ${c.queued || 0}）`)
      await refreshDemoStatus()
    } else {
      message.error((res && res.message) || '生成演示数据失败')
    }
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  } finally {
    demoLoading.value = false
  }
}

function confirmClearDemo() {
  dialog.warning({
    title: '清除演示数据',
    content: '确定删除所有演示用的流程、定时计划、执行记录和日志吗？真实数据不受影响。',
    positiveText: '清除',
    negativeText: '取消',
    onPositiveClick: async () => {
      demoLoading.value = true
      try {
        const res = await apiCall('clear_demo_data')
        if (res && res.ok) {
          message.success('演示数据已清除')
          await refreshDemoStatus()
        } else {
          message.error((res && res.message) || '清除演示数据失败')
        }
      } catch (err) {
        message.error(String(err && err.message ? err.message : err))
      } finally {
        demoLoading.value = false
      }
    }
  })
}

onMounted(refreshDemoStatus)

const form = reactive({
  concurrency: 1,
  record_fps: 10,
  record_screen: 'primary',
  log_retention_days: 30,
  video_retention_days: 14,
  close_to_tray: true,
  auto_start: false
})

const screenOptions = [
  { label: '主屏', value: 'primary' }
]

const status = computed(() => store.bootstrap?.status || {})
const version = computed(() => store.bootstrap?.app_version || '')
const dataDirText = '安装目录\\data'

function loadForm() {
  const s = store.bootstrap?.settings || {}
  for (const key of Object.keys(form)) {
    if (s[key] !== undefined) form[key] = s[key]
  }
}
loadForm()
watch(() => store.bootstrap?.settings, loadForm, { deep: true })

async function save() {
  saving.value = true
  try {
    const res = await apiCall('save_settings', { ...form })
    if (res && res.ok) {
      if (store.bootstrap) store.bootstrap.settings = res.settings
      message.success('设置已保存')
    } else {
      message.error(res?.message || '保存失败')
    }
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  } finally {
    saving.value = false
  }
}

async function openDataDir() {
  const res = await apiCall('open_path', '')
  if (res && !res.ok) message.error(res.message || '打开失败')
}

async function copyInstallCode() {
  const ok = await apiCall('copy_text', status.value.install_code || '')
  if (ok) message.success('安装码已复制')
  else message.error('复制失败')
}
</script>

<style scoped>
.demo-actions {
  min-width: 220px;
  gap: 8px;
}
@media (max-width: 1280px) {
  .demo-actions {
    min-width: 0;
  }
}
</style>