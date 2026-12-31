<!-- 个人中心页面 -->

<template>

  <div class="w-full h-full p-0 bg-transparent border-none shadow-none min-w-[1000px]">

    <div class="relative mt-2 flex gap-4 max-md:block max-md:mt-1">



      <!-- ── 左侧栏 ──────────────────────────────────────────── -->

      <div class="w-[360px] shrink-0 max-md:w-full flex flex-col gap-4">



        <!-- 用户资料卡 -->

        <div class="art-card-sm relative overflow-hidden text-center !p-0 rounded-[8px]">

          <img class="absolute top-0 left-0 w-full h-[220px] object-cover" src="@imgs/user/user-bg.jpg" />

          <div class="relative z-10 px-4 pt-[180px] pb-4">

            <div
              class="relative w-[90px] h-[90px] mx-auto rounded-full cursor-pointer"
              @mouseenter="avatarHovered = true"
              @mouseleave="avatarHovered = false"
              @click="triggerAvatarUpload"
            >
              <img
                class="w-full h-full object-cover border-[3px] border-white rounded-full bg-white"
                :src="displayAvatar"
              />
              <div
                class="absolute inset-0 rounded-full flex flex-col items-center justify-center gap-1 transition-opacity duration-200 bg-black/40"
                :style="{ opacity: avatarHovered || avatarUploading ? 1 : 0, pointerEvents: 'none' }"
              >
                <ArtSvgIcon v-if="!avatarUploading" icon="ri:camera-line" class="text-white text-[22px]" />
                <el-icon v-else class="text-white text-[18px] animate-spin"><Loading /></el-icon>
                <span class="text-white text-[11px] leading-none">{{ avatarUploading ? '上传中...' : '修改头像' }}</span>
              </div>
              <input
                ref="avatarInputRef"
                type="file"
                accept="image/jpeg,image/png,image/webp,image/gif"
                class="hidden"
                @change="handleAvatarFile"
              />
            </div>

            <div class="mt-3 flex items-center justify-center gap-2">

              <h2 class="text-[19px] font-semibold text-[#222] leading-none">{{ userInfo.userName || form.realName || '-' }}</h2>

              <el-tag v-if="roleLabel" size="small" type="primary" round disable-transitions>{{ roleLabel }}</el-tag>

            </div>

            <p class="mt-2 text-[13px] text-[#9aa3b2] leading-none">

              {{ profileSummary }}

            </p>



            <div class="mt-4.5 flex justify-center text-[#606266]">

              <div class="flex flex-col gap-2 items-start">

                <div class="flex items-center gap-1.5">

                  <ArtSvgIcon icon="ri:mail-line" class="text-[#9aa3b2] shrink-0 text-[14px]" />

                  <span class="text-[13px]">{{ form.email || userInfo.email || '暂未设置邮箱' }}</span>

                </div>

                <div class="flex items-center gap-1.5">

                  <ArtSvgIcon icon="ri:map-pin-line" class="text-[#9aa3b2] shrink-0 text-[14px]" />

                  <span class="text-[13px]">{{ form.address || '广东省深圳市南山区' }}</span>

                </div>

              </div>

            </div>



            <div class="mt-5.5 pt-4 border-t border-g-200">

              <p class="text-[14px] font-medium text-g-700 mb-3">标签</p>

              <div class="flex flex-wrap justify-center gap-1.5">

                <el-tag

                  v-for="tag in tagList"

                  :key="tag"

                  round

                  size="small"

                  type="info"

                >{{ tag }}</el-tag>

              </div>

            </div>

          </div>

        </div>



        <!-- 日志信息 -->

        <div class="art-card-sm overflow-hidden !p-0 rounded-[8px] flex-1 flex flex-col min-h-0">

          <div class="flex items-center justify-between px-3 py-2.5 border-b border-g-200 shrink-0">

            <h3 class="text-[16px] font-semibold text-[#303133]">日志信息</h3>

            <div class="flex items-center gap-2">

              <ElRadioGroup v-model="logType">

                <ElRadioButton :value="1" label="登录日志" />

                <ElRadioButton :value="2" label="操作日志" />

              </ElRadioGroup>

            </div>

          </div>

          <div class="flex-1 overflow-auto min-h-0">

          <div v-if="logLoading" class="p-4 text-center text-g-400 text-[14px]">加载中...</div>

          <template v-else>

            <!-- 登录日志 -->

            <template v-if="logType === 1">

              <div v-if="!logs.length" class="p-4 text-center text-g-400 text-[14px]">暂无登录记录，重新登录后生效</div>

              <div v-else>

                <div

                  v-for="(log, idx) in logs"

                  :key="log.id"

                  class="flex items-start gap-2 px-3 py-2.5 border-b border-g-100 last:border-0 text-[14px] hover:bg-g-50"

                >

                  <span class="text-g-400 w-4 shrink-0 text-right">{{ idx + 1 }}</span>

                  <div class="flex-1 min-w-0">

                    <div class="text-g-500 text-[13px] mb-1">{{ log.login_at }}</div>

                    <div class="flex flex-wrap gap-x-2 gap-y-0.5 text-[13px] text-g-600">

                      <span>登录位置：{{ log.location }}</span>

                      <span>IP：{{ log.ip }}</span>

                      <span>操作系统：{{ log.os }}</span>

                      <span class="text-green-500 font-medium">{{ log.status === 'success' ? '成功' : '失败' }}</span>

                    </div>

                  </div>

                </div>

              </div>

            </template>

            <!-- 操作日志 -->

            <template v-if="logType === 2">

              <div v-if="!operLogs.length" class="p-4 text-center text-g-400 text-[14px]">暂无操作记录</div>

              <el-timeline v-else class="px-3 pt-3 pb-1">

                <el-timeline-item

                  v-for="item in operLogs"

                  :key="item.id"

                  :timestamp="`您于 ${item.created_at} 执行了 ${item.service_name}`"

                  placement="top"

                >

                  <div class="text-[13px] text-g-500 pb-1">

                    <span>地理位置：{{ item.location }}</span>

                    <span class="ml-3">路由：{{ item.path }}</span>

                  </div>

                </el-timeline-item>

              </el-timeline>

            </template>

          </template>

          </div>

        </div>

      </div>



      <!-- ── 右侧表单 ─────────────────────────────────────────── -->

      <div class="flex-1 overflow-hidden max-md:w-full max-md:mt-3.5">

        <div class="art-card-sm !p-0 rounded-[8px]">

          <h1 class="px-4 py-3 text-[16px] font-medium text-[#303133] border-b border-g-300">基本设置</h1>

          <ElForm

            :model="form"

            class="box-border p-5 [&_.el-form-item__label]:pb-1.5 [&_.el-form-item__label]:text-[12px] [&_.el-input__wrapper]:min-h-[36px] [&_.el-textarea__inner]:text-[12px] [&_.el-form-item]:mb-5 [&_.el-col_.el-input]:w-full [&_.el-col_.el-select]:w-full"

            ref="ruleFormRef"

            :rules="rules"

            label-position="top"

            label-width="auto"

          >

            <ElRow :gutter="16">

              <ElCol :span="12">

                <ElFormItem label="姓名" prop="realName">

                  <ElInput ref="firstFieldRef" v-model="form.realName" class="w-full" />

                </ElFormItem>

              </ElCol>

              <ElCol :span="12">

                <ElFormItem label="性别" prop="sex">

                  <ElSelect v-model="form.sex" placeholder="请选择" class="w-full">

                    <ElOption label="男" value="1" />

                    <ElOption label="女" value="2" />

                  </ElSelect>

                </ElFormItem>

              </ElCol>

            </ElRow>

            <ElRow :gutter="16">

              <ElCol :span="12">

                <ElFormItem label="邮箱" prop="email">

                  <ElInput v-model="form.email" disabled class="w-full" />

                </ElFormItem>

              </ElCol>

              <ElCol :span="12">

                <ElFormItem label="手机" prop="mobile">

                  <ElInput v-model="form.mobile" class="w-full" />

                </ElFormItem>

              </ElCol>

            </ElRow>

            <ElFormItem label="地址" prop="address">

              <ElInput v-model="form.address" />

            </ElFormItem>

            <ElFormItem label="个人介绍" prop="des">

              <ElInput type="textarea" :rows="3" v-model="form.des" resize="none" />

            </ElFormItem>

            <div class="flex justify-end px-4 pb-4">

              <ElButton type="primary" :loading="saving" @click="saveProfile">保存</ElButton>

            </div>

          </ElForm>

        </div>



        <!-- 更改密码 -->

        <div class="art-card-sm !p-0 rounded-[8px] mt-3">

          <h1 class="px-4 py-3 text-[16px] font-medium text-[#303133] border-b border-g-300">更改密码</h1>

          <ElForm

            :model="pwdForm"

            :rules="pwdRules"

            ref="pwdFormRef"

            class="box-border p-5 [&_.el-form-item__label]:pb-1.5 [&_.el-form-item__label]:text-[12px] [&_.el-input__wrapper]:min-h-[36px] [&_.el-form-item]:mb-5"

            label-position="top"

            label-width="auto"

          >

            <ElFormItem label="当前密码" prop="oldPassword">

              <ElInput v-model="pwdForm.oldPassword" type="password" show-password />

            </ElFormItem>

            <ElFormItem label="新密码" prop="newPassword">

              <ElInput v-model="pwdForm.newPassword" type="password" show-password @input="checkSafe" />

            </ElFormItem>

            <ElFormItem label="密码安全度">

              <ElProgress :percentage="passwordSafePercent" :show-text="false" class="w-full" status="success" :stroke-width="12" />

            </ElFormItem>

            <ElFormItem label="确认新密码" prop="confirmPassword">

              <ElInput v-model="pwdForm.confirmPassword" type="password" show-password />

            </ElFormItem>

            <div class="flex justify-end px-4 pb-4">

              <ElButton type="primary" :loading="savingPwd" @click="savePwd">保存</ElButton>

            </div>

          </ElForm>

        </div>

      </div>

    </div>

  </div>

