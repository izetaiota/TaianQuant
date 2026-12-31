<template>
  <CockpitPanel title="产业链上下游全景" icon="ri-node-tree" accent="#34d399" body-class="ch-body">
    <template #right>
      <div class="ch-head-right">
        <button class="ch-mini ch-refresh" :disabled="refreshing" title="用各环节问财查询语实时筛选个股" @click="refreshFromIwencai">
          {{ refreshing ? '问财中…' : '问财刷新' }}
        </button>
        <button class="ch-mini ch-upd" title="粘贴问财结论，更新当前产业链股票" @click="openEditor">更新</button>
      </div>
    </template>

    <div class="ch-shell">
      <div class="ch-tabs-bar">
        <button v-for="c in CHAINS" :key="c.id" class="ch-tab" :class="{ on: c.id === activeId }" @click="activeId = c.id">
          <span class="ch-tab-icon">{{ c.icon }}</span>{{ c.name }}
        </button>
      </div>
      <div class="ch-layout">
      <!-- 左：三段（上/中/下）+ 关联板块热度 -->
      <div class="ch-main">
        <div class="ch-cols">
          <div v-for="(seg, si) in chain.segments" :key="seg.name" class="ch-col">
            <div class="ch-col-head">
              <span class="ch-badge" :style="{ background: SEG_COLORS[si] + '22', color: SEG_COLORS[si] }">{{ SEG_STAGES[si] || si + 1 }}</span>
              <div class="ch-col-title-col">
                <span class="ch-col-name">{{ seg.name }}<span v-if="si === 0 && hasOverride" class="ch-edited">已编辑</span></span>
                <span class="ch-col-desc">{{ seg.desc }}</span>
              </div>
            </div>
            <div class="ch-stocks">
              <QuoteRow
                v-for="s in seg.stocks" :key="s.code"
                :code="s.code" :name="s.name" :tag="s.tag"
                spark boards flow variant="card"
              />
            </div>
          </div>
        </div>

        <div v-if="relatedBoards.length" class="ch-boards">
          <span class="ch-boards-label">关联板块热度</span>
          <span class="ch-boards-list">
            <span v-for="b in relatedBoards" :key="b.code" class="ch-board">
              <span class="ch-board-kind" :class="b.kind">{{ b.kind === 'industry' ? '行业' : '概念' }}</span>
              <span class="ch-board-name">{{ b.name }}</span>
              <span class="ch-board-pct" :class="cls(b.pct)">{{ fmtPct(b.pct) }}</span>
              <span class="ch-board-lead">{{ b.leadName }}</span>
            </span>
          </span>
        </div>
      </div>

      <!-- 右：关键技术 + 热点新闻 -->
      <aside class="ch-side">
        <div class="ch-side-tech">
          <div class="ch-side-title">行业关键技术</div>
          <div class="ch-tech-tags">
            <span v-for="t in chain.tech" :key="t" class="ch-tech-tag">{{ t }}</span>
          </div>
        </div>
        <div class="ch-side-news">
          <div class="ch-side-title">
            行业热点新闻 <span class="ch-side-sub">关键词匹配 · {{ chainNews.length }}条</span>
          </div>
          <div class="ch-news-list">
            <div v-for="n in chainNews" :key="n.id" class="ch-news-item">
              <div class="ch-news-time">{{ fmtTime(n.time) }}</div>
              <div class="ch-news-text"><span v-if="n.title" class="ch-news-title">{{ n.title }} </span>{{ n.content }}</div>
            </div>
            <div v-if="news && !chainNews.length" class="ch-news-empty">当前快讯流中暂无该产业链相关新闻</div>
            <div v-else-if="!news" class="ch-news-empty">加载中…</div>
          </div>
        </div>
      </aside>
      </div>
    </div>

    <!-- 更新弹窗：粘贴问财结论，本地解析分段并覆盖当前产业链 -->
    <div v-if="editorOpen" class="ch-modal" @click.self="editorOpen = false">
      <div class="ch-dialog">
        <div class="ch-dialog-head">
          <span>更新「{{ chain.name }}」产业链股票</span>
          <button class="ch-dialog-x" @click="editorOpen = false">&times;</button>
        </div>
        <p class="ch-dialog-tip">粘贴问财/研报结论文本（含「上游/中游/下游」段落标题与「名称（代码）」），点击解析后按环节覆盖。</p>
        <textarea v-model="editorContent" class="ch-dialog-ta" rows="8"
          placeholder="上游·材料/设备&#10;北方华创（002371）、中微公司（688012）&#10;中游·制造/封测&#10;中芯国际（688981）&#10;下游·应用/终端&#10;韦尔股份（603501）"></textarea>
        <div v-if="parseError" class="ch-dialog-err">{{ parseError }}</div>
        <div v-for="w in parseWarnings" :key="w" class="ch-dialog-warn">{{ w }}</div>
        <div class="ch-dialog-actions">
          <button class="ch-mini ch-reset" @click="resetOverride">恢复默认</button>
          <button class="ch-mini ch-upd" :disabled="parsing" @click="submitEditor">
            {{ parsing ? '解析中…' : '解析并保存' }}
          </button>
        </div>
      </div>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import CockpitPanel from '../components/CockpitPanel.vue'
