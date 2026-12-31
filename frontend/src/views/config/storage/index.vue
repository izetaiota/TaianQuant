<template>
  <div class="p-5 space-y-4">

    <!-- 标题栏 -->
    <div class="art-card-sm !px-5 !py-4 flex items-center justify-between">
      <div>
        <h2 class="text-[16px] font-semibold text-g-800">存储配置</h2>
        <p class="text-[12px] text-g-400 mt-0.5">管理文件上传的存储后端，支持本地存储、阿里云 OSS、七牛云</p>
      </div>
      <div class="flex items-center gap-2">
        <ElTag :type="backendTagType" round size="large">
          <ArtSvgIcon :icon="backendIcon" class="mr-1" />
          当前：{{ backendLabel }}
        </ElTag>
        <ElButton type="primary" size="small" :loading="saving" @click="save">
          <ArtSvgIcon icon="ri:save-line" class="mr-1" />保存配置
        </ElButton>
      </div>
    </div>

    <!-- 存储引擎选择 -->
    <div class="art-card-sm !px-5 !py-4">
      <h3 class="text-[14px] font-medium text-g-700 mb-4">存储引擎</h3>
      <div class="grid grid-cols-3 gap-4">
        <div
          v-for="b in backends"
          :key="b.value"
          class="border-2 rounded-xl p-4 cursor-pointer transition-all select-none"
          :class="form.storage_backend === b.value
            ? 'border-primary bg-primary-50'
            : 'border-g-200 hover:border-g-300 bg-white'"
          @click="form.storage_backend = b.value"
        >
          <div class="flex items-center gap-3 mb-2">
            <div
              class="w-9 h-9 rounded-lg flex items-center justify-center text-[18px]"
              :class="form.storage_backend === b.value ? 'bg-primary text-white' : 'bg-g-100 text-g-500'"
            >
              <ArtSvgIcon :icon="b.icon" />
            </div>
            <div>
              <div class="text-[13px] font-semibold text-g-800">{{ b.label }}</div>
              <div class="text-[11px] text-g-400">{{ b.desc }}</div>
            </div>
          </div>
          <div class="flex items-center gap-1 mt-2">
            <div
              class="w-3.5 h-3.5 rounded-full border-2 flex items-center justify-center"
              :class="form.storage_backend === b.value ? 'border-primary' : 'border-g-300'"
            >
              <div v-if="form.storage_backend === b.value" class="w-1.5 h-1.5 rounded-full bg-primary" />
            </div>
            <span class="text-[11px]" :class="form.storage_backend === b.value ? 'text-primary' : 'text-g-400'">
              {{ form.storage_backend === b.value ? '已选择' : '点击选择' }}
            </span>
          </div>
        </div>
      </div>
    </div>

    <!-- 阿里云 OSS 配置 -->
    <Transition name="fade">
      <div v-if="form.storage_backend === 'aliyun_oss'" class="art-card-sm !px-5 !py-4">
        <div class="flex items-center justify-between mb-4">
          <h3 class="text-[14px] font-medium text-g-700">阿里云 OSS 配置</h3>
          <ElButton size="small" :loading="testing === 'aliyun_oss'" @click="testConnection('aliyun_oss')">
            <ArtSvgIcon icon="ri:wifi-line" class="mr-1" />连接测试
          </ElButton>
        </div>
        <ElForm :model="form" label-position="top" class="[&_.el-form-item__label]:text-[12px] [&_.el-form-item__label]:pb-1 [&_.el-form-item]:mb-4">
          <div class="grid grid-cols-2 gap-x-5">
            <ElFormItem label="Access Key ID" required>
              <ElInput v-model="form.aliyun_access_key_id" placeholder="阿里云 AccessKeyId" show-password />
            </ElFormItem>
            <ElFormItem label="Access Key Secret" required>
              <ElInput v-model="form.aliyun_access_key_secret" placeholder="阿里云 AccessKeySecret" show-password />
            </ElFormItem>
            <ElFormItem label="Bucket 名称" required>
              <ElInput v-model="form.aliyun_bucket_name" placeholder="存储桶名称" />
            </ElFormItem>
            <ElFormItem label="Endpoint 地域节点" required>
              <ElSelect v-model="form.aliyun_endpoint" class="w-full">
                <ElOption v-for="ep in ossEndpoints" :key="ep.value" :label="ep.label" :value="ep.value" />
              </ElSelect>
            </ElFormItem>
            <ElFormItem label="CDN 加速域名">
              <ElInput v-model="form.aliyun_cdn_url" placeholder="https://cdn.example.com（可选）">
                <template #prepend>HTTPS</template>
              </ElInput>
            </ElFormItem>
            <ElFormItem label="对象 Key 前缀">
              <ElInput v-model="form.aliyun_prefix" placeholder="uploads">
                <template #prepend>/</template>
              </ElInput>
            </ElFormItem>
          </div>
        </ElForm>
      </div>
    </Transition>

    <!-- 七牛云配置 -->
    <Transition name="fade">
      <div v-if="form.storage_backend === 'qiniu'" class="art-card-sm !px-5 !py-4">
        <div class="flex items-center justify-between mb-4">
          <h3 class="text-[14px] font-medium text-g-700">七牛云配置</h3>
          <ElButton size="small" :loading="testing === 'qiniu'" @click="testConnection('qiniu')">
            <ArtSvgIcon icon="ri:wifi-line" class="mr-1" />连接测试
          </ElButton>
        </div>
        <ElForm :model="form" label-position="top" class="[&_.el-form-item__label]:text-[12px] [&_.el-form-item__label]:pb-1 [&_.el-form-item]:mb-4">
          <div class="grid grid-cols-2 gap-x-5">
            <ElFormItem label="Access Key" required>
              <ElInput v-model="form.qiniu_access_key" placeholder="七牛云 AccessKey" show-password />
            </ElFormItem>
            <ElFormItem label="Secret Key" required>
              <ElInput v-model="form.qiniu_secret_key" placeholder="七牛云 SecretKey" show-password />
            </ElFormItem>
            <ElFormItem label="Bucket 名称" required>
              <ElInput v-model="form.qiniu_bucket_name" placeholder="存储空间名称" />
            </ElFormItem>
            <ElFormItem label="访问域名" required>
              <ElInput v-model="form.qiniu_domain" placeholder="https://cdn.example.com" />
            </ElFormItem>
            <ElFormItem label="对象 Key 前缀">
              <ElInput v-model="form.qiniu_prefix" placeholder="uploads">
                <template #prepend>/</template>
              </ElInput>
            </ElFormItem>
          </div>
        </ElForm>
      </div>
    </Transition>

    <!-- 本地存储说明 -->
    <Transition name="fade">
      <div v-if="form.storage_backend === 'local'" class="art-card-sm !px-5 !py-4">
        <h3 class="text-[14px] font-medium text-g-700 mb-3">本地存储说明</h3>
        <ElAlert type="info" :closable="false" show-icon>
          <template #default>
            文件将存储至服务器本地目录 <code class="bg-g-100 px-1 rounded text-[12px]">app/static/uploads/</code>，
            通过 <code class="bg-g-100 px-1 rounded text-[12px]">/static/uploads/</code> 路径访问。
            适用于开发环境或单机部署场景。
          </template>
        </ElAlert>
      </div>
    </Transition>

    <!-- 底部留白结束（保存已统一置于顶部右上角） -->

  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import request from '@/utils/http'

