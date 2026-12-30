// 状态/触发方式/规则的中文标签与格式工具

export const RUN_STATUS = {
  queued: { label: '排队中', type: 'default' },
  running: { label: '运行中', type: 'info' },
  success: { label: '成功', type: 'success' },
  failed: { label: '失败', type: 'error' },
  timeout: { label: '超时', type: 'warning' },
  cancelled: { label: '已取消', type: 'default' },
  error: { label: '异常', type: 'error' }
}

export const TRIGGER_TYPE = {
  manual: '手动',
  schedule: '定时',
  rerun: '重跑'
}

export const RULE_TYPE = {
  daily: '每天',
  weekly: '每周',
  interval: '间隔',
  cron: 'Cron'
}

export function statusMeta(status) {
  return RUN_STATUS[status] || { label: status || '未知', type: 'default' }
}

export function formatDuration(ms) {
  if (ms === null || ms === undefined) return '—'
  const n = Number(ms)
  if (Number.isNaN(n)) return '—'
  if (n < 1000) return `${n}ms`
  if (n < 60000) return `${(n / 1000).toFixed(1)}s`
  const total = Math.round(n / 1000)
  return `${Math.floor(total / 60)}m${total % 60}s`
}

export function formatDateTime(text) {
  if (!text) return '—'
  return String(text).replace('T', ' ').slice(0, 19)
}