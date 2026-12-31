<template>
  <div v-if="store.loading" class="splash">
    <div class="splash-logo"><AppLogo :size="28" /></div>
    <div>正在启动…</div>
  </div>

  <div v-else-if="store.loadError" class="splash">
    <div class="splash-logo"><AppLogo :size="28" /></div>
    <div style="color: var(--error)">{{ store.loadError }}</div>
  </div>

  <n-config-provider v-else :theme-overrides="themeOverrides" :locale="zhCN" :date-locale="dateZhCN">
    <n-message-provider>
      <n-dialog-provider>
        <div class="app-shell">
        <aside class="sidebar">
          <div class="brand">
            <div class="brand-logo"><AppLogo :size="20" /></div>
            <span class="brand-name">RPA执行器</span>
          </div>
          <nav class="nav">
            <button
              v-for="item in navItems"
              :key="item.key"
              class="nav-item"
              :class="{ active: activeKey === item.key }"
              @click="store.navigate(item.key)"
            >
              <component :is="item.icon" :size="18" :stroke-width="1.8" />
              <span>{{ item.label }}</span>
            </button>
          </nav>
          <div class="sidebar-footer">
            <span class="status-dot" :class="store.activated ? 'ok' : 'off'"></span>
            <span>{{ store.activated ? '已激活' : (store.bootstrap?.status?.expired ? '已过期' : '未激活') }}</span>
            <span class="ver">v{{ version }}</span>
          </div>
        </aside>

        <main ref="mainEl" class="main">
          <component :is="currentComponent" v-bind="store.params" :key="viewKey" />
        </main>

        <ActivationView
          v-if="!store.activated || store.showActivation"
          :can-close="store.activated"
          @close="store.showActivation = false"
        />
        </div>
      </n-dialog-provider>
    </n-message-provider>
  </n-config-provider>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { zhCN, dateZhCN } from 'naive-ui'
import { LayoutDashboard, List, Clock, History, Settings } from 'lucide-vue-next'
import AppLogo from './components/AppLogo.vue'
import { themeOverrides } from './theme'
import { store } from './store'
import { apiCall } from './bridge'
import ActivationView from './views/ActivationView.vue'
import DashboardView from './views/DashboardView.vue'
import FlowListView from './views/FlowListView.vue'
import FlowEditView from './views/FlowEditView.vue'
import ScheduleView from './views/ScheduleView.vue'
import RunListView from './views/RunListView.vue'
import RunDetailView from './views/RunDetailView.vue'
import SettingsView from './views/SettingsView.vue'

const navItems = [
  { key: 'dashboard', label: '看板', icon: LayoutDashboard },
  { key: 'flows', label: '流程列表', icon: List },
  { key: 'schedules', label: '定时计划', icon: Clock },
  { key: 'runs', label: '执行记录', icon: History },
  { key: 'settings', label: '设置', icon: Settings }
]

const viewMap = {
  dashboard: DashboardView,
  flows: FlowListView,
  'flow-edit': FlowEditView,
  schedules: ScheduleView,
  runs: RunListView,
  'run-detail': RunDetailView,
  settings: SettingsView
}

const NAV_PARENT = { 'flow-edit': 'flows', 'run-detail': 'runs' }

const currentComponent = computed(() => viewMap[store.currentView] || DashboardView)
const activeKey = computed(() => NAV_PARENT[store.currentView] || store.currentView)
const viewKey = computed(() => `${store.currentView}:${JSON.stringify(store.params || {})}`)
const version = computed(() => store.bootstrap?.app_version || '')
const mainEl = ref(null)

// 切换页面时重置主内容区滚动位置
watch(
  () => [store.currentView, JSON.stringify(store.params || {})],
  async () => {
    await nextTick()
    if (mainEl.value) mainEl.value.scrollTop = 0
  }
)

let activationTimer = null

async function refreshActivationStatus() {
  if (!store.bootstrap) return
  try {
    const res = await apiCall('get_activation_info')
    if (res && res.ok) {
      store.bootstrap.status = { ...(store.bootstrap.status || {}), ...res }
    }
  } catch (err) {
    // 状态轮询失败不打断界面
  }
}

onMounted(async () => {
  await store.refresh()
  if (!store.activated) store.showActivation = true
  activationTimer = setInterval(refreshActivationStatus, 30000)
})

onBeforeUnmount(() => {
  clearInterval(activationTimer)
})
</script>