defineOptions({ name: 'ConfigStorage' })

// ── 后端选项 ────────────────────────────────────────────
const backends = [
  { value: 'local',      label: '本地存储',   desc: '存储至服务器本地磁盘',    icon: 'ri:hard-drive-line' },
  { value: 'aliyun_oss', label: '阿里云 OSS', desc: '阿里云对象存储服务',      icon: 'ri:cloud-line' },
  { value: 'qiniu',      label: '七牛云',     desc: '七牛云对象存储服务',       icon: 'ri:cloud-fill' },
]

const ossEndpoints = [
  { label: '华东 1（杭州）oss-cn-hangzhou',        value: 'oss-cn-hangzhou.aliyuncs.com' },
  { label: '华东 2（上海）oss-cn-shanghai',         value: 'oss-cn-shanghai.aliyuncs.com' },
  { label: '华北 1（青岛）oss-cn-qingdao',          value: 'oss-cn-qingdao.aliyuncs.com' },
  { label: '华北 2（北京）oss-cn-beijing',          value: 'oss-cn-beijing.aliyuncs.com' },
  { label: '华北 3（张家口）oss-cn-zhangjiakou',    value: 'oss-cn-zhangjiakou.aliyuncs.com' },
  { label: '华南 1（深圳）oss-cn-shenzhen',         value: 'oss-cn-shenzhen.aliyuncs.com' },
  { label: '西南 1（成都）oss-cn-chengdu',          value: 'oss-cn-chengdu.aliyuncs.com' },
  { label: '中国香港 oss-cn-hongkong',              value: 'oss-cn-hongkong.aliyuncs.com' },
  { label: '美国西部 oss-us-west-1',                value: 'oss-us-west-1.aliyuncs.com' },
  { label: '新加坡 oss-ap-southeast-1',             value: 'oss-ap-southeast-1.aliyuncs.com' },
]

