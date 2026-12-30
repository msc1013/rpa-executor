import { computed, h, onBeforeUnmount, onMounted, ref } from 'vue'
import { NButton, NTooltip } from 'naive-ui'

function readSavedWidths(storageKey) {
  try {
    const parsed = JSON.parse(localStorage.getItem(storageKey) || '{}')
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      const clean = {}
      for (const [key, value] of Object.entries(parsed)) {
        const n = Number(value)
        if (Number.isFinite(n) && n > 0) clean[key] = Math.round(n)
      }
      return clean
    }
  } catch (err) {
    /* ignore */
  }
  return {}
}

function stripInternal(col) {
  const { flexWeight, _flex, _fixedWidth, _weight, _min, _max, ...rest } = col
  return rest
}

function layoutAutoColumns(base, containerWidth) {
  const flexCols = base.filter((c) => c._flex)
  const fixedCols = base.filter((c) => !c._flex)
  const fixedSum = fixedCols.reduce((s, c) => s + c._fixedWidth, 0)
  const minTotal = fixedSum + flexCols.reduce((s, c) => s + c._min, 0)
  const target = Math.max(Math.floor(containerWidth || 0), minTotal)

  const widths = new Map(flexCols.map((c) => [c.key, c._min]))
  let remaining = target - minTotal
  let active = flexCols.slice()

  while (remaining > 0.5 && active.length) {
    const weightSum = active.reduce((s, c) => s + (c._weight || 1), 0)
    let capped = false
    const nextActive = []
    for (const c of active) {
      const share = remaining * ((c._weight || 1) / weightSum)
      const cur = widths.get(c.key)
      if (cur + share >= c._max - 0.01) {
        widths.set(c.key, c._max)
        remaining -= Math.max(0, c._max - cur)
        capped = true
      } else {
        nextActive.push(c)
      }
    }
    if (!capped) {
      for (const c of active) {
        widths.set(c.key, widths.get(c.key) + remaining * ((c._weight || 1) / weightSum))
      }
      remaining = 0
      break
    }
    active = nextActive
    if (remaining < 0) remaining = 0
  }

  if (remaining > 0.5) {
    const weightSum = flexCols.reduce((s, c) => s + (c._weight || 1), 0)
    for (const c of flexCols) {
      widths.set(c.key, widths.get(c.key) + remaining * ((c._weight || 1) / weightSum))
    }
  }

  const cols = base.map((c) => {
    const width = c._flex ? Math.round(widths.get(c.key)) : c._fixedWidth
    return { ...stripInternal(c), width }
  })

  // 把四舍五入误差补到最后一个弹性列，保证表宽和容器严格一致
  if (flexCols.length) {
    const sum = cols.reduce((s, c) => s + Number(c.width || 0), 0)
    const lastKey = flexCols[flexCols.length - 1].key
    const diff = target - sum
    if (diff !== 0) {
      for (let i = cols.length - 1; i >= 0; i--) {
        if (cols[i].key === lastKey) {
          cols[i] = { ...cols[i], width: Math.max(flexCols[flexCols.length - 1]._min, cols[i].width + diff) }
          break
        }
      }
    }
  }

  return { cols, minTotal, target }
}

/**
 * 自适应列宽：
 * - 默认根据容器宽度自动计算弹性列宽度，窗口变化时实时重排；
 * - 用户拖拽后进入自定义模式，持久化整套列宽；
 * - reset() 清除自定义并恢复自动适应。
 */
export function useAdaptiveColumns(storageKey, baseColumns) {
  const initialSaved = readSavedWidths(storageKey)
  const savedWidths = ref(initialSaved)
  const custom = ref(Object.keys(initialSaved).length > 0)
  const containerWidth = ref(0)
  const tableKey = ref(0)
  const containerRef = ref(null)
  let observer = null

  const normalized = baseColumns.map((col) => {
    const { flexWeight, ...rest } = col
    const weight = Number(flexWeight) > 0 ? Number(flexWeight) : 0
    const min = Number(col.minWidth) || 60
    const fixedWidth = Number(col.width ?? min)
    return {
      ...rest,
      _flex: weight > 0,
      _weight: weight,
      _min: min,
      _max: Number(col.maxWidth) > 0 ? Number(col.maxWidth) : Infinity,
      _fixedWidth: fixedWidth
    }
  })

  const minTotal = computed(() => {
    const fixed = normalized.filter((c) => !c._flex).reduce((s, c) => s + c._fixedWidth, 0)
    const flex = normalized.filter((c) => c._flex).reduce((s, c) => s + c._min, 0)
    return fixed + flex
  })

  const autoResult = computed(() => layoutAutoColumns(normalized, containerWidth.value))

  const columns = computed(() => {
    if (!custom.value) return autoResult.value.cols
    const map = savedWidths.value || {}
    return normalized.map((c) => {
      const saved = Number(map[c.key])
      const width = saved > 0 ? Math.max(saved, c._min) : c._fixedWidth
      return { ...stripInternal(c), width }
    })
  })

  const scrollX = computed(() => {
    if (!custom.value) return autoResult.value.target
    const sum = columns.value.reduce((s, c) => s + Number(c.width || 0), 0)
    return Math.max(sum, Math.floor(containerWidth.value || 0))
  })

  function measure() {
    const el = containerRef.value
    if (!el) return
    containerWidth.value = Math.max(0, Math.floor(el.clientWidth))
  }

  function persist(next) {
    try {
      localStorage.setItem(storageKey, JSON.stringify(next))
    } catch (err) {
      /* ignore */
    }
  }

  function onColumnResize(resizedWidth, limitedWidth, column) {
    if (!column || !column.key) return
    const width = Math.round(Number(limitedWidth || resizedWidth))
    if (!width) return
    const next = {}
    for (const c of columns.value) {
      next[c.key] = Math.round(Number(c.width) || Number(c.minWidth) || 60)
    }
    next[column.key] = Math.max(width, Number(column.minWidth) || 0)
    savedWidths.value = next
    custom.value = true
    persist(next)
  }

  function reset() {
    custom.value = false
    savedWidths.value = {}
    try {
      localStorage.removeItem(storageKey)
    } catch (err) {
      /* ignore */
    }
    tableKey.value += 1
  }

  onMounted(() => {
    measure()
    if (typeof ResizeObserver !== 'undefined' && containerRef.value) {
      observer = new ResizeObserver((entries) => {
        const entry = entries[0]
        if (entry) {
          const w = Math.floor(entry.contentRect.width)
          if (w !== containerWidth.value) containerWidth.value = w
        }
      })
      observer.observe(containerRef.value)
    }
    window.addEventListener('resize', measure)
  })

  onBeforeUnmount(() => {
    if (observer) {
      observer.disconnect()
      observer = null
    }
    window.removeEventListener('resize', measure)
  })

  return { containerRef, columns, scrollX, custom, reset, onColumnResize, tableKey }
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
export function ellipsisLinkButton(text, tooltip, onClick, cls = '') {
  const display = text === null || text === undefined || text === '' ? '—' : String(text)
  const full = tooltip === null || tooltip === undefined || tooltip === '' ? display : String(tooltip)
  return h(
    NTooltip,
    { trigger: 'hover', placement: 'top-start', showArrow: false },
    {
      trigger: () =>
        h(
          NButton,
          { text: true, type: 'primary', size: 'small', class: ['cell-link-btn', cls], onClick },
          { default: () => display }
        ),
      default: () => h('div', { class: 'cell-tooltip' }, full)
    }
  )
}
