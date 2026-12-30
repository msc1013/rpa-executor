<template>
  <div class="page">
    <div class="page-header">
      <div class="edit-head">
        <n-button quaternary circle size="small" @click="back">
          <template #icon><ArrowLeft :size="18" /></template>
        </n-button>
        <div>
          <h1 class="page-title">{{ isEdit ? '流程配置' : '新增流程' }}</h1>
          <p class="page-desc">填写脚本路径并自动识别参数；只做执行登记，不包含流程设计</p>
        </div>
      </div>
      <div class="page-actions">
        <n-button @click="back">取消</n-button>
        <n-button type="primary" :loading="saving" @click="save">保存</n-button>
      </div>
    </div>

    <n-alert v-if="saveError" type="error" :show-icon="true" closable @close="saveError = ''">
      {{ saveError }}
    </n-alert>

    <n-spin :show="loading">
      <div class="edit-cards">
        <div class="card">
          <h3 class="card-title">基本信息</h3>
          <div class="form-row">
            <label class="form-label required">流程名称</label>
            <n-input v-model:value="form.name" placeholder="如：财务数据汇总" :maxlength="80" show-count />
          </div>
          <div class="form-row">
            <label class="form-label">流程说明</label>
            <n-input
              v-model:value="form.description"
              type="textarea"
              :autosize="{ minRows: 1, maxRows: 3 }"
              placeholder="可选，简要说明这个脚本做什么"
            />
          </div>
        </div>

        <div class="card">
          <h3 class="card-title">运行配置</h3>
          <div class="form-row">
            <label class="form-label required">Python 解释器</label>
            <div class="input-with-btn">
              <n-input v-model:value="form.python_path" placeholder="python.exe 的完整路径" />
              <n-button @click="pickPython">选择</n-button>
            </div>
          </div>
          <div class="form-row">
            <label class="form-label required">启动脚本</label>
            <div class="input-with-btn">
              <n-input v-model:value="form.script_path" placeholder="要执行的 .py 脚本路径" />
              <n-button @click="pickScript">选择</n-button>
            </div>
          </div>
          <div class="form-row">
            <label class="form-label required">执行目录</label>
            <div class="input-with-btn">
              <n-input v-model:value="form.work_dir" placeholder="脚本的工作目录（cwd）" />
              <n-button @click="pickWorkDir">选择</n-button>
            </div>
          </div>
          <div class="form-row two-col">
            <div class="inline-field">
              <label class="form-label">开启录屏</label>
              <n-switch v-model:value="form.record_video" size="small" />
              <span class="field-hint">任务执行时由执行器自动录屏</span>
            </div>
            <div class="inline-field">
              <label class="form-label">超时时间</label>
              <n-input-number v-model:value="form.timeout_sec" :min="0" :max="864000" size="small" style="width: 130px" />
              <span class="field-hint">秒，0 表示不限</span>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-title params-title">
            <span>参数</span>
            <div class="params-actions">
              <n-button size="small" :loading="introspecting" @click="reintrospect">
                <template #icon><RefreshCw :size="14" /></template>
                重新识别参数
              </n-button>
              <n-button size="small" @click="addParam">
                <template #icon><Plus :size="14" /></template>
                添加参数
              </n-button>
            </div>
          </div>
          <div class="params-hint">
            <n-tag size="small" :type="sourceTag.type" :bordered="false" round>{{ sourceTag.label }}</n-tag>
            <span class="hint-text">{{ sourceText }}</span>
          </div>

          <div v-if="!form.args_schema.length" class="params-empty">
            暂无参数。填写脚本路径后点击“重新识别参数”，或手动添加参数。
          </div>
          <div v-else class="args-table-wrap">
            <table class="args-table">
              <thead>
                <tr>
                  <th style="min-width: 110px">参数名</th>
                  <th style="min-width: 110px">命令行</th>
                  <th style="width: 96px">类型</th>
                  <th style="width: 52px" class="center">必填</th>
                  <th style="min-width: 150px">默认值</th>
                  <th style="min-width: 150px">说明</th>
                  <th style="width: 52px" class="center">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(p, idx) in form.args_schema" :key="idx">
                  <td>
                    <n-input v-model:value="p.name" size="small" placeholder="参数名" />
                  </td>
                  <td>
                    <n-input v-model:value="p.flag" size="small" placeholder="--flag" :disabled="!!p.positional" />
                    <div class="pos-check">
                      <n-checkbox v-model:checked="p.positional" size="small">位置参数</n-checkbox>
                    </div>
                  </td>
                  <td>
                    <n-select v-model:value="p.kind" size="small" :options="kindOptions" @update:value="() => onKindChange(p)" />
                  </td>
                  <td class="center">
                    <n-checkbox v-model:checked="p.required" />
                  </td>
                  <td>
                    <template v-if="p.kind === 'bool'">
                      <n-select v-model:value="p.default" size="small" :options="boolOptions" />
                    </template>
                    <template v-else-if="p.kind === 'choice'">
                      <div class="choice-cell">
                        <n-input
                          :value="choicesText(p)"
                          size="small"
                          placeholder="选项，逗号分隔"
                          @update:value="(v) => setChoices(p, v)"
                        />
                        <n-select
                          v-model:value="p.default"
                          size="small"
                          clearable
                          placeholder="默认选项"
                          :options="(p.choices || []).map((c) => ({ label: c, value: c }))"
                        />
                      </div>
                    </template>
                    <template v-else>
                      <n-input v-model:value="p.default" size="small" placeholder="默认值（可空）" />
                    </template>
                  </td>
                  <td>
                    <n-input v-model:value="p.help" size="small" placeholder="说明" />
                  </td>
                  <td class="center">
                    <n-button text type="error" size="small" @click="removeParam(idx)">删除</n-button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </n-spin>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useMessage } from 'naive-ui'
