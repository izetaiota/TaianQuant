<template>
  <CockpitPanel title="实时热点 · 7×24 快讯" icon="ri-rss-line" accent="#f472b6" body-class="cp-scroll">
    <template #right>
      <div class="nw-tabs">
        <button class="nw-tab" :class="{ on: view === 'news' }" @click="view = 'news'">快讯</button>
        <button class="nw-tab ai" :class="{ on: view === 'ai' }" @click="view = 'ai'">AI观察</button>
        <label v-if="view === 'news'" class="nw-auto" title="有新快讯时自动滚动到顶部">
          <input type="checkbox" v-model="autoScroll" />
          自动滚动
        </label>
        <span class="nw-count">{{ news.length }}条</span>
      </div>
    </template>

    <div v-if="view === 'news'" ref="listRef" class="nw-list">
      <div v-if="loading && !news.length" class="nw-loading">加载中…</div>
      <article v-for="n in news" :key="n.id" class="nw-item" :class="{ tagged: tagOf(n), fresh: newIds.has(n.id) }">
        <div class="nw-meta">
          <span class="nw-date">{{ n.news_date }}</span>
          <span v-if="tagOf(n)" class="nw-tag" :style="tagStyle(tagOf(n)!)">{{ tagOf(n) }}</span>
          <span v-if="newIds.has(n.id)" class="nw-new">NEW</span>
          <span v-if="n.seq != null" class="nw-seq">#{{ n.seq }}</span>
        </div>
        <h3 v-if="n.title" class="nw-title">{{ n.title }}</h3>
        <p class="nw-content">{{ n.content }}</p>
      </article>
      <div v-if="!loading && !news.length" class="nw-loading">暂无快讯</div>
    </div>

    <div v-else class="nw-ai">
      <div v-for="a in aiNotes" :key="a.title" class="nw-ai-item">
        <div class="nw-ai-head">
          <span class="nw-ai-dot" :style="{ background: a.color }"></span>
          <span class="nw-ai-title">{{ a.title }}</span>
          <span class="nw-ai-tag">AI</span>
        </div>
        <p class="nw-ai-text">{{ a.text }}</p>
      </div>
      <div class="nw-ai-note">演示 · AI 观察摘要（接入模型后自动生成）</div>
    </div>
  </CockpitPanel>
</template>

