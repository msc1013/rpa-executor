<template>
  <n-tag :type="meta.type" size="small" :bordered="false" round class="status-tag">
    <span class="status-dot-inline" :class="status"></span>
    {{ meta.label }}
  </n-tag>
</template>

<script setup>
import { computed } from 'vue'
import { statusMeta } from '../labels'

const props = defineProps({ status: { type: String, default: '' } })
const meta = computed(() => statusMeta(props.status))
</script>

<style scoped>
.status-tag {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.status-dot-inline {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
  display: inline-block;
  opacity: 0.85;
}
</style>