import { ArrowLeft, RefreshCw, Plus } from 'lucide-vue-next'
import { apiCall } from '../bridge'
import { store } from '../store'

const props = defineProps({ flowId: { type: [Number, String], default: null } })
const message = useMessage()

const isEdit = computed(() => !!props.flowId)
const loading = ref(false)
const saving = ref(false)
const introspecting = ref(false)
const saveError = ref('')

const form = reactive({
  id: null,
  name: '',
  description: '',
  python_path: '',
  script_path: '',
  work_dir: '',
  args_schema: [],
  args_source: 'none',
  record_video: false,
  timeout_sec: 0,
  enabled: true
})

const kindOptions = [
  { label: '文本', value: 'str' },
  { label: '整数', value: 'int' },
  { label: '小数', value: 'float' },
  { label: '开关', value: 'bool' },
  { label: '下拉', value: 'choice' }
]
const boolOptions = [
  { label: '关', value: false },
  { label: '开', value: true }
]

const sourceTag = computed(() => {
  switch (form.args_source) {
    case 'ast':
      return { type: 'success', label: 'argparse 自动识别' }
    case 'help':
      return { type: 'info', label: '--help 解析' }
    case 'manual':
      return { type: 'warning', label: '手动维护' }
    default:
      return { type: 'default', label: '未识别' }
  }
})

const sourceText = computed(() => {
  switch (form.args_source) {
    case 'ast':
      return '通过静态解析脚本中的 argparse 定义得到，可直接修改'
    case 'help':
      return '通过运行脚本 --help 的文本解析得到，建议核对类型与默认值'
    case 'manual':
      return '参数为手动维护或修改'
    default:
      return '未识别到参数；可点击“重新识别参数”或手动添加'
  }
})

function normalizeSchema(list) {
  return (list || [])
    .filter((x) => x && typeof x === 'object')
    .map((x, i) => ({
      name: x.name || '',
      label: x.label || x.name || '',
      flag: x.flag || '',
      kind: ['bool', 'int', 'float', 'str', 'choice'].includes(x.kind) ? x.kind : 'str',
      required: !!x.required,
      default: x.default === undefined ? null : x.default,
      choices: Array.isArray(x.choices) ? x.choices.map(String) : null,
      help: x.help || '',
      positional: !!x.positional,
      index: i
    }))
}

function choicesText(p) {
  return (p.choices || []).join(', ')
}