import QuoteRow from '../components/QuoteRow.vue'
import { usePolling } from '../composables/usePolling'
import { useSharedPolling } from '../composables/useSharedPolling'
import { api, type NewsItem } from '../lib/api'
import { unionBoards, canonBoardName, type NormBoard } from '../lib/boards'
import { POLL } from '../lib/intervals'
import { fmtTime } from '../lib/format'
import { CHAINS, SEG_STAGES, SEG_COLORS, type Chain, type ChainStock } from '../lib/chains'

const OVERRIDES_KEY = 'taian.cockpit.chain-overrides.v1'
type ChainOverride = { segments: { stocks: ChainStock[] }[] }

function loadOverrides(): Record<string, ChainOverride> {
  try {
    return JSON.parse(localStorage.getItem(OVERRIDES_KEY) || '{}')
  } catch { return {} }
}
function saveOverrides(v: Record<string, ChainOverride>) {
  try { localStorage.setItem(OVERRIDES_KEY, JSON.stringify(v)) } catch { /* 忽略 */ }
}

const activeId = ref(CHAINS[0].id)
const overrides = ref<Record<string, ChainOverride>>(loadOverrides())

// 合并内置链 + 本地覆盖（问财刷新/粘贴解析写入）
const chain = computed<Chain>(() => {
  const base = CHAINS.find((c) => c.id === activeId.value) ?? CHAINS[0]
  const ov = overrides.value[base.id]
  if (!ov) return base
  const segments = base.segments.map((seg, si) => ({ ...seg, stocks: ov.segments[si]?.stocks || seg.stocks }))
  return { ...base, segments }
})
const hasOverride = computed(() => !!overrides.value[chain.value.id])

// 快讯（与 NewsPanel 共享）+ 行业/概念板块合并
const { data: news } = useSharedPolling<NewsItem[]>('news:60', () => api.news(60), POLL.NEWS)
const { data: boards } = usePolling<NormBoard[]>(() => unionBoards(40), POLL.CHAIN_BOARDS)

const chainNews = computed(() => {
  if (!news.value) return []
  return news.value
    .filter((n) => chain.value.keywords.some((k) => `${n.title}${n.content}`.includes(k)))
    .slice(0, 10)
})
const relatedBoards = computed(() => {
  if (!boards.value) return []
  const keys = chain.value.keywords.map(canonBoardName)
  return boards.value
    .filter((b) => keys.some((k) => b.cname.includes(k) || k.includes(b.cname)))
    .sort((a, b) => b.pct - a.pct)
    .slice(0, 8)
})

