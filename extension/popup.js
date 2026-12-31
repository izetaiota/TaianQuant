const DEFAULT_API = 'http://localhost:8000'

const $url = document.getElementById('urlInput')
const $btn = document.getElementById('submitBtn')
const $auto = document.getElementById('autoBtn')
const $msg = document.getElementById('msg')
const $api = document.getElementById('apiBase')
const $authToggle = document.getElementById('authToggle')
const $authBox = document.getElementById('authBox')
const $username = document.getElementById('usernameInput')
const $password = document.getElementById('passwordInput')
const $loginBtn = document.getElementById('loginBtn')

let msgTimer = null
let authToken = ''

function isDouyinUrl(raw) {
  try {
    const parsed = new URL(raw)
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return false
    const host = parsed.hostname.toLowerCase()
    return (
      host === 'douyin.com' ||
      host.endsWith('.douyin.com') ||
      host === 'iesdouyin.com' ||
      host.endsWith('.iesdouyin.com')
    )
  } catch {
    return false
  }
}

function normalizeApiBase(raw) {
  const candidate = (raw || DEFAULT_API).trim().replace(/\/$/, '')
  const parsed = new URL(candidate)
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw new Error('接口地址必须以 http:// 或 https:// 开头')
  }
  return candidate
}

function updateAuthUI(username) {
  if (authToken) {
    $authToggle.textContent = username ? `已登录: ${username}` : '已登录'
    $authBox.classList.remove('open')
  } else {
    $authToggle.textContent = '未登录'
    $authBox.classList.add('open')
  }
}

// 加载保存的设置与凭证
chrome.storage.local.get(['apiBase', 'authToken', 'authUser'], (r) => {
  $api.value = r.apiBase || DEFAULT_API
  authToken = r.authToken || ''
  if (r.authUser) $username.value = r.authUser
  updateAuthUI(r.authUser)
})

$authToggle.addEventListener('click', () => {
  $authBox.classList.toggle('open')
})

$api.addEventListener('change', () => {
  try {
    const valid = normalizeApiBase($api.value)
    $api.value = valid
    chrome.storage.local.set({ apiBase: valid })
  } catch (e) {
    showMsg(e.message, 'error')
  }
})

$loginBtn.addEventListener('click', async () => {
  const userName = $username.value.trim()
  const password = $password.value
  if (!userName || !password) {
    return showMsg('请输入用户名和密码', 'error')
  }

  let apiBase
  try {
    apiBase = normalizeApiBase($api.value)
  } catch (e) {
    return showMsg(e.message, 'error')
  }

  $loginBtn.disabled = true
  $loginBtn.textContent = '登录中...'
  try {
    const resp = await fetch(`${apiBase}/api/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ userName, password }),
    })
    const payload = await resp.json().catch(() => ({}))
    const token = payload?.data?.token
    if (!resp.ok || payload.code !== 200 || !token) {
      showMsg(payload?.detail || payload?.msg || `登录失败：HTTP ${resp.status}`, 'error')
      return
    }
    authToken = token
    $password.value = ''
    chrome.storage.local.set({ authToken: token, authUser: userName })
    updateAuthUI(userName)
    showMsg('登录成功，可提交视频分析', 'success')
  } catch (e) {
    showMsg(`登录请求失败: ${e.message}`, 'error')
  } finally {
    $loginBtn.disabled = false
    $loginBtn.textContent = '登录并保存凭证'
  }
})

// 自动检测当前页面
$auto.addEventListener('click', () => {
  chrome.tabs.query({ active: true, currentWindow: true }, ([tab]) => {
    if (tab && tab.url && isDouyinUrl(tab.url)) {
      $url.value = tab.url
      showMsg('已检测到抖音视频链接', 'info')
    } else {
      showMsg('当前页面不是抖音页面', 'error')
    }
  })
})

// 页面加载时自动检测
chrome.tabs.query({ active: true, currentWindow: true }, ([tab]) => {
  if (tab && tab.url && isDouyinUrl(tab.url)) {
    $url.value = tab.url
  }
})

// 提交
$btn.addEventListener('click', async () => {
  const url = $url.value.trim()
  if (!url) return showMsg('请输入视频链接', 'error')
  if (!isDouyinUrl(url)) {
    return showMsg('请输入有效的抖音链接', 'error')
  }
  if (!authToken) {
    $authBox.classList.add('open')
    return showMsg('请先登录 TaianQuant 账号后再提交', 'error')
  }

  let apiBase
  try {
    apiBase = normalizeApiBase($api.value)
  } catch (e) {
    return showMsg(e.message, 'error')
  }

  $btn.disabled = true
  $btn.textContent = '提交中...'

  try {
    const resp = await fetch(`${apiBase}/api/v1/news/submit`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${authToken}`,
      },
      body: JSON.stringify({ url, source: 'extension' }),
    })
    if (resp.status === 401) {
      authToken = ''
      chrome.storage.local.remove(['authToken'])
      updateAuthUI('')
      showMsg('登录已过期，请重新登录', 'error')
      return
    }
    if (!resp.ok) {
      showMsg(`请求失败：HTTP ${resp.status}`, 'error')
      return
    }
    const data = await resp.json()

    if (data.code === 200) {
      if (data.data?.duplicate) {
        showMsg('该视频已存在，无需重复提交', 'info')
      } else {
        showMsg('提交成功！后台正在分析...', 'success')
        $url.value = ''
      }
    } else {
      showMsg(data.msg || '提交失败', 'error')
    }
  } catch (e) {
    showMsg(`网络错误: ${e.message}`, 'error')
  } finally {
    $btn.disabled = false
    $btn.textContent = '提交分析'
  }
})

function showMsg(text, type) {
  if (msgTimer) clearTimeout(msgTimer)
  $msg.textContent = text
  $msg.className = `msg ${type}`
  msgTimer = setTimeout(() => {
    $msg.className = 'msg'
    msgTimer = null
  }, 4000)
}
