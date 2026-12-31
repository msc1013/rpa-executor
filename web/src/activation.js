// 独立激活页：只依赖 pywebview API 的安装码/激活/复制/退出接口，不加载主界面代码
import './activation.css'

const codeInput = document.getElementById('codeInput')
const installCodeEl = document.getElementById('installCode')
const copyBtn = document.getElementById('copyBtn')
const copyLabel = document.getElementById('copyLabel')
const submitBtn = document.getElementById('submitBtn')
const quitBtn = document.getElementById('quitBtn')
const errorEl = document.getElementById('error')
const statusHintEl = document.getElementById('statusHint')

let installCode = ''
let submitting = false
let copiedTimer = null

function waitForApi(method, timeoutMs = 20000) {
  const ready = () => {
    const api = window.pywebview && window.pywebview.api
    if (!api || typeof api[method] !== 'function') return null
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
    window.addEventListener('load', done)
  })
}

async function init() {
  try {
    const api = await waitForApi('get_activation_info')
    const info = await api.get_activation_info()
    if (info && info.ok) {
      installCode = info.install_code || ''
      installCodeEl.textContent = installCode || '—'
      if (info.reason && info.reason !== '未激活') {
        statusHintEl.textContent = info.reason
        statusHintEl.classList.add('show')
      }
    } else {
      installCodeEl.textContent = '—'
      errorEl.textContent = (info && info.message) || '读取安装码失败'
    }
  } catch (err) {
    installCodeEl.textContent = '—'
    errorEl.textContent = String(err && err.message ? err.message : err)
  }
}

async function copyCode() {
  if (!installCode) return
  try {
    const api = await waitForApi('copy_text')
    const ok = await api.copy_text(installCode)
    if (!ok) {
      errorEl.textContent = '复制失败，请手动选中复制'
      return
    }
    errorEl.textContent = ''
    copyLabel.textContent = '已复制'
    copyBtn.disabled = true
    clearTimeout(copiedTimer)
    copiedTimer = setTimeout(() => {
      copyLabel.textContent = '复制'
      copyBtn.disabled = false
    }, 1500)
  } catch (err) {
    errorEl.textContent = '复制失败，请手动选中复制'
  }
}

async function submit() {
  if (submitting) return
  const value = codeInput.value.trim()
  if (!value) {
    errorEl.textContent = '请输入激活码'
    codeInput.focus()
    return
  }
  submitting = true
  errorEl.textContent = ''
  submitBtn.disabled = true
  submitBtn.textContent = '正在激活…'
  codeInput.disabled = true
  try {
    const api = await waitForApi('activate')
    const res = await api.activate(value)
    if (res && res.ok) {
      submitBtn.textContent = '激活成功，正在进入…'
      setTimeout(() => {
        window.location.href = './index.html'
      }, 260)
    } else {
      errorEl.textContent = (res && res.message) || '激活失败'
      submitBtn.disabled = false
      submitBtn.textContent = '激活'
      codeInput.disabled = false
      submitting = false
    }
  } catch (err) {
    errorEl.textContent = String(err && err.message ? err.message : err)
    submitBtn.disabled = false
    submitBtn.textContent = '激活'
    codeInput.disabled = false
    submitting = false
  }
}

async function quit() {
  try {
    const api = await waitForApi('quit_app')
    await api.quit_app()
  } catch (err) {
    window.close()
  }
}

copyBtn.addEventListener('click', copyCode)
submitBtn.addEventListener('click', submit)
quitBtn.addEventListener('click', quit)
codeInput.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey && !event.ctrlKey && !event.altKey && !event.metaKey) {
    event.preventDefault()
    submit()
  }
})

init()
