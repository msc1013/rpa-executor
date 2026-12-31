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
            <div class="setting-desc">{{ activationDesc }}</div>
          </div>
          <div class="setting-control">
            <n-tag v-if="status.activated" type="success" size="small" :bordered="false" round>已激活</n-tag>
            <n-tag v-else-if="status.expired" type="warning" size="small" :bordered="false" round>已过期</n-tag>
            <n-tag v-else type="warning" size="small" :bordered="false" round>未激活</n-tag>
          </div>
        </div>
        <div class="setting-row">
          <div>
            <div class="setting-label">有效期</div>
            <div class="setting-desc">{{ expiryDesc }}</div>
          </div>
          <div class="setting-control">
            <span v-if="status.permanent" class="expiry-text">永久有效</span>
            <span v-else-if="status.expires_at_local" class="expiry-text mono">{{ status.expires_at_local }}</span>
            <span v-else class="expiry-text muted">—</span>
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
            <div class="setting-desc">更换激活码或续期后重新粘贴激活码</div>
          </div>
          <div class="setting-control">
            <n-button size="small" type="primary" ghost @click="store.showActivation = true">重新激活</n-button>
          </div>
        </div>
      </div>
    </div>

    <div class="card">
      <div class="card-title">
        <span>飞书通知</span>
        <span class="card-sub">剩余不足 3 天每天 12:00 提醒，过期时通知一次</span>
      </div>
      <div class="setting-row">
        <div>
          <div class="setting-label">启用飞书通知</div>
          <div class="setting-desc">授权即将到期和已过期时发送飞书卡片，通知内容会 @所有人</div>
        </div>
        <div class="setting-control">
          <n-switch v-model:value="form.feishu_enabled" size="small" />
        </div>
      </div>
      <div class="setting-row">
        <div>
          <div class="setting-label">通知方式</div>
          <div class="setting-desc">自建应用机器人或群自定义机器人 Webhook</div>
        </div>
        <div class="setting-control">
          <n-radio-group v-model:value="form.feishu_mode" size="small">
            <n-radio-button value="app">自建应用机器人</n-radio-button>
            <n-radio-button value="webhook">群机器人 Webhook</n-radio-button>
          </n-radio-group>
        </div>
      </div>

      <template v-if="form.feishu_mode === 'app'">
        <div class="setting-row">
          <div>
            <div class="setting-label">AppID</div>
            <div class="setting-desc">飞书自建应用的 App ID</div>
          </div>
          <div class="setting-control feishu-control">
            <n-input v-model:value="form.feishu_app_id" size="small" placeholder="cli_xxxxxxxx" />
          </div>
        </div>
        <div class="setting-row">
          <div>
            <div class="setting-label">AppSecret</div>
            <div class="setting-desc">保存在本机数据库中</div>
          </div>
          <div class="setting-control feishu-control">
            <n-input v-model:value="form.feishu_app_secret" type="password" show-password-on="click" size="small" placeholder="飞书应用 App Secret" />
          </div>
        </div>
        <div class="setting-row">
          <div>
            <div class="setting-label">通知群</div>
            <div class="setting-desc">读取的是应用机器人已加入的群聊；需要飞书应用具备群列表权限</div>
          </div>
          <div class="setting-control feishu-control">
            <div class="feishu-chat-box">
              <div v-if="!manualChat" class="feishu-chat-row">
                <n-select
                  v-model:value="form.feishu_chat_id"
                  :options="chatSelectOptions"
                  filterable
                  clearable
                  :loading="chatLoading"
                  placeholder="选择通知群"
                  @update:value="onChatChange"
                  style="flex: 1; min-width: 180px"
                />
                <n-button size="small" :loading="chatLoading" @click="loadChats">读取群列表</n-button>
                <n-button size="small" text type="primary" @click="manualChat = true">手动填写</n-button>
              </div>
              <div v-else class="feishu-chat-row">
                <n-input v-model:value="form.feishu_chat_id" size="small" placeholder="输入 chat_id（oc_...）" />
                <n-button size="small" text type="primary" @click="manualChat = false">从列表选择</n-button>
              </div>
              <div v-if="form.feishu_chat_name" class="feishu-selected-hint">当前群：{{ form.feishu_chat_name }}</div>
            </div>
          </div>
        </div>
      </template>

      <template v-else>
        <div class="setting-row">
          <div>
            <div class="setting-label">Webhook 地址</div>
            <div class="setting-desc">飞书群自定义机器人的 Webhook URL</div>
          </div>
          <div class="setting-control feishu-control">
            <n-input v-model:value="form.feishu_webhook_url" size="small" placeholder="https://open.feishu.cn/open-apis/bot/v2/hook/..." />
          </div>
        </div>
        <div class="setting-row">
          <div>
            <div class="setting-label">加签密钥</div>
            <div class="setting-desc">可选；若自定义机器人开启“签名校验”则填写</div>
          </div>
          <div class="setting-control feishu-control">
            <n-input v-model:value="form.feishu_webhook_secret" type="password" show-password-on="click" size="small" placeholder="未开启签名校验可留空" />
          </div>
        </div>
      </template>

      <div class="setting-row">
        <div>
          <div class="setting-label">测试通知</div>
          <div class="setting-desc">使用当前表单参数发送一条测试卡片（会 @所有人）</div>
        </div>
        <div class="setting-control">
          <n-button size="small" :loading="testingFeishu" @click="sendTestFeishu">发送测试通知</n-button>
        </div>
      </div>
      <div v-if="feishuMsg.text" class="feishu-msg" :class="feishuMsg.type">{{ feishuMsg.text }}</div>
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
  auto_start: false,
  feishu_enabled: false,
  feishu_mode: 'app',
  feishu_app_id: '',
  feishu_app_secret: '',
  feishu_chat_id: '',
  feishu_chat_name: '',
  feishu_webhook_url: '',
  feishu_webhook_secret: ''
})