// ── 问财刷新：用各环节 query 实时筛选个股，覆盖当前链 ──
const refreshing = ref(false)
async function refreshFromIwencai() {
  if (refreshing.value) return
  const base = CHAINS.find((c) => c.id === activeId.value) ?? CHAINS[0]
  refreshing.value = true
  try {
    const segs: { stocks: ChainStock[] }[] = []
    for (const seg of base.segments) {
      if (!seg.query) { segs.push({ stocks: seg.stocks }); continue }
      try {
        const res = await api.mysterySelect(seg.query, 36)
        const tag = seg.desc?.split('·')?.[0]?.trim() || seg.name
        const stocks = res.rows
          .filter((r) => /^(sh|sz|bj)\d{6}$/.test(r.code))
          .map((r) => ({ code: r.code, name: r.name, tag }))
          .slice(0, 10)
        segs.push({ stocks: stocks.length ? stocks : seg.stocks })
      } catch { segs.push({ stocks: seg.stocks }) }
    }
    const next = { ...overrides.value, [base.id]: { segments: segs } }
    overrides.value = next
    saveOverrides(next)
  } finally { refreshing.value = false }
}

// ── 更新弹窗：粘贴问财结论 → 后端本地解析 → 覆盖当前链 ──
const editorOpen = ref(false)
const editorContent = ref('')
const parsing = ref(false)
const parseError = ref('')
const parseWarnings = ref<string[]>([])

function openEditor() {
  editorContent.value = ''
  parseError.value = ''
  parseWarnings.value = []
  editorOpen.value = true
}

async function submitEditor() {
  if (parsing.value) return
  const content = editorContent.value.trim()
  if (!content) { parseError.value = '请粘贴问财/研报结论文本。'; return }
  parsing.value = true
  parseError.value = ''
  parseWarnings.value = []
  try {
    const base = CHAINS.find((c) => c.id === activeId.value) ?? CHAINS[0]
    const parsed = await api.parseChain(base.name, content)
    const total = parsed.segments.reduce((s, seg) => s + seg.stocks.length, 0)
    if (!total) {
      parseError.value = parsed.warnings?.[0] || '未解析出有效个股，请检查文本格式。'
      return
    }
    const segs = base.segments.map((seg, si) => {
      const p = parsed.segments[si]
      const tag = seg.desc?.split('·')?.[0]?.trim() || seg.name
      const stocks = (p?.stocks || []).map((st) => ({ code: st.code, name: st.name, tag })).slice(0, 10)
      return { stocks: stocks.length ? stocks : seg.stocks }
    })
    const next = { ...overrides.value, [base.id]: { segments: segs } }
    overrides.value = next
    saveOverrides(next)
    parseWarnings.value = parsed.warnings || []
    editorOpen.value = false
  } catch (e) {
    parseError.value = e instanceof Error ? e.message : String(e)
  } finally { parsing.value = false }
}

function resetOverride() {
  const id = chain.value.id
  const next = { ...overrides.value }
  delete next[id]
  overrides.value = next
  saveOverrides(next)
  editorOpen.value = false
}

const cls = (v: number) => (v > 0 ? 'up' : v < 0 ? 'down' : '')
const fmtPct = (v: number) => (v >= 0 ? '+' : '') + v.toFixed(2) + '%'
</script>

<style scoped>
:deep(.ch-body) { padding: 0; }

