// 财报窗口共享状态（FinContext 的 Vue 模块单例版）— 移植自 fin/FinContext.ts + useFinData.ts
// 公司选择（finCompany/finTrend/finPeer 共享）+ 报告期（宏观面板共享）
// financeBoard 按 period 共享一份轮询；financeMain 按 code 共享一份轮询。
import { reactive, ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { api, type FinanceBoard, type FinanceMain } from '../lib/api'
import { POLL } from '../lib/intervals'
import { loadJson, saveJson } from '../lib/storage'

export interface FinCompany {
  code: string // sh600519 形式
  name: string
}

const DEFAULT_COMPANY: FinCompany = { code: 'sh600519', name: '贵州茅台' }
const LS_KEY = 'fin:recent'
const MAX_RECENT = 6

/** 按当前月份回推最近报告期（与服务端口径一致） */
function currentPeriod(d = new Date()): string {
  const m = d.getMonth() + 1
  const y = d.getFullYear()
  if (m <= 3) return `${y - 1}-09-30`
  if (m <= 6) return `${y}-03-31`
  if (m <= 9) return `${y}-06-30`
  return `${y}-09-30`
}
function prevPeriod(p: string): string {
  const y = p.slice(0, 4)
  const md = p.slice(4)
  const prevMd: Record<string, string> = { '-03-31': '-12-31', '-06-30': '-03-31', '-09-30': '-06-30', '-12-31': '-09-30' }
  return `${md === '-03-31' ? Number(y) - 1 : y}${prevMd[md] ?? '-09-30'}`
}
function periodLabel(p: string): string {
  const q: Record<string, string> = { '-03-31': 'Q1', '-06-30': 'Q2', '-09-30': 'Q3', '-12-31': 'Q4' }
  return `${p.slice(2, 4)}${q[p.slice(4)] ?? ''}`
}

const CUR = currentPeriod()
const PREV = prevPeriod(CUR)
export const PERIOD_OPTIONS = [
  { value: CUR, label: `${periodLabel(CUR)}·披露` },
  { value: PREV, label: periodLabel(PREV) },
]

export const finState = reactive({
  company: { ...DEFAULT_COMPANY } as FinCompany,
  recent: (loadJson(LS_KEY, []) as FinCompany[]).filter((x) => x && typeof x.code === 'string').slice(0, MAX_RECENT),
  period: CUR,
})

export function selectCompany(code: string, name: string) {
  finState.company = { code, name }
  finState.recent = [{ code, name }, ...finState.recent.filter((r) => r.code !== code)].slice(0, MAX_RECENT)
  saveJson(LS_KEY, finState.recent)
}
export function setPeriod(p: string) {
  finState.period = p
}

// ── 共享 financeBoard（按 period） ────────────────────────
const board = ref<FinanceBoard | null>(null)
const boardError = ref<string | null>(null)
let boardRefs = 0
let boardTimer: number | null = null

async function loadBoard() {
  try {
    board.value = await api.financeBoard(finState.period)
    boardError.value = null
  } catch (e) {
    boardError.value = e instanceof Error ? e.message : String(e)
  }
}
watch(() => finState.period, () => {
  board.value = null
  boardError.value = null
  if (boardRefs > 0) loadBoard()
})

export function useFinBoard() {
  onMounted(() => {
    boardRefs++
    if (boardTimer == null) {
      loadBoard()
      boardTimer = window.setInterval(loadBoard, POLL.FIN)
    }
  })
  onBeforeUnmount(() => {
    boardRefs--
    if (boardRefs <= 0 && boardTimer != null) {
      window.clearInterval(boardTimer)
      boardTimer = null
    }
  })
  return {
    board,
    error: boardError,
    loading: computed(() => board.value == null && boardError.value == null),
    retry: loadBoard,
  }
}

// ── 共享 financeMain（按 company.code） ───────────────────
const main = ref<FinanceMain | null>(null)
const mainError = ref<string | null>(null)
let mainRefs = 0
let mainTimer: number | null = null

async function loadMain() {
  try {
    main.value = await api.financeMain(finState.company.code)
    mainError.value = null
  } catch (e) {
    mainError.value = e instanceof Error ? e.message : String(e)
  }
}
watch(() => finState.company.code, () => {
  main.value = null
  mainError.value = null
  if (mainRefs > 0) loadMain()
})

export function useFinMain() {
  onMounted(() => {
    mainRefs++
    if (mainTimer == null) {
      loadMain()
      mainTimer = window.setInterval(loadMain, POLL.FIN)
    }
  })
  onBeforeUnmount(() => {
    mainRefs--
    if (mainRefs <= 0 && mainTimer != null) {
      window.clearInterval(mainTimer)
      mainTimer = null
    }
  })
  return {
    main,
    error: mainError,
    loading: computed(() => main.value == null && mainError.value == null),
    retry: loadMain,
  }
}