const screenOptions = [
  { label: '主屏', value: 'primary' }
]

const status = computed(() => store.bootstrap?.status || {})
const version = computed(() => store.bootstrap?.app_version || '')
const dataDirText = '安装目录\\data'

const activationDesc = computed(() => {
  if (status.value.activated) {
    return status.value.permanent ? '已激活，永久有效' : '已激活，到期后需重新激活'
  }
  if (status.value.expired) return status.value.reason || '授权已到期，请重新激活'
  return '软件未激活，请先完成激活'
})
const expiryDesc = computed(() => {
  if (status.value.permanent) return '无时间限制'
  if (status.value.expired) return '授权已到期'
  if (status.value.expires_at_local) {
    const days = status.value.days_left
    if (days === null || days === undefined) return '限时授权'
    return days <= 0 ? '剩余不足 1 天' : `剩余 ${days} 天`
  }
  return '—'
})

const chatOptions = ref([])
const chatLoading = ref(false)
const manualChat = ref(false)
const testingFeishu = ref(false)
const feishuMsg = reactive({ type: '', text: '' })
const chatSelectOptions = computed(() => {
  const list = chatOptions.value.slice()
  if (form.feishu_chat_id && !list.some((o) => o.value === form.feishu_chat_id)) {
    list.unshift({ label: form.feishu_chat_name || form.feishu_chat_id, value: form.feishu_chat_id })
  }
  return list
})

function setFeishuMsg(type, text) {
  feishuMsg.type = type
  feishuMsg.text = text || ''
}

function onChatChange(value) {
  form.feishu_chat_id = value || ''
  const found = chatSelectOptions.value.find((o) => o.value === value)
  form.feishu_chat_name = found ? found.label : ''
}

