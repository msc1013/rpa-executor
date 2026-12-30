<template>
  <div class="args-form">
    <div v-if="!schema || !schema.length" class="args-empty">该流程没有可配置参数，将直接执行脚本</div>
    <div v-for="item in schema || []" :key="item.name" class="arg-row">
      <div class="arg-label">
        <div class="arg-name">
          <span class="arg-title">{{ item.name }}</span>
          <span v-if="item.flag && !item.positional" class="arg-flag mono">{{ item.flag }}</span>
          <span v-if="item.required" class="arg-required">*</span>
          <span v-if="item.positional" class="arg-badge">位置参数</span>
        </div>
        <div v-if="item.help" class="arg-help">{{ item.help }}</div>
      </div>
      <div class="arg-control">
        <n-switch
          v-if="item.kind === 'bool'"
          :value="!!valueOf(item)"
          size="small"
          @update:value="(v) => set(item.name, v)"
        />
        <n-select
          v-else-if="item.kind === 'choice'"
          :value="valueOf(item)"
          :options="(item.choices || []).map((c) => ({ label: c, value: c }))"
          size="small"
          clearable
          placeholder="请选择"
          @update:value="(v) => set(item.name, v)"
        />
        <n-input-number
          v-else-if="item.kind === 'int'"
          :value="numValue(item)"
          :precision="0"
          size="small"
          :placeholder="placeholder(item)"
          style="width: 100%"
          @update:value="(v) => set(item.name, v)"
        />
        <n-input-number
          v-else-if="item.kind === 'float'"
          :value="numValue(item)"
          size="small"
          :placeholder="placeholder(item)"
          style="width: 100%"
          @update:value="(v) => set(item.name, v)"
        />
        <n-input
          v-else
          :value="strValue(item)"
          size="small"
          :placeholder="placeholder(item)"
          @update:value="(v) => set(item.name, v)"
        />
      </div>
    </div>
  </div>
</template>

<script setup>
const props = defineProps({
  schema: { type: Array, default: () => [] },
  modelValue: { type: Object, default: () => ({}) }
})
const emit = defineEmits(['update:modelValue'])

function valueOf(item) {
  const m = props.modelValue || {}
  if (item.name in m) return m[item.name]
  if (item.default !== undefined) return item.default
  return item.kind === 'bool' ? false : null
}

function numValue(item) {
  const v = valueOf(item)
  if (v === null || v === undefined || v === '') return null
  const n = Number(v)
  return Number.isNaN(n) ? null : n
}

function strValue(item) {
  const v = valueOf(item)
  return v === null || v === undefined ? '' : String(v)
}

function placeholder(item) {
  if (item.required) return '必填'
  if (item.default !== null && item.default !== undefined && item.default !== '') return `默认：${item.default}`
  return '可选，留空使用脚本默认'
}

function set(name, value) {
  emit('update:modelValue', { ...(props.modelValue || {}), [name]: value })
}
</script>

<style scoped>
.args-form {
  display: flex;
  flex-direction: column;
  max-height: 52vh;
  overflow-y: auto;
  margin: -4px -4px 0;
  padding: 4px;
}
.args-empty {
  padding: 14px 4px;
  color: var(--text-3);
  font-size: 13px;
}
.arg-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding: 10px 2px;
  border-bottom: 1px solid var(--divider);
}
.arg-row:last-child {
  border-bottom: none;
}
.arg-label {
  min-width: 0;
  flex: 1;
}
.arg-name {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.arg-title {
  font-size: 13px;
  color: var(--text);
  font-weight: 500;
}
.arg-flag {
  font-size: 12px;
  color: var(--primary);
  background: var(--primary-soft);
  border-radius: 4px;
  padding: 1px 6px;
}
.arg-required {
  color: var(--error);
  font-weight: 700;
}
.arg-badge {
  font-size: 11px;
  color: var(--text-3);
  border: 1px solid var(--border);
  border-radius: 4px;
  padding: 0 5px;
}
.arg-help {
  margin-top: 3px;
  font-size: 12px;
  color: var(--text-3);
  line-height: 18px;
  word-break: break-all;
}
.arg-control {
  flex: 0 0 200px;
  display: flex;
  justify-content: flex-end;
}
</style>