// ── 表单状态 ────────────────────────────────────────────
const form = reactive({
  storage_backend:          'local',
  aliyun_access_key_id:     '',
  aliyun_access_key_secret: '',
  aliyun_bucket_name:       '',
  aliyun_endpoint:          'oss-cn-hangzhou.aliyuncs.com',
  aliyun_cdn_url:            '',
  aliyun_prefix:             'uploads',
  qiniu_access_key:          '',
  qiniu_secret_key:          '',
  qiniu_bucket_name:         '',
  qiniu_domain:              '',
  qiniu_prefix:              'uploads',
})

const saving  = ref(false)
const testing = ref('')

// ── 顶部标签显示 ────────────────────────────────────────
const backendLabel = computed(() =>
  backends.find(b => b.value === form.storage_backend)?.label ?? '本地存储'
)
const backendIcon = computed(() =>
  backends.find(b => b.value === form.storage_backend)?.icon ?? 'ri:hard-drive-line'
)
const backendTagType = computed((): 'info' | 'success' | 'warning' => {
  const map: Record<string, 'info' | 'success' | 'warning'> = {
    local: 'info', aliyun_oss: 'success', qiniu: 'warning',
  }
  return map[form.storage_backend] ?? 'info'
})

// ── 加载配置 ────────────────────────────────────────────
async function loadConfig() {
  const res = await request.get<any>({ url: '/api/config/storage', showErrorMessage: false })
  if (!res) return
  form.storage_backend          = res.storage_backend ?? 'local'
  form.aliyun_access_key_id     = res.aliyun?.access_key_id ?? ''
  form.aliyun_access_key_secret = res.aliyun?.access_key_secret ?? ''
  form.aliyun_bucket_name       = res.aliyun?.bucket_name ?? ''
  form.aliyun_endpoint          = res.aliyun?.endpoint ?? 'oss-cn-hangzhou.aliyuncs.com'
  form.aliyun_cdn_url           = res.aliyun?.cdn_url ?? ''
  form.aliyun_prefix            = res.aliyun?.prefix ?? 'uploads'
  form.qiniu_access_key         = res.qiniu?.access_key ?? ''
  form.qiniu_secret_key         = res.qiniu?.secret_key ?? ''
  form.qiniu_bucket_name        = res.qiniu?.bucket_name ?? ''
  form.qiniu_domain             = res.qiniu?.domain ?? ''
  form.qiniu_prefix             = res.qiniu?.prefix ?? 'uploads'
}

// ── 保存配置 ────────────────────────────────────────────
async function save() {
  saving.value = true
  try {
    await request.put({ url: '/api/config/storage', data: { ...form } })
    ElMessage.success('配置已保存，存储后端切换立即生效')
  } finally {
    saving.value = false
  }
}

// ── 连接测试 ────────────────────────────────────────────
async function testConnection(backend: string) {
  testing.value = backend
  try {
    const res = await request.post<{ success: boolean; message: string }>({
      url: '/api/config/storage/test',
      data: { backend },
      showErrorMessage: false,
    })
    if (res?.success) {
      ElMessage.success(res.message || '连接成功')
    } else {
      ElMessage.error(res?.message || '连接失败，请检查配置')
    }
  } catch {
    ElMessage.error('连接测试失败，请检查网络和配置')
  } finally {
    testing.value = ''
  }
}

onMounted(loadConfig)
</script>

<style scoped>
.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.2s, transform 0.2s;
}
.fade-enter-from,
.fade-leave-to {
  opacity: 0;
  transform: translateY(-6px);
}
</style>
