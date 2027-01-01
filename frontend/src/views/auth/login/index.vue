<!-- 登录页面 -->
<template>
  <div class="login-page">
    <!-- 左侧蓝色渐变面板 -->
    <div class="left-panel">
      <div class="left-inner">
        <div class="left-brand">
          <img class="brand-logo" :src="logoWhite" alt="logo" />
          <span class="brand-name">泰安量化</span>
        </div>

        <!-- 黄金比例上方间距 -->
        <div class="golden-top"></div>

        <div class="left-hero">
          <h1>智能量化 <span>/</span> 精准交易 <span>/</span> 稳健收益</h1>
          <p>基于 AI 驱动的专业量化投研与交易管理平台，助力您构建高效策略体系</p>
        </div>

        <div class="feature-grid">
          <div class="feature-card" v-for="f in features" :key="f.title">
            <div class="f-icon">{{ f.icon }}</div>
            <div>
              <div class="f-title">{{ f.title }}</div>
              <div class="f-desc">{{ f.desc }}</div>
            </div>
          </div>
        </div>

        <div class="stat-row">
          <div class="stat" v-for="s in stats" :key="s.label">
            <span class="stat-value">{{ s.value }}</span>
            <span class="stat-label">{{ s.label }}</span>
          </div>
        </div>

        <!-- 黄金比下方间距 -->
        <div class="golden-bottom"></div>

        <div class="left-footer">© {{ currentYear }} TaianQuant. All Rights Reserved.</div>
      </div>
    </div>

    <!-- 右侧登录区 -->
    <div class="right-panel">
      <div class="login-box">
        <div class="login-brand">
          <img class="login-logo" :src="logoRed" alt="logo" />
          <span>泰安量化</span>
        </div>

        <div class="login-title">
          <span>账号登录</span>
          <p class="login-subtitle">登录进入本地 A 股量化投研与复盘工作台</p>
          <div class="title-line"></div>
        </div>

        <ElForm
          ref="formRef"
          :model="formData"
          :rules="rules"
          :key="formKey"
          @keyup.enter="handleSubmit"
          class="login-form"
        >
          <ElFormItem prop="username">
            <ElInput
              :prefix-icon="User"
              placeholder="请输入用户名"
              v-model.trim="formData.username"
              class="login-input"
            />
          </ElFormItem>
          <ElFormItem prop="password">
            <ElInput
              :prefix-icon="Lock"
              placeholder="请输入密码"
              v-model.trim="formData.password"
              type="password"
              autocomplete="off"
              show-password
              class="login-input"
            />
          </ElFormItem>

          <!-- 滑块验证 -->
          <div class="slider-wrap" :class="{ error: !isPassing && isClickPass }">
            <ArtDragVerify
              ref="dragVerify"
              v-model:value="isPassing"
              text="拖动滑块完成验证"
              textColor="#64748b"
              successText="验证通过"
              progressBarBg="#4880ff"
              background="#f5f7fa"
              handlerBg="#fff"
              @passCallback="isClickPass = false"
            />
          </div>
          <p v-if="!isPassing && isClickPass" class="slider-err">请先完成滑块验证</p>

          <div class="form-extra">
            <ElCheckbox v-model="formData.rememberPassword">记住密码</ElCheckbox>
          </div>

          <ElButton class="login-btn" @click="handleSubmit" :loading="loading" v-ripple>
            {{ loading ? '' : '登 录' }}
          </ElButton>
        </ElForm>

        <div class="login-footer">TaianQuant · Local-First A-Share Quant Workspace</div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
  import { useUserStore } from '@/store/modules/user'
  import { HttpError } from '@/utils/http/error'
  import { fetchLogin } from '@/api/auth'
  import { resetRouteInitState } from '@/router/guards/beforeEach'
  import { ElMessage, ElNotification, type FormInstance, type FormRules } from 'element-plus'
  import { User, Lock } from '@element-plus/icons-vue'

  defineOptions({ name: 'Login' })

  const currentYear = new Date().getFullYear()

  // public 目录静态资源，运行时按根路径引用（避免 Vite 构建期静态解析报错）
  const logoWhite = '/app-logo-white.png'
  const logoRed = '/app-logo.png'

  const formKey = ref(0)

  const dragVerify = ref()
  const userStore = useUserStore()
  const router = useRouter()
  const route = useRoute()
  const isPassing = ref(false)
  const isClickPass = ref(false)
  const formRef = ref<FormInstance>()

  const formData = reactive({
    username: '',
    password: '',
    rememberPassword: false
  })

  const rules: FormRules = {
    username: [{ required: true, message: '请输入用户名', trigger: 'blur' }],
    password: [{ required: true, message: '请输入密码', trigger: 'blur' }]
  }

  const loading = ref(false)

  const features = [
    { icon: '📈', title: '高性能', desc: '毫秒级订单执行，稳定低延迟交易引擎' },
    { icon: '🔒', title: '安全可靠', desc: '多重风控机制，资产安全有保障' },
    { icon: '🤖', title: '智能策略', desc: 'AI 驱动量化模型，自动化策略回测' },
    { icon: '📊', title: '数据分析', desc: '实时行情监控，多维度绩效分析' }
  ]

  const stats = [
    { value: '50+', label: '策略模板' },
    { value: '99.9%', label: '系统可用率' },
    { value: '24/7', label: '全天候运行' }
  ]

  // 登录
  const handleSubmit = async () => {
    if (!formRef.value) return

    try {
      // 表单验证
      const valid = await formRef.value.validate()
      if (!valid) return

      // 拖拽验证
      if (!isPassing.value) {
        isClickPass.value = true
        ElMessage.warning('请先拖动滑块完成安全验证')
        return
      }
      isClickPass.value = false

      loading.value = true

      // 登录请求
      const { username, password } = formData

      const { token, refreshToken } = await fetchLogin({
        userName: username,
        password
      })

      // 验证token
      if (!token) {
        throw new Error('Login failed - no token received')
      }

      // 存储 token 和登录状态
      userStore.setToken(token, refreshToken)
      userStore.setLoginStatus(true)

      // 登录成功处理
      showLoginSuccessNotice()

      // 获取 redirect 参数，过滤认证页/异常页，避免登录后又跳回登录页
      const rawRedirect = route.query.redirect as string | undefined
      const targetPath =
        rawRedirect &&
        !rawRedirect.startsWith('/auth/') &&
        !['/403', '/404', '/500'].includes(rawRedirect)
          ? rawRedirect
          : '/'
      resetRouteInitState()
      await router.push(targetPath)
    } catch (error) {
      resetDragVerify()
      // 处理 HttpError
      if (error instanceof HttpError) {
        // console.log(error.code)
      } else {
        // 处理非 HttpError
        // ElMessage.error('登录失败，请稍后重试')
        console.error('[Login] Unexpected error:', error)
      }
    } finally {
      loading.value = false
    }
  }

  // 重置拖拽验证
  const resetDragVerify = () => {
    isClickPass.value = false
    dragVerify.value?.reset()
  }

  // 登录成功提示
  const showLoginSuccessNotice = () => {
    setTimeout(() => {
      ElNotification({
        title: '登录成功',
        type: 'success',
        duration: 2500,
        zIndex: 10000,
        message: '欢迎回来，泰安量化系统！'
      })
    }, 1000)
  }
