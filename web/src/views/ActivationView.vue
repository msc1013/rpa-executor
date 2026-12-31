<template>
  <div class="activation-mask">
    <div class="activation-card">
      <div class="activation-logo">
        <AppLogo :size="30" />
      </div>
      <h2 class="activation-title">激活 RPA执行器</h2>
      <p class="activation-sub">请将下方安装码发送给管理员获取激活码</p>
      <div v-if="status.expired || status.reason && status.reason !== '未激活'" class="activation-reason">
        {{ status.reason || '授权已到期，请重新激活' }}
      </div>
      <div v-else-if="status.expires_at_local && !status.permanent" class="activation-expire-info">
        当前授权有效期至 {{ status.expires_at_local }}
      </div>

      <div class="install-code-box">
        <span class="install-code-text selectable">{{ installCode }}</span>
        <n-button size="small" type="primary" ghost @click="copyCode">
          <template #icon>
            <component :is="copied ? Check : Copy" :size="15" />
          </template>
          {{ copied ? '已复制' : '复制' }}
        </n-button>
      </div>

      <n-input
        v-model:value="code"
        type="textarea"
        :autosize="{ minRows: 3, maxRows: 4 }"
        placeholder="粘贴激活码"
        :disabled="submitting"
        @keydown.enter.exact.prevent="submit"
      />

      <div class="activation-error">{{ error }}</div>

      <n-button
        type="primary"
        size="large"
        block
        :loading="submitting"
        @click="submit"
      >
        激活
      </n-button>

      <button v-if="canClose" class="activation-footer-link" @click="$emit('close')">取消</button>
      <button v-else class="activation-footer-link" @click="quit">退出</button>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { Copy, Check } from 'lucide-vue-next'
import AppLogo from '../components/AppLogo.vue'
import { apiCall } from '../bridge'
import { store } from '../store'

defineProps({ canClose: { type: Boolean, default: false } })
defineEmits(['close'])

const code = ref('')
const error = ref('')
const submitting = ref(false)
const copied = ref(false)

const installCode = computed(() => store.bootstrap?.status?.install_code || '—')
const status = computed(() => store.bootstrap?.status || {})

async function copyCode() {
  const text = installCode.value
  if (!text || text === '—') return
  try {
    const ok = await apiCall('copy_text', text)
    if (!ok) {
      error.value = '复制失败，请手动选中复制'
      return
    }
    copied.value = true
    setTimeout(() => (copied.value = false), 1500)
  } catch (err) {
    error.value = '复制失败，请手动选中复制'
  }
}

async function submit() {
  if (submitting.value) return
  const value = code.value.trim()
  if (!value) {
    error.value = '请输入激活码'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    const res = await apiCall('activate', value)
    if (res && res.ok) {
      // 刷新 bootstrap 状态并关闭弹窗
      if (store.bootstrap) store.bootstrap.status = res.status
      store.showActivation = false
      store.navigate('dashboard')
    } else {
      error.value = (res && res.message) || '激活失败'
    }
  } catch (err) {
    error.value = String(err && err.message ? err.message : err)
  } finally {
    submitting.value = false
  }
}

async function quit() {
  try {
    await apiCall('quit_app')
  } catch (err) {
    window.close()
  }
}
</script>