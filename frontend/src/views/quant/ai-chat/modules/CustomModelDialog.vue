<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { Icon } from '@iconify/vue'
import { ElMessage } from 'element-plus'
import {
  deleteCustomModel,
  testLlmConfig,
  upsertCustomModel,
  type ConfiguredLlmProvider,
} from '@/api/llm'

const props = defineProps<{
  visible: boolean
  customModels: ConfiguredLlmProvider[]
}>()

const emit = defineEmits<{
  (e: 'update:visible', v: boolean): void
  (e: 'saved', activeId: string): void
  (e: 'deleted', deletedId: string): void
}>()

const VENDOR_PRESETS: Record<string, { label: string; baseUrl: string; model: string }> = {
  custom: { label: '自定义', baseUrl: '', model: '' },
  deepseek: { label: 'DeepSeek', baseUrl: 'https://api.deepseek.com/v1', model: 'deepseek-flash' },
  openrouter: { label: 'OpenRouter', baseUrl: 'https://openrouter.ai/api/v1', model: 'anthropic/claude-sonnet-5.6' },
  siliconflow: { label: '硅基流动 SiliconFlow', baseUrl: 'https://api.siliconflow.cn/v1', model: 'deepseek-ai/DeepSeek-V4-Pro' },
  qwen: { label: '阿里云百炼 / 通义千问', baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1', model: 'qwen4-max' },
  moonshot: { label: 'Moonshot / Kimi', baseUrl: 'https://api.moonshot.cn/v1', model: 'kimi-k3.1-pro' },
  zhipu: { label: '智谱 GLM', baseUrl: 'https://open.bigmodel.cn/api/paas/v4', model: 'glm-5.4' },
  openai: { label: 'OpenAI / 兼容网关', baseUrl: 'https://api.openai.com/v1', model: 'gpt-6.2-sol' },
}

const editingId = ref<string | null>(null)
const saving = ref(false)
const testing = ref(false)
const testResult = ref<{ ok: boolean; msg: string } | null>(null)

const form = reactive({
  vendor: 'custom',
  name: '',
  baseUrl: '',
  apiKey: '',
  model: '',
  supportsTools: true,
  supportsVision: false,
  thinkingMode: false,
  customProtocol: false,
  maxInputTokens: null as number | null,
  maxTokens: null as number | null,
  setActive: true,
})

const dialogVisible = computed({
  get: () => props.visible,
  set: (v: boolean) => emit('update:visible', v),
})

function resetToCreate() {
  editingId.value = null
  testResult.value = null
  form.vendor = 'custom'
  form.name = ''
  form.baseUrl = ''
  form.apiKey = ''
  form.model = ''
  form.supportsTools = true
  form.supportsVision = false
  form.thinkingMode = false
  form.customProtocol = false
  form.maxInputTokens = null
  form.maxTokens = null
  form.setActive = true
}

function loadForEdit(item: ConfiguredLlmProvider) {
  editingId.value = item.id
  testResult.value = null
  form.vendor = item.vendor || 'custom'
  form.name = item.name || item.model
  form.baseUrl = item.baseUrl || ''
  form.apiKey = '********'
  form.model = item.model || ''
  form.supportsTools = Boolean(item.supportsTools)
  form.supportsVision = Boolean(item.supportsVision)
  form.thinkingMode = Boolean(item.thinkingMode)
  form.customProtocol = Boolean(item.customProtocol)
  form.maxInputTokens = item.maxInputTokens ?? null
  form.maxTokens = item.maxTokens ?? null
  form.setActive = true
}

function onVendorChange(v: string) {
  if (editingId.value) return
  const preset = VENDOR_PRESETS[v]
  if (preset && preset.baseUrl) {
    form.baseUrl = preset.baseUrl
    if (!form.model) form.model = preset.model
    if (!form.name) form.name = preset.label
  }
}

watch(
  () => props.visible,
  (open) => {
    if (open) {
      resetToCreate()
    }
  }
)

async function handleTest() {
  if (!form.baseUrl.trim() || !form.apiKey.trim()) {
    ElMessage.warning('请先填写接口地址和 API Key')
    return
  }
  testing.value = true
  testResult.value = null
  try {
    const res = await testLlmConfig({
      provider: editingId.value || 'custom',
      apiKey: form.apiKey.trim(),
      baseUrl: form.baseUrl.trim(),
      model: form.model.trim(),
    })
    testResult.value = { ok: Boolean(res?.success), msg: res?.message || '测试完成' }
  } catch (err: any) {
    testResult.value = { ok: false, msg: err?.message || '连接测试失败' }
  } finally {
    testing.value = false
  }
}

async function handleSave() {
  if (!form.baseUrl.trim() || !form.model.trim() || !form.apiKey.trim()) {
    ElMessage.warning('请填写接口地址、API Key 和模型名称')
    return
  }
  saving.value = true
  try {
    const saved = await upsertCustomModel({
      id: editingId.value || undefined,
      vendor: form.vendor,
      name: form.name.trim() || form.model.trim(),
      baseUrl: form.baseUrl.trim(),
      apiKey: form.apiKey.trim(),
      model: form.model.trim(),
      supportsTools: form.supportsTools,
      supportsVision: form.supportsVision,
      thinkingMode: form.thinkingMode,
      customProtocol: form.customProtocol,
      maxInputTokens: form.maxInputTokens || null,
      maxTokens: form.maxTokens || null,
      setActive: form.setActive,
    })
    ElMessage.success('自定义模型已保存并切换使用')
    emit('saved', saved.id)
    dialogVisible.value = false
  } catch (err: any) {
    ElMessage.error(err?.message || '保存失败（仅管理员可修改全局模型配置）')
  } finally {
    saving.value = false
  }
}

async function handleDelete(item: ConfiguredLlmProvider) {
  try {
    await deleteCustomModel(item.id)
    ElMessage.success(`已删除自定义模型 ${item.name || item.model}`)
    if (editingId.value === item.id) resetToCreate()
    emit('deleted', item.id)
  } catch (err: any) {
    ElMessage.error(err?.message || '删除失败')
  }
}
</script>

<template>
  <el-dialog
    v-model="dialogVisible"
    :title="editingId ? '编辑自定义模型' : '添加模型'"
    width="540px"
    align-center
    destroy-on-close
    class="wb-model-dialog"
  >
    <!-- 已添加的自定义模型快捷切换条 -->
    <div v-if="customModels.length" class="saved-strip">
      <div class="saved-strip-head">
        <span>已添加的自定义模型</span>
        <el-button link type="primary" size="small" @click="resetToCreate">+ 新增模型</el-button>
      </div>
      <div class="saved-chips">
        <div
          v-for="m in customModels"
          :key="m.id"
          class="saved-chip"
          :class="{ active: editingId === m.id }"
          @click="loadForEdit(m)"
        >
          <span class="chip-name">{{ m.name || m.model }}</span>
          <span v-if="m.thinkingMode" class="chip-tag">思考</span>
          <button
            class="chip-del"
            title="删除"
            @click.stop="handleDelete(m)"
          >
            <Icon icon="ri:close-line" />
          </button>
        </div>
      </div>
    </div>

    <el-form label-position="top" class="wb-form" @submit.prevent>
      <el-form-item label="供应商（仅支持 OpenAI 兼容协议 API）">
        <el-select v-model="form.vendor" style="width: 100%" @change="onVendorChange">
          <el-option v-for="(meta, k) in VENDOR_PRESETS" :key="k" :label="meta.label" :value="k">
            <div class="flex items-center gap-2">
              <Icon icon="ri:sparkling-2-line" class="text-g-500" />
              <span>{{ meta.label }}</span>
            </div>
          </el-option>
        </el-select>
      </el-form-item>

      <div class="two-col">
        <el-form-item label="模型名称（参数值）" required>
          <el-input
            v-model="form.model"
            autocomplete="off"
            placeholder="例如 gpt-6.2-sol 或 deepseek-v4-pro"
            clearable
          />
        </el-form-item>
        <el-form-item label="显示别名（可选）">
          <el-input
            v-model="form.name"
            autocomplete="off"
            placeholder="例如 我的 DeepSeek-V4"
            clearable
          />
        </el-form-item>
      </div>

      <el-form-item label="接口地址" required>
        <el-input
          v-model="form.baseUrl"
          autocomplete="off"
          name="llm_base_url"
          placeholder="https://api.example.com/v1/chat/completions"
          clearable
        />
      </el-form-item>

      <el-form-item label="API Key" required>
        <div class="key-row">
          <el-input
            v-model="form.apiKey"
            type="password"
            show-password
            autocomplete="new-password"
            name="llm_api_key"
            placeholder="输入你的 API Key"
            class="flex-1"
          />
          <el-button class="test-btn" :loading="testing" @click="handleTest">
            测试连接
          </el-button>
        </div>
        <div
          v-if="testResult"
          class="test-hint"
          :class="testResult.ok ? 'is-ok' : 'is-err'"
        >
          <Icon :icon="testResult.ok ? 'ri:checkbox-circle-fill' : 'ri:error-warning-fill'" />
          <span>{{ testResult.msg }}</span>
        </div>
      </el-form-item>

      <el-form-item label="高级配置">
        <div class="adv-checks">
          <el-checkbox v-model="form.supportsTools">工具调用</el-checkbox>
          <el-checkbox v-model="form.supportsVision">图片输入</el-checkbox>
          <el-tooltip
            content="将该模型标记为思考模型，客户端会据此开启相关能力和交互。"
            placement="top"
          >
            <el-checkbox v-model="form.thinkingMode">思考模式</el-checkbox>
          </el-tooltip>
          <el-checkbox v-model="form.customProtocol">自定义协议</el-checkbox>
        </div>
      </el-form-item>

      <div class="two-col">
        <el-form-item label="输入（上下文上限）">
          <el-input-number
            v-model="form.maxInputTokens"
            :min="1024"
            :max="2000000"
            :step="4096"
            :controls="false"
            placeholder="使用提供商默认值"
            style="width: 100%"
          />
        </el-form-item>
        <el-form-item label="输出（最大回复 Token）">
          <el-input-number
            v-model="form.maxTokens"
            :min="256"
            :max="128000"
            :step="512"
            :controls="false"
            placeholder="使用提供商默认值"
            style="width: 100%"
          />
        </el-form-item>
      </div>
    </el-form>

    <template #footer>
      <div class="wb-footer">
        <el-checkbox v-model="form.setActive">保存后设为当前默认模型</el-checkbox>
        <div class="wb-footer-btns">
          <el-button class="btn-cancel" @click="dialogVisible = false">取消</el-button>
          <el-button class="btn-save" :loading="saving" @click="handleSave">保存</el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<style lang="scss" scoped>
.saved-strip {
  margin-bottom: 14px;
  padding: 10px 12px;
  background: #f8fafc;
  border: 1px solid #eef1f5;
  border-radius: 10px;
}

.saved-strip-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: #64748b;
  margin-bottom: 8px;
}

