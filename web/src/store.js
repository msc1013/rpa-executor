import { reactive } from 'vue'
import { apiCall } from './bridge'

const VIEWS = ['dashboard', 'flows', 'flow-edit', 'schedules', 'runs', 'run-detail', 'settings']
const rawHash = decodeURIComponent(String(window.location.hash || '').replace(/^#/, ''))
const [hashViewRaw, hashQuery] = rawHash.split('?')
const initialView = VIEWS.includes(hashViewRaw) ? hashViewRaw : 'dashboard'
const initialParams = {}
if (hashQuery) {
  for (const [k, v] of new URLSearchParams(hashQuery).entries()) {
    initialParams[k] = /^\d+$/.test(v) ? Number(v) : v
  }
}

export const store = reactive({
  loading: true,
  bootstrap: null,
  currentView: initialView,
  params: initialParams,
  showActivation: false,
  loadError: '',

  navigate(view, params = {}) {
    this.currentView = view
    this.params = params
  },

  async refresh() {
    try {
      this.bootstrap = await apiCall('get_bootstrap')
      this.loadError = ''
    } catch (err) {
      this.loadError = String(err && err.message ? err.message : err)
    } finally {
      this.loading = false
    }
    return this.bootstrap
  },

  get activated() {
    return !!(this.bootstrap && this.bootstrap.status && this.bootstrap.status.activated)
  }
})