async function loadChats() {
  if (chatLoading.value) return
  const appId = (form.feishu_app_id || '').trim()
  const secret = (form.feishu_app_secret || '').trim()
  if (!appId || !secret) {
    message.warning('请先填写 AppID 和 AppSecret')
    return
  }
  chatLoading.value = true
  setFeishuMsg('info', '正在读取机器人已加入的群列表…')
  try {
    const res = await apiCall('list_feishu_chats', appId, secret)
    if (res && res.ok) {
      chatOptions.value = (res.chats || []).map((c) => ({
        label: c.name || c.chat_id,
        value: c.chat_id
      }))
      if (form.feishu_chat_id) onChatChange(form.feishu_chat_id)
      const count = chatOptions.value.length
      if (count === 0) {
        setFeishuMsg('warn', '没有读取到群聊：请确认机器人已加入群，且应用已开通群列表权限并发布')
      } else {
        setFeishuMsg('ok', `读取到 ${count} 个机器人已加入的群，请在下拉列表中选择`)
      }
    } else {
      const msg = (res && res.message) || '读取群列表失败'
      setFeishuMsg('err', msg)
      message.error(msg)
    }
  } catch (err) {
    const msg = String(err && err.message ? err.message : err)
    setFeishuMsg('err', msg)
    message.error(msg)
  } finally {
    chatLoading.value = false
  }
}

function feishuConfigPayload() {
  return {
    feishu_mode: form.feishu_mode,
    feishu_app_id: (form.feishu_app_id || '').trim(),
    feishu_app_secret: (form.feishu_app_secret || '').trim(),
    feishu_chat_id: (form.feishu_chat_id || '').trim(),
    feishu_webhook_url: (form.feishu_webhook_url || '').trim(),
    feishu_webhook_secret: (form.feishu_webhook_secret || '').trim()
  }
}

async function sendTestFeishu() {
  if (testingFeishu.value) return
  testingFeishu.value = true
  setFeishuMsg('info', '正在发送测试通知…')
  try {
    const res = await apiCall('test_feishu_notification', feishuConfigPayload())
    if (res && res.ok) {
      setFeishuMsg('ok', res.message || '测试通知已发送（包含@所有人）')
      message.success('测试通知已发送')
    } else {
      const msg = (res && res.message) || '发送测试通知失败'
      setFeishuMsg('err', msg)
      message.error(msg)
    }
  } catch (err) {
    const msg = String(err && err.message ? err.message : err)
    setFeishuMsg('err', msg)
    message.error(msg)
  } finally {
    testingFeishu.value = false
  }
}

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
.card-sub {
  font-size: 12px;
  font-weight: 400;
  color: var(--text-3);
}
.expiry-text {
  font-size: 13px;
  color: var(--text-2);
}
.expiry-text.muted {
  color: var(--text-3);
}
.feishu-control {
  min-width: 0;
  width: min(420px, 100%);
}
.feishu-control :deep(.n-input) {
  width: 100%;
}
.feishu-chat-box {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.feishu-chat-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.feishu-chat-row :deep(.n-input) {
  flex: 1;
  min-width: 180px;
}
.feishu-selected-hint {
  font-size: 12px;
  color: var(--text-3);
  text-align: right;
}
.feishu-msg {
  margin-top: 8px;
  padding: 8px 10px;
  border-radius: 6px;
  font-size: 12px;
  line-height: 1.5;
  word-break: break-all;
}
.feishu-msg.ok {
  background: #f6ffed;
  border: 1px solid #b7eb8f;
  color: #389e0d;
}
.feishu-msg.warn {
  background: #fffbe6;
  border: 1px solid #ffe58f;
  color: #d48806;
}
.feishu-msg.err {
  background: #fff2f0;
  border: 1px solid #ffccc7;
  color: #cf1322;
}
.feishu-msg.info {
  background: #e6f4ff;
  border: 1px solid #91caff;
  color: #0958d9;
}
@media (max-width: 1280px) {
  .demo-actions {
    min-width: 0;
  }
}
</style>