.saved-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.saved-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 8px 4px 10px;
  border-radius: 999px;
  background: #fff;
  border: 1px solid #e2e8f0;
  font-size: 12px;
  color: #334155;
  cursor: pointer;
  transition: all 0.15s;

  &:hover { border-color: #94a3b8; }
  &.active {
    border-color: #18181b;
    background: #f1f5f9;
    font-weight: 500;
  }
}

.chip-tag {
  font-size: 10px;
  padding: 1px 5px;
  border-radius: 4px;
  background: #eef2ff;
  color: #4f46e5;
}

.chip-del {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: none;
  background: transparent;
  color: #94a3b8;
  cursor: pointer;
  padding: 0;
  font-size: 13px;

  &:hover { color: #ef4444; }
}

.wb-form {
  :deep(.el-form-item) { margin-bottom: 14px; }
  :deep(.el-form-item__label) {
    font-size: 12.5px;
    font-weight: 500;
    color: #374151;
    padding-bottom: 5px;
    line-height: 1.3;
  }
}

.two-col {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.key-row {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
}

.test-btn {
  border-radius: 8px;
  color: #1f2937;
  border-color: #d1d5db;
  background: #fff;
  font-weight: 500;

  &:hover {
    border-color: #9ca3af;
    background: #f9fafb;
  }
}

.test-hint {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: 6px;
  font-size: 12px;

  &.is-ok { color: #16a34a; }
  &.is-err { color: #dc2626; }
}

.adv-checks {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
}

.wb-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}

.wb-footer-btns {
  display: flex;
  align-items: center;
  gap: 8px;
}

.btn-cancel {
  border-radius: 10px;
}

.btn-save {
  border-radius: 10px;
  background: #18181b;
  border-color: #18181b;
  color: #fff;
  padding: 0 18px;

  &:hover, &:focus {
    background: #27272a;
    border-color: #27272a;
    color: #fff;
  }
}
</style>
