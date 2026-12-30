import { h, ref } from 'vue'
import { NButton, NTooltip } from 'naive-ui'

// 表格列宽持久化：记录用户拖拽后的列宽到 localStorage
export function useColumnWidths(storageKey) {
  let initial = {}
  try {
    const parsed = JSON.parse(localStorage.getItem(storageKey) || '{}')
    if (parsed && typeof parsed === 'object') initial = parsed
  } catch (err) {
    initial = {}
  }
  const widths = ref(initial)

  function apply(columns) {
    const map = widths.value || {}
    return columns.map((col) => {
      if (col.key && map[col.key] != null && Number.isFinite(Number(map[col.key]))) {
        const min = Number(col.minWidth) || 0
        return { ...col, width: Math.max(Number(map[col.key]), min) }
      }
      return col
    })
  }

  function onColumnResize(resizedWidth, limitedWidth, column) {
    if (!column || !column.key) return
    const width = Math.round(Number(limitedWidth || resizedWidth))
    if (!width) return
    const next = { ...(widths.value || {}), [column.key]: width }
    widths.value = next
    try {
      localStorage.setItem(storageKey, JSON.stringify(next))
    } catch (err) {
      /* ignore */
    }
  }

  return { apply, onColumnResize }
}

// 单行省略文本 + 悬停显示完整内容
export function ellipsisTip(text, options = {}) {
  const { tooltip, cls = '' } = options
  const display = text === null || text === undefined || text === '' ? '—' : String(text)
  const full = tooltip === null || tooltip === undefined || tooltip === '' ? display : String(tooltip)
  return h(
    NTooltip,
    { trigger: 'hover', placement: 'top-start', showArrow: false },
    {
      trigger: () => h('div', { class: ['cell-ellipsis', cls] }, display),
      default: () => h('div', { class: 'cell-tooltip' }, full)
    }
  )
}

// 可点击链接按钮：单行省略 + 悬停显示完整内容
export function ellipsisLinkButton(text, tooltip, onClick) {
  const display = text === null || text === undefined || text === '' ? '—' : String(text)
  const full = tooltip === null || tooltip === undefined || tooltip === '' ? display : String(tooltip)
  return h(
    NTooltip,
    { trigger: 'hover', placement: 'top-start', showArrow: false },
    {
      trigger: () =>
        h(
          NButton,
          { text: true, type: 'primary', size: 'small', class: 'cell-link-btn', onClick },
          { default: () => display }
        ),
      default: () => h('div', { class: 'cell-tooltip' }, full)
    }
  )
}