function setChoices(p, text) {
  const arr = String(text || '')
    .split(/[,，]/)
    .map((s) => s.trim())
    .filter(Boolean)
  p.choices = arr.length ? arr : null
}

function onKindChange(p) {
  if (p.kind === 'bool') {
    p.default = !!p.default
  } else if (p.kind === 'choice') {
    if (!Array.isArray(p.choices) || !p.choices.length) p.choices = ['选项1', '选项2']
    if (!p.choices.includes(String(p.default))) p.default = p.choices[0]
  } else if (p.default === true || p.default === false) {
    p.default = null
  }
}

function reindex() {
  form.args_schema.forEach((p, i) => (p.index = i))
}

function addParam() {
  form.args_schema.push({
    name: '',
    label: '',
    flag: '--',
    kind: 'str',
    required: false,
    default: null,
    choices: null,
    help: '',
    positional: false,
    index: form.args_schema.length
  })
  if (form.args_source === 'none' || form.args_source === 'ast' || form.args_source === 'help') {
    form.args_source = 'manual'
  }
}

function removeParam(idx) {
  form.args_schema.splice(idx, 1)
  reindex()
  form.args_source = 'manual'
}

async function pickPython() {
  try {
    const p = await apiCall('pick_file', ['Python 解释器 (*.exe)', '所有文件 (*.*)'])
    if (p) form.python_path = p
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  }
}

async function pickScript() {
  try {
    const p = await apiCall('pick_file', ['Python 脚本 (*.py)', '所有文件 (*.*)'])
    if (p) {
      form.script_path = p
      if (!form.work_dir) {
        const idx = Math.max(p.lastIndexOf('\\'), p.lastIndexOf('/'))
        if (idx > 0) form.work_dir = p.slice(0, idx)
      }
    }
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  }
}

async function pickWorkDir() {
  try {
    const p = await apiCall('pick_folder')
    if (p) form.work_dir = p
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  }
}

async function reintrospect() {
  if (!form.script_path.trim()) {
    message.warning('请先填写启动脚本路径')
    return
  }
  introspecting.value = true
  try {
    const res = await apiCall('introspect_script', form.python_path.trim(), form.script_path.trim(), form.work_dir.trim())
    if (res && res.ok) {
      form.args_schema = normalizeSchema(res.args_schema)
      form.args_source = res.args_source || 'none'
      if (form.args_schema.length) {
        message.success(`已识别 ${form.args_schema.length} 个参数（${res.args_source === 'ast' ? 'argparse' : '--help'}）`)
      } else {
        message.info(res.message || '未识别到参数，可手动添加')
      }
    } else {
      message.error((res && res.message) || '识别失败')
    }
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  } finally {
    introspecting.value = false
  }
}

function buildDefaultArgs() {
  const out = {}
  for (const p of form.args_schema) {
    const name = (p.name || '').trim()
    if (!name) continue
    if (p.kind === 'bool') {
      if (p.default === true) out[name] = true
    } else if (p.default !== null && p.default !== undefined && String(p.default).trim() !== '') {
      out[name] = p.default
    }
  }
  return out
}

async function save() {
  if (saving.value) return
  saving.value = true
  saveError.value = ''
  try {
    const payload = {
      id: form.id || undefined,
      name: (form.name || '').trim(),
      description: form.description || '',
      python_path: (form.python_path || '').trim(),
      script_path: (form.script_path || '').trim(),
      work_dir: (form.work_dir || '').trim(),
      args_schema: form.args_schema.map((p, i) => ({
        name: (p.name || '').trim(),
        label: p.label || p.name || '',
        flag: (p.flag || '').trim(),
        kind: p.kind,
        required: !!p.required,
        default: p.default === undefined ? null : p.default,
        choices: p.choices,
        help: p.help || '',
        positional: !!p.positional,
        index: i
      })),
      args_source: form.args_schema.length ? form.args_source || 'manual' : form.args_source || 'none',
      default_args: buildDefaultArgs(),
      record_video: !!form.record_video,
      timeout_sec: Number(form.timeout_sec || 0),
      enabled: form.enabled !== false
    }
    const res = await apiCall('save_flow', payload)
    if (res && res.ok) {
      message.success('已保存')
      store.navigate('flows')
    } else {
      saveError.value = (res && res.message) || '保存失败'
      message.error(saveError.value)
    }
  } catch (err) {
    saveError.value = String(err && err.message ? err.message : err)
    message.error(saveError.value)
  } finally {
    saving.value = false
  }
}

