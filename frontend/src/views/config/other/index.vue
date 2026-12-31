<template>
  <div class="p-5 space-y-4">
    <!-- 标题栏 -->
    <div class="art-card-sm !px-5 !py-4 flex items-center justify-between">
      <div>
        <h2 class="text-[16px] font-semibold text-g-800">其他配置</h2>
        <p class="text-[12px] text-g-400 mt-0.5">管理第三方数据源等杂项配置，保存后立即生效</p>
      </div>
      <div class="flex items-center gap-2">
        <ElTag :type="x.has_key ? 'success' : 'info'" round size="large">
          <ArtSvgIcon icon="ri:twitter-x-line" class="mr-1" />
          X 数据源：{{ x.has_key ? '已配置' : '未配置' }}
        </ElTag>
        <ElButton type="primary" size="small" :loading="saving" @click="save">
          <ArtSvgIcon icon="ri:save-line" class="mr-1" />保存配置
        </ElButton>
      </div>
    </div>

    <!-- X（推特）数据源 -->
    <div class="art-card-sm !px-5 !py-4">
      <div class="flex items-center justify-between mb-4">
        <div>
          <h3 class="text-[14px] font-medium text-g-700">X（推特）数据源</h3>
          <p class="text-[12px] text-g-400 mt-0.5">
            基于 twitterapi.io，用于「新闻数据 → X 动态」拉取指定博主推文
          </p>
        </div>
        <ElButton size="small" :loading="testing" @click="testConnection">
          <ArtSvgIcon icon="ri:wifi-line" class="mr-1" />连接测试
        </ElButton>
      </div>

      <ElForm
        :model="x"
        label-position="top"
        class="[&_.el-form-item__label]:text-[12px] [&_.el-form-item__label]:pb-1 [&_.el-form-item]:mb-4"
      >
        <div class="grid grid-cols-2 gap-x-5">
          <ElFormItem label="API Key（twitterapi.io）" required>
            <ElInput
              v-model="x.api_key"
              placeholder="填写 twitterapi.io 密钥"
              show-password
              clearable
              @focus="onKeyFocus"
            />
          </ElFormItem>
          <ElFormItem label="API Base URL">
            <ElInput v-model="x.api_base_url" placeholder="https://api.twitterapi.io" />
          </ElFormItem>
          <ElFormItem label="每次拉取条数">
            <ElInputNumber v-model="x.fetch_count" :min="1" :max="100" class="w-full" />
          </ElFormItem>
          <ElFormItem label="自动 AI 分析">
            <div class="flex items-center gap-2 h-8">
              <ElSwitch v-model="x.enable_analysis" />
              <span class="text-[12px] text-g-400">
                拉取后自动做「美股→A股映射」分析
              </span>
            </div>
          </ElFormItem>
        </div>
      </ElForm>

      <ElAlert type="warning" :closable="false" show-icon class="mt-1">
        <template #default>
          提示：<strong>twitterapi.io</strong> 已于 2026-12-19 宣布停止服务；如需继续使用「X 动态」，请将上方
          API Base URL 与密钥切换至兼容替代网关，或关闭自动 AI 分析以免任务持续报错。
        </template>
      </ElAlert>
    </div>

    <!-- 保存已统一置于顶部右上角 -->
  </div>
</template>

<script setup lang="ts">
  import { reactive, ref, onMounted } from 'vue'
  import { ElMessage } from 'element-plus'
  import request from '@/utils/http'

  defineOptions({ name: 'ConfigOther' })

  const MASK = '********'

  const x = reactive({
    api_key: '',
    has_key: false,
    api_base_url: 'https://api.twitterapi.io',
    fetch_count: 20,
    enable_analysis: true
  })

  const saving = ref(false)
  const testing = ref(false)
  const keyDirty = ref(false)

  function onKeyFocus() {
    // 聚焦时清除掩码，方便输入新密钥
    if (x.api_key === MASK) {
      x.api_key = ''
      keyDirty.value = true
    }
  }

  async function loadConfig() {
    const res = await request.get<any>({ url: '/api/config/other', showErrorMessage: false })
    if (!res?.x) return
    x.api_key = res.x.api_key ?? ''
    x.has_key = !!res.x.has_key
    x.api_base_url = res.x.api_base_url ?? 'https://api.twitterapi.io'
    x.fetch_count = res.x.fetch_count ?? 20
    x.enable_analysis = res.x.enable_analysis ?? true
    keyDirty.value = false
  }

  async function save() {
    saving.value = true
    try {
      // api_key 为掩码或未改动则不提交（后端保留原值）
      const apiKey = x.api_key === MASK ? '' : x.api_key
      await request.put({
        url: '/api/config/other',
        data: {
          x: {
            api_key: apiKey,
            api_base_url: x.api_base_url,
            fetch_count: x.fetch_count,
            enable_analysis: x.enable_analysis
          }
        }
      })
      ElMessage.success('配置已保存')
      await loadConfig()
    } finally {
      saving.value = false
    }
  }

  async function testConnection() {
    testing.value = true
    try {
      const res = await request.post<{ success: boolean; message: string }>({
        url: '/api/config/other/x/test',
        data: { screen_name: 'elonmusk' },
        showErrorMessage: false
      })
      if (res?.success) {
        ElMessage.success(res.message || '连接成功')
      } else {
        ElMessage.error(res?.message || '连接失败，请检查配置')
      }
    } catch {
      ElMessage.error('连接测试失败，请检查网络和配置')
    } finally {
      testing.value = false
    }
  }

  onMounted(loadConfig)
</script>
