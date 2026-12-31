const DEFAULT_API = 'http://localhost:8000'

const $url = document.getElementById('urlInput')
const $btn = document.getElementById('submitBtn')
const $auto = document.getElementById('autoBtn')
const $msg = document.getElementById('msg')
const $api = document.getElementById('apiBase')

let msgTimer = null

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

// 加载保存的设置
chrome.storage.local.get(['apiBase'], (r) => {
  $api.value = r.apiBase || DEFAULT_API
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
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url, source: 'extension' }),
    })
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
