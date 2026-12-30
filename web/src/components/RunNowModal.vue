<template>
  <n-modal
    :show="show"
    preset="card"
    style="width: min(580px, calc(100vw - 32px))"
    :title="`立即执行 · ${flow?.name || ''}`"
    :mask-closable="false"
    @update:show="(v) => emit('update:show', v)"
  >
    <ArgsForm v-model="values" :schema="flow?.args_schema || []" />
    <template #footer>
      <div class="modal-footer">
        <n-button @click="emit('update:show', false)">取消</n-button>
        <n-button type="primary" :loading="submitting" @click="submit">开始执行</n-button>
      </div>
    </template>
  </n-modal>
</template>

<script setup>
import { ref, watch } from 'vue'
import { useMessage } from 'naive-ui'
import ArgsForm from './ArgsForm.vue'
import { apiCall } from '../bridge'

const props = defineProps({
  show: { type: Boolean, default: false },
  flow: { type: Object, default: null }
})
const emit = defineEmits(['update:show', 'started'])
const message = useMessage()
const values = ref({})
const submitting = ref(false)

watch(
  () => [props.show, props.flow],
  () => {
    if (props.show && props.flow) initValues(props.flow)
  },
  { immediate: true }
)

function initValues(flow) {
  const out = {}
  for (const item of flow.args_schema || []) {
    if (flow.default_args && item.name in flow.default_args) out[item.name] = flow.default_args[item.name]
    else if (item.default !== undefined) out[item.name] = item.default
    else out[item.name] = item.kind === 'bool' ? false : null
  }
  values.value = out
}

async function submit() {
  if (submitting.value || !props.flow) return
  submitting.value = true
  try {
    const res = await apiCall('run_flow_now', props.flow.id, values.value)
    if (res && res.ok) {
      emit('update:show', false)
      emit('started', { runId: res.run_id, flow: props.flow })
    } else {
      message.error((res && res.message) || '执行失败')
    }
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.modal-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>