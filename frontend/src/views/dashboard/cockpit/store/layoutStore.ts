import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import {
  fetchGetCockpitLayout,
  fetchSaveCockpitLayout,
  type CockpitLayoutDTO,
  type CockpitWatchlistItem,
  type CockpitWidgetPlacement,
} from '@/api/auth'
import { loadJson, saveJson } from '../lib/storage'
import { getPresetMap, TAB_PRESETS, WIDGET_MAP, type WidgetSpan } from '../config/widgets'

const LS_LAYOUT_KEY = 'cockpit:layout:v1'
const LS_WATCHLIST_KEY = 'cockpit:watchlist'

export const DEFAULT_WATCHLIST: CockpitWatchlistItem[] = [
  { code: 'sh688126', name: '沪硅产业' },
  { code: 'sz002463', name: '沪电股份' },
  { code: 'sh600096', name: '云天化' },
  { code: 'sz002475', name: '立讯精密' },
]

const VALID_SPANS = new Set<number>([4, 6, 8, 12])

function sanitizePlacements(items: unknown, fallback: CockpitWidgetPlacement[]): CockpitWidgetPlacement[] {
  if (!Array.isArray(items)) return fallback.map((w) => ({ ...w }))
  const seen = new Set<string>()
  const out: CockpitWidgetPlacement[] = []
  for (const raw of items) {
    if (!raw || typeof raw !== 'object') continue
    const id = String((raw as any).id || '')
    const meta = WIDGET_MAP[id]
    if (!meta || seen.has(id)) continue
    const rawSpan = Number((raw as any).span)
    const span = (VALID_SPANS.has(rawSpan) ? rawSpan : meta.defaultSpan) as WidgetSpan
    seen.add(id)
    out.push({ id, span })
  }
  return out
}