</script>

<style scoped>
  .login-page {
    position: fixed;
    inset: 0;
    display: flex;
    width: 100%;
    height: 100%;
    min-height: 100dvh;
    font-family: 'PingFang SC', 'Microsoft YaHei', system-ui, sans-serif;
    overflow-x: hidden;
    overflow-y: auto;
    background: #f6f8fc;
  }

  /* ===== 左侧蓝色渐变面板 ===== */
  .left-panel {
    width: 46%;
    min-width: 440px;
    max-width: 920px;
    flex-shrink: 0;
    min-height: 100%;
    background: linear-gradient(160deg, #2c4ecf 0%, #1a3aad 42%, #0f2580 100%);
    display: flex;
    flex-direction: column;
    padding: 40px 48px;
    color: #fff;
    position: relative;
    overflow: hidden;
  }
  .left-inner {
    width: 100%;
    max-width: 560px;
    margin: 0 auto;
    flex: 1;
    display: flex;
    flex-direction: column;
    position: relative;
    z-index: 1;
  }
  .left-panel::before {
    content: '';
    position: absolute;
    top: -80px;
    right: -80px;
    width: 300px;
    height: 300px;
    background: rgba(255, 255, 255, 0.06);
    border-radius: 50%;
  }
  .left-panel::after {
    content: '';
    position: absolute;
    bottom: -60px;
    left: -60px;
    width: 240px;
    height: 240px;
    background: rgba(255, 255, 255, 0.04);
    border-radius: 50%;
  }

  .left-brand {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-shrink: 0;
  }

  /* 黄金比例弹性间距: top:bottom = 1:1.618 → 视觉重心在 38.2% 处 */
  .golden-top {
    flex: 1;
  }
  .golden-bottom {
    flex: 1.618;
  }
  .brand-logo {
    width: 36px;
    height: 36px;
    object-fit: contain;
    display: block;
    flex-shrink: 0;
  }
  .brand-name {
    font-size: 18px;
    font-weight: 600;
    color: #fff;
  }

  .left-hero {
    margin-bottom: 32px;
    flex-shrink: 0;
  }
  .left-hero h1 {
    margin: 0 0 12px;
    font-size: 28px;
    font-weight: 700;
    line-height: 1.4;
    color: #fff;
  }
  .left-hero h1 span {
    color: rgba(255, 255, 255, 0.5);
    margin: 0 4px;
  }
  .left-hero p {
    margin: 0;
    font-size: 13px;
    color: rgba(255, 255, 255, 0.65);
    line-height: 1.7;
  }

  .feature-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
    margin-bottom: 24px;
    flex-shrink: 0;
  }
  .feature-card {
    background: rgba(255, 255, 255, 0.1);
    border-radius: 10px;
    padding: 14px;
    display: flex;
    align-items: flex-start;
    gap: 10px;
    backdrop-filter: blur(4px);
  }
  .f-icon {
    font-size: 20px;
    flex-shrink: 0;
  }
  .f-title {
    font-size: 13px;
    font-weight: 600;
    color: #fff;
    margin-bottom: 3px;
  }
  .f-desc {
    font-size: 11px;
    color: rgba(255, 255, 255, 0.55);
    line-height: 1.5;
  }

  .stat-row {
    display: flex;
    gap: 32px;
    flex-shrink: 0;
  }
  .stat {
    display: flex;
    flex-direction: column;
  }
  .stat-value {
    font-size: 22px;
    font-weight: 700;
    color: #fff;
  }
  .stat-label {
    font-size: 11px;
    color: rgba(255, 255, 255, 0.55);
    margin-top: 2px;
  }

  .left-footer {
    font-size: 11px;
    color: rgba(255, 255, 255, 0.35);
    flex-shrink: 0;
  }

  /* ===== 右侧登录区 ===== */
  .right-panel {
    flex: 1;
    min-width: 0;
    min-height: 100%;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 40px;
    background-color: #f4f7fc;
    background-image:
      radial-gradient(circle at 82% 18%, rgba(72, 128, 255, 0.12) 0%, transparent 48%),
      radial-gradient(circle at 18% 85%, rgba(44, 78, 207, 0.08) 0%, transparent 45%),
      radial-gradient(rgba(148, 163, 184, 0.22) 1px, transparent 1px);
    background-size: auto, auto, 24px 24px;
  }

  .login-box {
    width: min(460px, 100%);
    background: #fff;
    border: 1px solid #e4ebf5;
    border-radius: 18px;
    padding: 42px 40px 36px;
    box-shadow: 0 18px 48px rgba(15, 37, 128, 0.08);
  }

  @media (max-width: 960px) {
    .left-panel {
      display: none;
    }
    .right-panel {
      padding: 20px;
    }
    .login-box {
      padding: 32px 24px;
    }
  }

  .login-brand {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: 24px;
  }
  .login-logo {
    width: 32px;
    height: 32px;
    object-fit: contain;
    display: block;
    flex-shrink: 0;
  }
  .login-brand span {
    font-size: 17px;
    font-weight: 600;
    color: #1a1a2e;
  }

  .login-title {
    margin-bottom: 26px;
  }
  .login-title span {
    font-size: 20px;
    font-weight: 600;
    color: #1a1a2e;
  }
  .login-subtitle {
    margin: 6px 0 0;
    font-size: 12px;
    color: #64748b;
  }
  .title-line {
    width: 32px;
    height: 3px;
    background: #4880ff;
    border-radius: 2px;
    margin-top: 8px;
  }

  .login-form :deep(.el-form-item) {
    margin-bottom: 18px;
  }
  .login-form :deep(.el-form-item__error) {
    color: #f56c6c;
  }
  .login-input :deep(.el-input__wrapper) {
    height: 44px;
    border-radius: 8px !important;
    background: #f7f8fc !important;
    box-shadow: none !important;
    border: 1px solid #e4e7ed !important;
    transition: border-color 0.25s;
  }
  .login-input :deep(.el-input__wrapper:hover),
  .login-input :deep(.el-input__wrapper.is-focus) {
    border-color: #4880ff !important;
  }
  .login-input :deep(.el-input__inner) {
    font-size: 14px;
    color: #303133;
  }

  .slider-wrap {
    margin-bottom: 4px;
    border-radius: 8px;
    overflow: hidden;
    border: 1px solid #e4e7ed;
  }
  .slider-wrap.error {
    border-color: #f56c6c;
  }
  .slider-err {
    margin: 4px 0 12px;
    font-size: 12px;
    color: #f56c6c;
  }

  .form-extra {
    margin: 12px 0 20px;
  }

  .login-btn {
    width: 100%;
    height: 44px;
    background: #4880ff !important;
    border: none !important;
    border-radius: 8px !important;
    font-size: 15px;
    font-weight: 500;
    letter-spacing: 4px;
    color: #fff !important;
    transition:
      background 0.25s,
      box-shadow 0.25s;
  }
  .login-btn:hover {
    background: #2c63e8 !important;
    box-shadow: 0 4px 16px rgba(72, 128, 255, 0.4) !important;
  }

  .login-footer {
    margin-top: 24px;
    text-align: center;
    font-size: 12px;
    color: #c0c4cc;
  }
</style>