<script setup lang="ts">
import { ref, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { fetchCctvList } from '@/api/news'
import CockpitPanel from '../components/CockpitPanel.vue'
import { POLL } from '../lib/intervals'

const view = ref<'news' | 'ai'>('news')
const news = ref<any[]>([])
const loading = ref(false)
const listRef = ref<HTMLElement | null>(null)
const autoScroll = ref(true)
const newIds = ref<Set<number>>(new Set())
const seen = new Set<number>()

const CHAIN_KW: Record<string, string> = {
  半导体: '#22d3ee', 芯片: '#22d3ee', 算力: '#22d3ee', AI: '#22d3ee', 人工智能: '#22d3ee',
  光伏: '#a3e635', 新能源: '#34d399', 医药: '#f472b6', 军工: '#fb923c',
}
const MACRO_KW = ['央行', '降准', '降息', 'LPR', 'MLF', '政策', '国务院', '发改委', '财政']

function tagOf(n: any): string | null {
  const text = `${n.title || ''}${n.content || ''}`
  for (const k of Object.keys(CHAIN_KW)) if (text.includes(k)) return k
  if (MACRO_KW.some((k) => text.includes(k))) return '宏观'
  return null
}
function tagStyle(tag: string) {
  const c = CHAIN_KW[tag] || '#fbbf24'
  return { color: c, background: c + '22' }
}

const aiNotes = [
  { title: '资金面', color: '#22d3ee', text: '两市成交回升，主力资金净流入集中于半导体与算力方向，题材轮动加快。' },
  { title: '风格', color: '#a78bfa', text: '大盘蓝筹与高股息防御占优，小盘成长分化，注意高位股回撤风险。' },
  { title: '事件', color: '#fb7185', text: '关注美联储议息与国内政策窗口，外围利率下行利好成长风格估值修复。' },
]

async function load() {
  loading.value = true
  try {
    const res = (await fetchCctvList({ page: 1, page_size: 40 }, false)) as unknown as any
    const items = Array.isArray(res?.items) ? res.items : (Array.isArray(res) ? res : [])
    // 首次加载只建立“已读”基线，不打 NEW；后续轮询出现的新 id 才标记 NEW 并置顶滚动
    const fresh = items.filter((it: any) => it?.id != null && !seen.has(it.id)).map((it: any) => it.id)
    if (seen.size > 0 && fresh.length) {
      newIds.value = new Set(fresh)
      if (autoScroll.value) {
        await nextTick()
        listRef.value?.scrollTo({ top: 0, behavior: 'smooth' })
      }
    }
    items.forEach((it: any) => { if (it?.id != null) seen.add(it.id) })
    news.value = items
  } catch { /* 保留上次数据 */ } finally { loading.value = false }
}

let timer: number | undefined
onMounted(() => {
  load()
  timer = window.setInterval(load, POLL.NEWS)
})
onBeforeUnmount(() => { if (timer) window.clearInterval(timer) })
</script>

<style scoped>
.nw-tabs { display: flex; align-items: center; gap: 4px; }
.nw-tab { border: none; background: transparent; color: #64748b; font-size: 10px; padding: 2px 7px; border-radius: 3px; cursor: pointer; }
.nw-tab:hover { color: #cbd5e1; }
.nw-tab.on { color: #f472b6; background: rgba(244, 114, 182, 0.15); font-weight: 600; }
.nw-tab.ai.on { color: #22d3ee; background: rgba(34, 211, 238, 0.15); }
.nw-count { font-size: 10px; color: #64748b; margin-left: 2px; }
.nw-auto { display: flex; align-items: center; gap: 3px; font-size: 10px; color: #64748b; cursor: pointer; margin-left: 4px; }
.nw-auto input { accent-color: #22d3ee; width: 11px; height: 11px; cursor: pointer; }

.nw-list { display: flex; flex-direction: column; gap: 4px; padding: 4px; }
.nw-loading { padding: 16px; text-align: center; font-size: 11px; color: #64748b; }
.nw-item { border-left: 2px solid rgba(51, 65, 85, 0.5); padding: 5px 8px; border-radius: 3px; transition: background 0.12s; }
.nw-item.tagged { border-left-color: #22d3ee; }
.nw-item.fresh { border-left-color: #22d3ee; background: rgba(34, 211, 238, 0.06); animation: nw-flash 1.2s ease-out; }
.nw-item:hover { background: rgba(30, 41, 59, 0.3); }
@keyframes nw-flash { 0% { background: rgba(34, 211, 238, 0.22); } 100% { background: rgba(34, 211, 238, 0.06); } }
.nw-meta { display: flex; align-items: center; gap: 8px; }
.nw-date { font-size: 10px; color: #64748b; font-variant-numeric: tabular-nums; }
.nw-tag { font-size: 9px; padding: 0 4px; border-radius: 2px; }
.nw-new { font-size: 9px; padding: 0 4px; border-radius: 2px; color: #22d3ee; background: rgba(34, 211, 238, 0.2); font-weight: 600; letter-spacing: 0.05em; }
.nw-seq { font-size: 9px; color: #38bdf8; background: rgba(56, 189, 248, 0.12); padding: 0 4px; border-radius: 2px; }
.nw-title { margin: 3px 0 0; font-size: 12px; font-weight: 600; line-height: 1.4; color: #e2e8f0; }
.nw-content { margin: 2px 0 0; font-size: 11px; line-height: 1.55; color: #94a3b8; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }

.nw-ai { display: flex; flex-direction: column; gap: 8px; padding: 8px; }
.nw-ai-item { border: 1px solid rgba(51, 65, 85, 0.3); background: rgba(30, 41, 59, 0.2); border-radius: 5px; padding: 8px 10px; }
.nw-ai-head { display: flex; align-items: center; gap: 6px; margin-bottom: 4px; }
.nw-ai-dot { width: 6px; height: 6px; border-radius: 50%; }
.nw-ai-title { font-size: 12px; font-weight: 600; color: #e2e8f0; }
.nw-ai-tag { margin-left: auto; font-size: 8px; color: #22d3ee; background: rgba(34, 211, 238, 0.15); padding: 0 4px; border-radius: 2px; }
.nw-ai-text { margin: 0; font-size: 11px; line-height: 1.6; color: #94a3b8; }
.nw-ai-note { text-align: center; font-size: 10px; color: #475569; padding: 4px; }
</style>