export const useCockpitLayoutStore = defineStore('cockpitLayoutStore', () => {
  const activeTab = ref<string>('core')
  const tabLayouts = ref<Record<string, CockpitWidgetPlacement[]>>(getPresetMap())
  const favoriteBoards = ref<string[]>([])
  const watchlist = ref<CockpitWatchlistItem[]>(
    loadJson<CockpitWatchlistItem[]>(LS_WATCHLIST_KEY, DEFAULT_WATCHLIST)
  )

  const editing = ref(false)
  const drawerOpen = ref(false)
  const loaded = ref(false)
  const saving = ref(false)

  let saveTimer: number | undefined

  const currentTabPreset = computed(
    () => TAB_PRESETS.find((t) => t.id === activeTab.value) || TAB_PRESETS[0]
  )

  const activeWidgets = computed<CockpitWidgetPlacement[]>(() => {
    return tabLayouts.value[activeTab.value] || currentTabPreset.value.widgets
  })

  const activeWidgetIds = computed(() => new Set(activeWidgets.value.map((w) => w.id)))

  function applyDto(dto: Partial<CockpitLayoutDTO> | null | undefined) {
    if (!dto) return
    const presets = getPresetMap()
    if (dto.activeTab && presets[dto.activeTab]) {
      activeTab.value = dto.activeTab
    } else {
      activeTab.value = 'core'
    }
    const nextLayouts: Record<string, CockpitWidgetPlacement[]> = {}
    for (const preset of TAB_PRESETS) {
      nextLayouts[preset.id] = sanitizePlacements(dto.tabLayouts?.[preset.id], preset.widgets)
    }
    tabLayouts.value = nextLayouts

    if (Array.isArray(dto.favoriteBoards)) {
      favoriteBoards.value = dto.favoriteBoards.filter((c) => typeof c === 'string' && c.length > 0)
    }
    if (Array.isArray(dto.watchlist)) {
      watchlist.value = dto.watchlist
        .filter((w) => w && typeof w.code === 'string' && typeof w.name === 'string')
        .map((w) => ({ code: w.code, name: w.name }))
      saveJson(LS_WATCHLIST_KEY, watchlist.value)
    }
  }

  function buildPayload(): CockpitLayoutDTO {
    return {
      version: 1,
      activeTab: activeTab.value,
      tabLayouts: tabLayouts.value,
      favoriteBoards: favoriteBoards.value,
      watchlist: watchlist.value,
    }
  }

  function scheduleSave() {
    const payload = buildPayload()
    saveJson(LS_LAYOUT_KEY, payload)
    saveJson(LS_WATCHLIST_KEY, watchlist.value)

    if (saveTimer) window.clearTimeout(saveTimer)
    saveTimer = window.setTimeout(async () => {
      saving.value = true
      try {
        await fetchSaveCockpitLayout(payload)
      } catch {
        // 本地缓存已落盘，网络失败静默保留下次同步
      } finally {
        saving.value = false
      }
    }, 400)
  }

  async function loadLayout() {
    if (loaded.value) return
    const cached = loadJson<CockpitLayoutDTO | null>(LS_LAYOUT_KEY, null)
    if (cached) applyDto(cached)
    loaded.value = true

    try {
      const remote = await fetchGetCockpitLayout()
      if (remote) {
        applyDto(remote)
        saveJson(LS_LAYOUT_KEY, buildPayload())
      } else {
        // 首次从数据库读取为空：把默认版面与本地既有自选股同步到后端
        await fetchSaveCockpitLayout(buildPayload())
      }
    } catch {
      // 未登录或网络暂不可用时保持默认/本地缓存
    }
  }

  function setActiveTab(tabId: string) {
    if (!TAB_PRESETS.some((t) => t.id === tabId)) return
    activeTab.value = tabId
    scheduleSave()
  }

  function toggleWidget(id: string) {
    const meta = WIDGET_MAP[id]
    if (!meta) return
    const list = [...activeWidgets.value]
    const idx = list.findIndex((w) => w.id === id)
    if (idx >= 0) {
      list.splice(idx, 1)
    } else {
      list.push({ id, span: meta.defaultSpan })
    }
    tabLayouts.value = { ...tabLayouts.value, [activeTab.value]: list }
    scheduleSave()
  }

  function setWidgetSpan(id: string, span: WidgetSpan) {
    const list = activeWidgets.value.map((w) => (w.id === id ? { ...w, span } : w))
    tabLayouts.value = { ...tabLayouts.value, [activeTab.value]: list }
    scheduleSave()
  }

  function moveWidget(id: string, delta: -1 | 1) {
    const list = [...activeWidgets.value]
    const idx = list.findIndex((w) => w.id === id)
    const target = idx + delta
    if (idx < 0 || target < 0 || target >= list.length) return
    const [item] = list.splice(idx, 1)
    list.splice(target, 0, item)
    tabLayouts.value = { ...tabLayouts.value, [activeTab.value]: list }
    scheduleSave()
  }

  function reorderWidgets(fromIndex: number, toIndex: number) {
    if (fromIndex === toIndex) return
    const list = [...activeWidgets.value]
    if (fromIndex < 0 || fromIndex >= list.length || toIndex < 0 || toIndex >= list.length) return
    const [item] = list.splice(fromIndex, 1)
    list.splice(toIndex, 0, item)
    tabLayouts.value = { ...tabLayouts.value, [activeTab.value]: list }
    scheduleSave()
  }

  function resetActiveTab() {
    tabLayouts.value = {
      ...tabLayouts.value,
      [activeTab.value]: currentTabPreset.value.widgets.map((w) => ({ ...w })),
    }
    scheduleSave()
  }

  function toggleFavoriteBoard(code: string) {
    if (!code) return
    if (favoriteBoards.value.includes(code)) {
      favoriteBoards.value = favoriteBoards.value.filter((c) => c !== code)
    } else {
      favoriteBoards.value = [...favoriteBoards.value, code]
    }
    scheduleSave()
  }

  function isFavoriteBoard(code: string) {
    return favoriteBoards.value.includes(code)
  }

  function addWatchlistRow(code: string, name: string): boolean {
    if (!code || watchlist.value.some((s) => s.code === code)) return false
    watchlist.value = [...watchlist.value, { code, name }]
    scheduleSave()
    return true
  }

  function removeWatchlistRow(code: string) {
    watchlist.value = watchlist.value.filter((s) => s.code !== code)
    scheduleSave()
  }

  return {
    activeTab,
    tabLayouts,
    favoriteBoards,
    watchlist,
    editing,
    drawerOpen,
    saving,
    currentTabPreset,
    activeWidgets,
    activeWidgetIds,
    loadLayout,
    setActiveTab,
    toggleWidget,
    setWidgetSpan,
    moveWidget,
    reorderWidgets,
    resetActiveTab,
    toggleFavoriteBoard,
    isFavoriteBoard,
    addWatchlistRow,
    removeWatchlistRow,
  }
})