function back() {
  store.navigate('flows')
}

onMounted(async () => {
  if (!props.flowId) return
  loading.value = true
  try {
    const res = await apiCall('get_flow', props.flowId)
    if (!res || !res.ok) {
      message.error((res && res.message) || '流程不存在')
      store.navigate('flows')
      return
    }
    const f = res.flow
    form.id = f.id
    form.name = f.name || ''
    form.description = f.description || ''
    form.python_path = f.python_path || ''
    form.script_path = f.script_path || ''
    form.work_dir = f.work_dir || ''
    form.record_video = !!f.record_video
    form.timeout_sec = Number(f.timeout_sec || 0)
    form.enabled = f.enabled !== false
    form.args_source = f.args_source || 'none'
    const defaults = f.default_args || {}
    const schema = normalizeSchema(f.args_schema)
    // 流程级默认值回填到 schema 默认值（当 schema 默认值为空时）
    for (const p of schema) {
      if (p.default === null || p.default === '') {
        if (p.name in defaults && defaults[p.name] !== null && defaults[p.name] !== '') p.default = defaults[p.name]
      }
    }
    form.args_schema = schema
  } catch (err) {
    message.error(String(err && err.message ? err.message : err))
  } finally {
    loading.value = false
  }
})
</script>

<style scoped>
.edit-head {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}
.edit-cards {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.form-row {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 14px;
}
.form-row:last-child {
  margin-bottom: 0;
}
.form-row.two-col {
  align-items: center;
  flex-wrap: wrap;
  gap: 28px;
}
.form-label {
  flex: 0 0 112px;
  line-height: 34px;
  font-size: 13px;
  color: var(--text-2);
  text-align: right;
  white-space: nowrap;
}
.form-label.required::before {
  content: '* ';
  color: var(--error);
}
.form-row > .n-input,
.form-row > .n-input-number {
  flex: 1;
}
.input-with-btn {
  flex: 1;
  display: flex;
  gap: 8px;
  min-width: 0;
}
.input-with-btn .n-input {
  flex: 1;
}
.inline-field {
  display: flex;
  align-items: center;
  gap: 10px;
}
.inline-field .form-label {
  flex: none;
}
.field-hint {
  font-size: 12px;
  color: var(--text-3);
}
.params-title {
  margin-bottom: 10px;
}
.params-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.params-hint {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}
.hint-text {
  font-size: 12px;
  color: var(--text-3);
}
.params-empty {
  padding: 26px 0;
  text-align: center;
  color: var(--text-3);
  font-size: 13px;
  background: #fafbfc;
  border: 1px dashed var(--border);
  border-radius: 8px;
}
.args-table-wrap {
  overflow-x: auto;
}
.args-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: auto;
}
.args-table th {
  text-align: left;
  font-weight: 600;
  font-size: 12px;
  color: var(--text-2);
  background: #fafbfc;
  border-bottom: 1px solid var(--border);
  padding: 8px 6px;
  white-space: nowrap;
}
.args-table td {
  padding: 8px 6px;
  border-bottom: 1px solid var(--divider);
  vertical-align: top;
}
.args-table tr:last-child td {
  border-bottom: none;
}
.args-table .center {
  text-align: center;
}
.pos-check {
  margin-top: 4px;
  font-size: 12px;
  color: var(--text-3);
}
.choice-cell {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
@media (max-width: 1000px) {
  .form-row {
    flex-wrap: wrap;
    gap: 8px 12px;
  }
  .form-label {
    flex: 0 0 96px;
  }
  .form-row > .n-input,
  .form-row > .n-input-number,
  .form-row > .input-with-btn {
    flex: 1 1 260px;
    min-width: 0;
  }
  .form-row.two-col {
    gap: 12px 20px;
  }
  .input-with-btn {
    flex-wrap: wrap;
  }
}
</style>