/* header */
.ch-head-right { display: flex; align-items: center; gap: 6px; }
.ch-tabs { display: flex; gap: 1px; flex-wrap: wrap; justify-content: flex-end; }
.ch-tab { border: none; background: transparent; color: #64748b; font-size: 10px; padding: 2px 6px; border-radius: 3px; cursor: pointer; transition: all 0.12s; white-space: nowrap; }
.ch-tab:hover { color: #cbd5e1; background: rgba(30, 41, 59, 0.5); }
.ch-tab.on { color: #6ee7b7; background: rgba(52, 211, 153, 0.18); font-weight: 600; }
.ch-tab-icon { margin-right: 3px; opacity: 0.75; }
.ch-mini { border-radius: 3px; font-size: 10px; font-weight: 600; padding: 1px 6px; cursor: pointer; white-space: nowrap; }
.ch-mini:disabled { opacity: 0.5; cursor: not-allowed; }
.ch-add { border: 1px solid rgba(52, 211, 153, 0.3); background: rgba(52, 211, 153, 0.1); color: #6ee7b7; }
.ch-upd { border: 1px solid rgba(34, 211, 238, 0.25); background: rgba(34, 211, 238, 0.1); color: #67e8f9; }
.ch-refresh { border: 1px solid rgba(52, 211, 153, 0.3); background: rgba(52, 211, 153, 0.1); color: #6ee7b7; }
.ch-reset { border: 1px solid rgba(148, 163, 184, 0.3); background: rgba(148, 163, 184, 0.08); color: #94a3b8; }
.ch-edited { margin-left: 5px; font-size: 8px; font-weight: 400; color: #67e8f9; background: rgba(34, 211, 238, 0.15); border-radius: 2px; padding: 0 3px; vertical-align: middle; }

/* 更新弹窗 */
.ch-modal { position: absolute; inset: 0; z-index: 30; display: flex; align-items: center; justify-content: center; background: rgba(3, 21, 40, 0.72); }
.ch-dialog { width: min(560px, 92%); background: #051b32; border: 1px solid rgba(51, 65, 85, 0.7); border-radius: 8px; padding: 14px 16px; box-shadow: 0 10px 40px rgba(0, 0, 0, 0.6); }
.ch-dialog-head { display: flex; align-items: center; justify-content: space-between; font-size: 13px; font-weight: 600; color: #e2e8f0; margin-bottom: 8px; }
.ch-dialog-x { border: none; background: transparent; color: #64748b; font-size: 18px; line-height: 1; cursor: pointer; }
.ch-dialog-x:hover { color: #cbd5e1; }
.ch-dialog-tip { font-size: 10px; color: #64748b; line-height: 1.5; margin: 0 0 8px; }
.ch-dialog-ta { width: 100%; box-sizing: border-box; resize: vertical; background: rgba(15, 23, 42, 0.6); border: 1px solid rgba(51, 65, 85, 0.6); border-radius: 5px; color: #cbd5e1; font-size: 11px; line-height: 1.6; padding: 8px; font-family: inherit; }
.ch-dialog-ta:focus { outline: none; border-color: rgba(34, 211, 238, 0.5); }
.ch-dialog-err { margin-top: 8px; font-size: 11px; color: #f87171; }
.ch-dialog-warn { margin-top: 4px; font-size: 10px; color: #fbbf24; }
.ch-dialog-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 12px; }
.ch-dialog-actions .ch-mini { padding: 4px 12px; font-size: 11px; }

/* layout */
.ch-shell { display: flex; flex-direction: column; height: 100%; min-height: 0; }
.ch-tabs-bar { display: flex; flex-wrap: wrap; gap: 3px 4px; padding: 6px 8px; border-bottom: 1px solid rgba(51, 65, 85, 0.45); background: rgba(15, 23, 42, 0.35); flex-shrink: 0; }
.ch-layout { display: flex; flex: 1; min-height: 0; }
.ch-main { display: flex; flex-direction: column; flex: 1; min-width: 0; padding: 8px; }
.ch-cols { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; flex: 1; min-height: 0; }
.ch-col { display: flex; flex-direction: column; min-height: 0; }
.ch-col-head { display: flex; align-items: flex-start; gap: 6px; margin-bottom: 6px; }
.ch-badge { display: inline-flex; align-items: center; justify-content: center; width: 18px; height: 18px; border-radius: 4px; font-size: 10px; font-weight: 700; flex-shrink: 0; }
.ch-col-title-col { min-width: 0; display: flex; flex-direction: column; }
.ch-col-name { font-size: 11px; font-weight: 600; color: #e2e8f0; }
.ch-col-desc { font-size: 9px; color: #64748b; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.ch-stocks { display: flex; flex-direction: column; gap: 2px; overflow-y: auto; min-height: 0; }
.ch-stocks::-webkit-scrollbar { width: 5px; }
.ch-stocks::-webkit-scrollbar-thumb { background: rgba(51, 65, 85, 0.6); border-radius: 3px; }
.ch-news-title { font-weight: 600; color: #e2e8f0; }
.ch-news-empty { padding: 16px; text-align: center; font-size: 10px; color: #475569; }
.ch-stock { display: grid; grid-template-columns: 1fr 56px auto; align-items: center; gap: 6px; padding: 4px 6px; border-radius: 4px; }
.ch-stock:hover { background: rgba(30, 41, 59, 0.4); }
.ch-stock-name-col { min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.ch-stock-top { display: flex; align-items: baseline; gap: 4px; min-width: 0; }
.ch-stock-name { font-size: 12px; color: #e2e8f0; white-space: nowrap; }
.ch-stock-tag { font-size: 8px; color: #94a3b8; background: rgba(51, 65, 85, 0.5); border-radius: 2px; padding: 0 3px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ch-stock-sub { display: flex; align-items: baseline; gap: 6px; }
.ch-stock-code { font-size: 9px; color: #475569; }
.ch-stock-amt { font-size: 9px; color: #64748b; font-variant-numeric: tabular-nums; }
.ch-stock-spark { height: 22px; display: flex; align-items: center; color: #64748b; }
.ch-stock-price-col { display: flex; flex-direction: column; align-items: flex-end; gap: 1px; }
.ch-stock-price { font-size: 12px; font-weight: 700; font-variant-numeric: tabular-nums; }
.ch-stock-pct { font-size: 10px; font-weight: 600; border-radius: 3px; padding: 0 4px; font-variant-numeric: tabular-nums; }

/* related boards */
.ch-boards { margin-top: 8px; border: 1px solid rgba(51, 65, 85, 0.35); background: rgba(30, 41, 59, 0.15); border-radius: 4px; padding: 6px 8px; }
.ch-boards-label { margin-right: 12px; font-size: 10px; font-weight: 600; color: #94a3b8; }
.ch-boards-list { display: inline-flex; flex-wrap: wrap; gap: 2px 16px; }
.ch-board { font-size: 10px; font-variant-numeric: tabular-nums; }
.ch-board-kind { margin-right: 4px; font-size: 8px; border-radius: 2px; padding: 0 3px; }
.ch-board-kind.industry { background: rgba(34, 211, 238, 0.15); color: #22d3ee; }
.ch-board-kind.concept { background: rgba(167, 139, 250, 0.15); color: #a78bfa; }
.ch-board-name { color: #cbd5e1; }
.ch-board-pct { margin-left: 4px; font-weight: 600; }
.ch-board-lead { margin-left: 4px; font-size: 9px; color: #64748b; }

/* right sidebar */
.ch-side { width: 300px; flex-shrink: 0; display: flex; flex-direction: column; border-left: 1px solid rgba(51, 65, 85, 0.5); min-height: 0; }
.ch-side-tech { border-bottom: 1px solid rgba(51, 65, 85, 0.5); padding: 8px; }
.ch-side-title { font-size: 10px; font-weight: 600; color: #cbd5e1; margin-bottom: 6px; }
.ch-side-sub { font-size: 9px; font-weight: 400; color: #64748b; margin-left: 4px; }
.ch-tech-tags { display: flex; flex-wrap: wrap; gap: 4px; }
.ch-tech-tag { font-size: 9px; color: #6ee7b7; border: 1px solid rgba(52, 211, 153, 0.25); background: rgba(52, 211, 153, 0.08); border-radius: 3px; padding: 1px 6px; }
.ch-side-news { flex: 1; min-height: 0; overflow-y: auto; padding: 8px; }
.ch-side-news::-webkit-scrollbar { width: 5px; }
.ch-side-news::-webkit-scrollbar-thumb { background: rgba(51, 65, 85, 0.6); border-radius: 3px; }
.ch-news-list { display: flex; flex-direction: column; gap: 4px; }
.ch-news-item { border-radius: 3px; padding: 4px 6px; transition: background 0.12s; }
.ch-news-item:hover { background: rgba(30, 41, 59, 0.4); }
.ch-news-time { font-size: 9px; color: #475569; font-variant-numeric: tabular-nums; }
.ch-news-text { margin-top: 2px; font-size: 10px; line-height: 1.5; color: #cbd5e1; }

.up { color: #f87171; } .down { color: #4ade80; }
.pill-up { background: rgba(239, 68, 68, 0.15); color: #f87171; }
.pill-down { background: rgba(34, 197, 94, 0.15); color: #4ade80; }
</style>
