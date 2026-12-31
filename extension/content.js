/**
 * Content Script — 注入到抖音页面
 * 监听视频切换事件，向 popup 提供当前视频URL
 */

// 监听 URL 变化 (抖音是 SPA，路由变化不会触发 page load)
let lastUrl = location.href

const observer = new MutationObserver(() => {
  if (location.href !== lastUrl) {
    lastUrl = location.href
    // 通知 extension 当前 URL 变化
    chrome.runtime.sendMessage({
      type: 'URL_CHANGED',
      url: location.href,
    }).catch(() => {})
  }
})

observer.observe(document.body, { childList: true, subtree: true })
