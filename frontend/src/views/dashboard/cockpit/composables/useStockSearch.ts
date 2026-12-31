// 股票搜索 composable
// 防抖输入 + 下拉建议 + 键盘导航
import { ref, onBeforeUnmount } from 'vue'
import { api, type StockSearchResult } from '../lib/api'

export function useStockSearch() {
  const input = ref('')
  const suggestions = ref<StockSearchResult[]>([])
  const showSuggest = ref(false)
  const highlightIdx = ref(-1)
  let timer: number | undefined

  onBeforeUnmount(() => window.clearTimeout(timer))

  function triggerSearch(val: string) {
    input.value = val
    window.clearTimeout(timer)
    const t = val.trim()
    // 纯数字/代码格式不搜索
    if (/^\d{3,6}$/.test(t) || /^(sh|sz|bj)\d{6}$/i.test(t) || t.length < 1) {
      suggestions.value = []
      showSuggest.value = false
      return
    }
    timer = window.setTimeout(async () => {
      try {
        const res = await api.stockSearch(t)
        suggestions.value = res.slice(0, 8)
        showSuggest.value = res.length > 0
        highlightIdx.value = -1
      } catch {
        suggestions.value = []
      }
    }, 200)
  }

  function clear() {
    input.value = ''
    suggestions.value = []
    showSuggest.value = false
    highlightIdx.value = -1
  }

  function onKeyDown(e: KeyboardEvent, onPick: (s: StockSearchResult) => void) {
    if (e.isComposing) return
    if (e.key === 'Enter') {
      if (showSuggest.value && highlightIdx.value >= 0 && highlightIdx.value < suggestions.value.length) {
        onPick(suggestions.value[highlightIdx.value])
      } else if (suggestions.value.length > 0) {
        onPick(suggestions.value[0])
      }
    } else if (e.key === 'ArrowDown') {
      e.preventDefault()
      highlightIdx.value = suggestions.value.length > 0 ? (highlightIdx.value + 1) % suggestions.value.length : -1
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      highlightIdx.value =
        suggestions.value.length > 0
          ? highlightIdx.value <= 0
            ? suggestions.value.length - 1
            : highlightIdx.value - 1
          : -1
    } else if (e.key === 'Escape') {
      showSuggest.value = false
    }
  }

  return { input, suggestions, showSuggest, highlightIdx, triggerSearch, clear, onKeyDown }
}
