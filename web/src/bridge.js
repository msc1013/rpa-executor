// 前端与 Python 的桥接：调用 window.pywebview.api.* 与接收 Python 事件

// 注意：pywebview 在 before_load 阶段先注入空的 window.pywebview.api，
// 具体方法要等 finish.js 执行 _createApi 后才存在。因此这里必须等到目标方法可用再返回，
// 不能只判断 window.pywebview.api 是否真值，否则会偶发“后端接口不存在”。
export function waitForApi(timeoutMs = 20000, method = null) {
  const ready = () => {
    const api = window.pywebview && window.pywebview.api
    if (!api) return null
    if (method && typeof api[method] !== 'function') return null
    return api
  }
  return new Promise((resolve, reject) => {
    const available = ready()
    if (available) return resolve(available)

    let finished = false
    const done = () => {
      if (finished) return
      const api = ready()
      if (!api) return
      finished = true
      cleanup()
      resolve(api)
    }
    const timer = setInterval(done, 50)
    const timeout = setTimeout(() => {
      if (finished) return
      finished = true
      cleanup()
      reject(new Error('无法连接到程序后端（pywebview 未就绪）'))
    }, timeoutMs)
    const cleanup = () => {
      clearInterval(timer)
      clearTimeout(timeout)
      window.removeEventListener('pywebviewready', done)
      window.removeEventListener('load', done)
    }
    window.addEventListener('pywebviewready', done)
    // 页面加载完成时可能已就绪
    window.addEventListener('load', done)
  })
}

export async function apiCall(method, ...args) {
  const api = await waitForApi(20000, method)
  return await api[method](...args)
}

// 事件总线（Python 通过 evaluate_js 调用 window.__rpaEvents.emit）
export function initEvents() {
  const handlers = new Map()
  window.__rpaEvents = {
    on(event, cb) {
      if (!handlers.has(event)) handlers.set(event, new Set())
      handlers.get(event).add(cb)
      return () => handlers.get(event)?.delete(cb)
    },
    emit(event, data) {
      const set = handlers.get(event)
      if (!set) return
      for (const cb of set) {
        try {
          cb(data)
        } catch (err) {
          console.error('[event]', event, err)
        }
      }
    }
  }
}

export function onEvent(event, cb) {
  if (!window.__rpaEvents) initEvents()
  return window.__rpaEvents.on(event, cb)
}