</template>



<script setup lang="ts">

  import defaultAvatar from '@imgs/user/avatar.webp'

  import { ElMessage, ElProgress, type FormInstance, type FormRules, type InputInstance } from 'element-plus'
  import { Loading } from '@element-plus/icons-vue'

  import { fetchGetUserInfo, fetchGetUserProfile, fetchUpdateUserProfile, fetchGetOperLogs, fetchChangePassword, fetchUploadAvatar, type OperLogItem } from '@/api/auth'

  import { useUserStore } from '@/store/modules/user'

  import request from '@/utils/http'



  defineOptions({ name: 'UserCenter' })

  // ── 头像上传 ──────────────────────────────────────────────
  const avatarInputRef   = ref<HTMLInputElement | null>(null)
  const avatarUploading  = ref(false)
  const avatarHovered    = ref(false)

  function triggerAvatarUpload() {
    if (avatarUploading.value) return
    avatarInputRef.value?.click()
  }

  async function handleAvatarFile(e: Event) {
    const file = (e.target as HTMLInputElement).files?.[0]
    if (!file) return
    // reset so same file can be re-selected
    ;(e.target as HTMLInputElement).value = ''
    avatarUploading.value = true
    try {
      const res = await fetchUploadAvatar(file) as any
      const newUrl: string = res?.avatar ?? ''
      if (newUrl) {
        const info = await fetchGetUserInfo()
        userStore.setUserInfo(info)
        ElMessage.success('头像更新成功')
      }
    } catch {
      ElMessage.error('头像上传失败，请重试')
    } finally {
      avatarUploading.value = false
    }
  }



  const userStore = useUserStore()

  const userInfo = computed(() => userStore.getUserInfo)

  const displayAvatar = computed(() => userInfo.value.avatar || defaultAvatar)

  const profileSummary = computed(() => form.des || greeting.value)

  const roleLabel = computed(() => {

    const codes: string[] = (userInfo.value as any).roles ?? []

    if (codes.includes('R_SUPER')) return '超级管理员'

    if (codes.includes('R_ADMIN')) return '管理员'

    if (codes.length > 0) return '普通用户'

    return ''

  })



  // ── 问候语 ────────────────────────────────────────────────

  const greeting = computed(() => {

    const h = new Date().getHours()

    if (h >= 6 && h < 9)  return '早上好'

    if (h >= 9 && h < 11) return '上午好'

    if (h >= 11 && h < 13) return '中午好'

    if (h >= 13 && h < 18) return '下午好'

    if (h >= 18 && h < 24) return '晚上好'

    return '夜深了，早点休息'

  })



  // ── 标签 ──────────────────────────────────────────────────

  const tagList = ref<string[]>(['耐心', '专注', '执行', '洞察'])



  // ── 编辑状态 ──────────────────────────────────────────────

  const ruleFormRef = ref<FormInstance>()

  const firstFieldRef = ref<InputInstance>()

  const saving = ref(false)



  // ── 表单 ──────────────────────────────────────────────────

  const form = reactive({

    realName: userInfo.value.userName ?? '',

    nikeName: userInfo.value.nickname ?? userInfo.value.userName ?? '',

    email:    userInfo.value.email    ?? '',

    mobile:   '',

    address:  '广东省深圳市南山区深港科技创新合作区',

    sex:      '1',

    des:      '不忘初心',

  })



  watch(

    userInfo,

    (value) => {

      form.realName = value.userName ?? ''

      form.email = value.email ?? ''

      form.nikeName = value.nickname ?? value.userName ?? form.nikeName

    },

    { immediate: true, deep: true }

  )



  const rules = reactive<FormRules>({

    realName: [{ required: true, message: '请输入姓名', trigger: 'blur' }],

    email:    [{ required: true, message: '请输入邮箱', trigger: 'blur' }],

  })



  function focusFirstField() {

    firstFieldRef.value?.focus()

  }



  async function loadProfile() {

    const res = await fetchGetUserProfile()

    form.realName = res?.real_name || userInfo.value.userName || ''

    form.nikeName = userInfo.value.nickname || res?.real_name || userInfo.value.userName || ''

    form.email = userInfo.value.email || ''

    form.mobile = res?.mobile || ''

    form.address = res?.address || '广东省深圳市南山区深港科技创新合作区'

    form.sex = res?.gender || '1'

    form.des = res?.bio || '不忘初心'

    tagList.value = res?.tags?.length ? res.tags : ['耐心', '专注', '执行', '洞察']

  }



  async function saveProfile() {

    const valid = await ruleFormRef.value?.validate().catch(() => false)

    if (!valid) return



    saving.value = true

    try {

      await fetchUpdateUserProfile({

        real_name: form.realName,

        gender: form.sex,

        mobile: form.mobile,

        address: form.address,

        bio: form.des,

        tags: tagList.value,

      })

      const info = await fetchGetUserInfo()

      userStore.setUserInfo(info)

      ElMessage.success('资料保存成功')

    } finally {

      saving.value = false

    }

  }



  // ── 更改密码 ──────────────────────────────────────────────

  const pwdFormRef = ref<FormInstance>()

  const savingPwd = ref(false)

  const passwordSafePercent = ref(0)

  const pwdForm = reactive({ oldPassword: '', newPassword: '', confirmPassword: '' })

  const pwdRules = reactive<FormRules>({

    oldPassword:     [{ required: true, message: '请输入当前密码', trigger: 'blur' }],

    newPassword:     [{ required: true, message: '请输入新密码', trigger: 'blur' }, { min: 6, max: 20, message: '长度 6~20 位', trigger: 'blur' }],

    confirmPassword: [{ required: true, message: '请确认新密码', trigger: 'blur' }],

  })



  const checkSafe = (password: string) => {

    if (password.length < 6) { passwordSafePercent.value = 0; return }

    let score = 10

    if (/\d/.test(password))                              score += 10

    if (/[a-z]/.test(password))                           score += 10

    if (/[A-Z]/.test(password))                           score += 30

    if (/[`~!@#$%^&*()_+<>?:"{},.;'[\]]/.test(password)) score += 40

    passwordSafePercent.value = Math.min(score, 100)

  }



  async function savePwd() {

    const valid = await pwdFormRef.value?.validate().catch(() => false)

    if (!valid) return

    if (pwdForm.newPassword !== pwdForm.confirmPassword) { ElMessage.error('确认密码与新密码不一致'); return }

    savingPwd.value = true

    try {

      await fetchChangePassword({ old_password: pwdForm.oldPassword, new_password: pwdForm.newPassword })

      ElMessage.success('密码修改成功')

      Object.assign(pwdForm, { oldPassword: '', newPassword: '', confirmPassword: '' })

      passwordSafePercent.value = 0

    } finally { savingPwd.value = false }

  }



  // ── 登录日志 ──────────────────────────────────────────────

  interface LoginLogItem {

    id: number

    ip: string

    location: string

    os: string

    browser: string

    status: string

    login_at: string

  }



  const logType    = ref<1 | 2>(1)

  const logs       = ref<LoginLogItem[]>([])

  const operLogs   = ref<OperLogItem[]>([])

  const logLoading = ref(false)



  async function loadLogs() {

    logLoading.value = true

    try {

      const res = await request.get<{ total: number; items: LoginLogItem[] }>({

        url: '/api/user/login-logs',

        params: { page: 1, page_size: 8 },

        showErrorMessage: false,

      })

      logs.value = res?.items ?? []

    } catch { /* ignore */ } finally {

      logLoading.value = false

    }

  }



  async function loadOperLogs() {

    logLoading.value = true

    try {

      const res = await fetchGetOperLogs({ page: 1, page_size: 8 })

      operLogs.value = res?.items ?? []

    } catch { /* ignore */ } finally {

      logLoading.value = false

    }

  }



  watch(logType, (val) => {

    if (val === 1 && !logs.value.length) loadLogs()

    if (val === 2 && !operLogs.value.length) loadOperLogs()

  })



  onMounted(async () => {

    await Promise.all([loadProfile(), loadLogs()])

  })

</script>

