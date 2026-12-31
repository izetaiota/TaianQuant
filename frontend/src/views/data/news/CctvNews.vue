<template>
  <div class="cctv-page">
    <!-- 工具栏 -->
    <div class="cctv-toolbar">
      <div class="toolbar-left">
        <el-date-picker
          v-model="syncDate"
          type="date"
          placeholder="选择日期"
          value-format="YYYYMMDD"
          class="date-input"
        />
        <el-button type="primary" :loading="syncing" @click="handleSync">
          <ArtSvgIcon icon="ri:download-cloud-line" class="mr-1" />拉取该日
        </el-button>

        <el-date-picker
          v-model="backfillRange"
          type="daterange"
          range-separator="~"
          start-placeholder="开始"
          end-placeholder="结束"
          value-format="YYYYMMDD"
          class="range-input"
        />
        <el-button :loading="backfilling" @click="handleBackfill">
          <ArtSvgIcon icon="ri:history-line" class="mr-1" />回补
        </el-button>
      </div>
      <div class="toolbar-right">
        <el-input
          v-model="keyword"
          placeholder="搜索标题/正文"
          clearable
          class="search-input"
          @clear="reload"
          @keyup.enter="reload"
        >
          <template #prefix><ArtSvgIcon icon="ri:search-line" /></template>
        </el-input>
        <el-select
          v-model="statusFilter"
          placeholder="全部状态"
          clearable
          class="status-select"
          @change="reload"
        >
          <el-option label="待分析" value="pending" />
          <el-option label="分析中" value="analyzing" />
          <el-option label="已完成" value="done" />
          <el-option label="失败" value="failed" />
        </el-select>
        <el-button :icon="RefreshRight" circle @click="reload" />
      </div>
    </div>

    <!-- 日期筛选条 -->
    <div v-if="dates.length" class="date-chips">
      <el-tag
        :type="!selectedDate ? 'primary' : 'info'"
        :effect="!selectedDate ? 'dark' : 'plain'"
        class="chip"
        @click="selectDate('')"
        >全部</el-tag
      >
      <el-tag
        v-for="d in dates"
        :key="d.news_date"
        :type="selectedDate === d.news_date ? 'primary' : 'info'"
        :effect="selectedDate === d.news_date ? 'dark' : 'plain'"
        class="chip"
        @click="selectDate(d.news_date)"
        >{{ d.news_date }} ({{ d.count }})</el-tag
      >
    </div>

    <!-- 条目列表 -->
    <div v-loading="loading" class="cctv-grid">
      <div v-if="!loading && list.length === 0" class="cctv-empty">
        <el-empty description="暂无新闻联播数据，点击「拉取该日」开始" />
      </div>

      <div v-for="item in list" :key="item.id" class="news-card" @click="openDetail(item)">
        <div class="card-head">
          <span class="card-badge">{{ item.news_date }} · 第{{ item.seq }}条</span>
          <div class="head-right">
            <span class="card-status" :class="'st-' + item.status">{{
              statusLabel(item.status)
            }}</span>
            <div class="card-actions" @click.stop>
              <el-button text size="small" @click="handleReanalyze(item.id)">
                <ArtSvgIcon icon="ri:refresh-line" />
              </el-button>
            </div>
          </div>
        </div>
        <div class="card-title">{{ item.title || '无标题' }}</div>

        <div v-if="item.analysis" class="card-tags">
          <el-tag v-if="item.analysis.category" size="small" effect="plain" round>{{
            item.analysis.category
          }}</el-tag>
          <el-tag :type="sentimentType(item.analysis.sentiment)" size="small" effect="plain" round>
            {{ sentimentLabel(item.analysis.sentiment) }}
          </el-tag>
          <el-tag
            v-if="item.analysis.importance === 'high'"
            type="danger"
            size="small"
            effect="plain"
            round
            >重要</el-tag
          >
          <el-tag
            v-if="item.analysis.market_related"
            type="warning"
            size="small"
            effect="plain"
            round
            >涉市场</el-tag
          >
        </div>

        <div v-if="item.analysis?.summary" class="card-summary">{{ item.analysis.summary }}</div>
        <div v-else class="card-summary text-muted">{{ (item.content || '').slice(0, 80) }}</div>

        <div v-if="item.analysis?.related_industries?.length" class="card-industries">
          <ArtSvgIcon icon="ri:building-line" class="mr-1" />
          {{ item.analysis.related_industries.slice(0, 4).join(' / ') }}
        </div>
      </div>
    </div>

    <!-- 分页 -->
    <div v-if="total > pageSize" class="cctv-pagination">
      <el-pagination
        v-model:current-page="page"
        :page-size="pageSize"
        :total="total"
        layout="prev, pager, next"
        background
        @current-change="loadList"
      />
    </div>

    <!-- 详情抽屉 -->
    <el-drawer
      v-model="drawerVisible"
      :title="detailData?.title || '新闻详情'"
      size="560px"
      direction="rtl"
    >
      <template v-if="detailData">
        <div class="detail-section">
          <div class="detail-row">
            <span class="detail-key">日期</span>
            <span>{{ detailData.news_date }} · 第 {{ detailData.seq }} 条</span>
          </div>
          <div class="detail-row">
            <span class="detail-key">来源</span>
            <el-tag size="small" effect="plain">{{ detailData.source }}</el-tag>
          </div>
          <div class="detail-row">
            <span class="detail-key">状态</span>
            <el-tag :type="statusTagType(detailData.status)" size="small">{{
              statusLabel(detailData.status)
            }}</el-tag>
          </div>
          <div v-if="detailData.error_msg" class="detail-row">
            <span class="detail-key">错误</span>
            <span class="text-danger">{{ detailData.error_msg }}</span>
          </div>
        </div>

        <div v-if="detailData.analysis" class="detail-section">
          <div class="detail-label">AI 分析</div>
          <div class="analysis-grid">
            <div class="analysis-item">
              <span class="analysis-key">摘要</span>
              <span>{{ detailData.analysis.summary }}</span>
            </div>
            <div class="analysis-item">
              <span class="analysis-key">分类</span>
              <span>{{ detailData.analysis.category }}</span>
            </div>
            <div class="analysis-item">
              <span class="analysis-key">情绪</span>
              <el-tag :type="sentimentType(detailData.analysis.sentiment)" size="small">
                {{ sentimentLabel(detailData.analysis.sentiment) }} ({{
                  detailData.analysis.sentiment_score?.toFixed(2)
                }})
              </el-tag>
            </div>
            <div v-if="detailData.analysis.policy_signal" class="analysis-item">
              <span class="analysis-key">政策信号</span>
              <span class="text-warning">{{ detailData.analysis.policy_signal }}</span>
            </div>
            <div v-if="detailData.analysis.keywords?.length" class="analysis-item">
              <span class="analysis-key">关键词</span>
              <div class="flex flex-wrap gap-1">
                <el-tag
                  v-for="kw in detailData.analysis.keywords"
                  :key="kw"
                  size="small"
                  effect="plain"
                  >{{ kw }}</el-tag
                >
              </div>
            </div>
            <div v-if="detailData.analysis.related_industries?.length" class="analysis-item">
              <span class="analysis-key">相关行业</span>
              <div class="flex flex-wrap gap-1">
                <el-tag
                  v-for="t in detailData.analysis.related_industries"
                  :key="t"
                  size="small"
                  type="warning"
                  effect="plain"
                  >{{ t }}</el-tag
                >
              </div>
            </div>
            <div v-if="detailData.analysis.related_concepts?.length" class="analysis-item">
              <span class="analysis-key">相关概念</span>
              <div class="flex flex-wrap gap-1">
                <el-tag
                  v-for="t in detailData.analysis.related_concepts"
                  :key="t"
                  size="small"
                  type="success"
                  effect="plain"
                  >{{ t }}</el-tag
                >
              </div>
            </div>
          </div>
        </div>

        <div v-if="detailData.content" class="detail-section">
          <div class="detail-label">正文</div>
          <div class="detail-text">{{ detailData.content }}</div>
        </div>
      </template>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
  import { ref, onMounted } from 'vue'
  import { RefreshRight } from '@element-plus/icons-vue'
  import { ElMessage } from 'element-plus'
  import {
    syncCctv,
    backfillCctv,
    fetchCctvDates,
    fetchCctvList,
    fetchCctvItem,
    reanalyzeCctvItem,
    type CctvNewsItem,
    type CctvNewsDetail,
    type CctvDateSummary
  } from '@/api/news'

  defineOptions({ name: 'CctvNews' })

  const syncDate = ref<string>('')
  const backfillRange = ref<[string, string] | null>(null)
  const syncing = ref(false)
  const backfilling = ref(false)

  const loading = ref(false)
  const keyword = ref('')
  const statusFilter = ref('')
  const selectedDate = ref('')
  const page = ref(1)
  const pageSize = 18
  const total = ref(0)
  const list = ref<CctvNewsItem[]>([])
  const dates = ref<CctvDateSummary[]>([])

  const drawerVisible = ref(false)
  const detailData = ref<CctvNewsDetail | null>(null)

  async function loadDates() {
    try {
      dates.value = ((await fetchCctvDates(30)) as any) || []
    } catch {
      dates.value = []
    }
  }

  async function loadList() {
    loading.value = true
    try {
      const res = (await fetchCctvList({
        page: page.value,
        page_size: pageSize,
        news_date: selectedDate.value || undefined,
        status: statusFilter.value || undefined,
        keyword: keyword.value || undefined
      })) as any
      list.value = res?.items || []
      total.value = res?.total || 0
    } catch {
      list.value = []
    } finally {
      loading.value = false
    }
  }

  function reload() {
    page.value = 1
    loadList()
  }

  function selectDate(d: string) {
    selectedDate.value = d
    reload()
  }

  async function handleSync() {
    syncing.value = true
    try {
      await syncCctv(syncDate.value || undefined)
      ElMessage.success('已提交拉取，稍候刷新查看')
      setTimeout(() => {
        loadDates()
        reload()
      }, 2500)
    } catch {
      ElMessage.error('拉取失败')
    } finally {
      syncing.value = false
    }
  }

  async function handleBackfill() {
    if (!backfillRange.value || backfillRange.value.length !== 2) {
      return ElMessage.warning('请选择回补日期区间')
    }
    backfilling.value = true
    try {
      await backfillCctv(backfillRange.value[0], backfillRange.value[1], true)
      ElMessage.success('已提交回补，后台处理中')
      setTimeout(() => {
        loadDates()
        reload()
      }, 3000)
    } catch {
      ElMessage.error('回补失败')
    } finally {
      backfilling.value = false
    }
  }

  async function openDetail(item: CctvNewsItem) {
    drawerVisible.value = true
    detailData.value = null
    try {
      detailData.value = (await fetchCctvItem(item.id)) as any
    } catch {
      ElMessage.error('获取详情失败')
    }
  }

  async function handleReanalyze(id: number) {
    try {
      await reanalyzeCctvItem(id)
      ElMessage.success('已重新提交分析')
      setTimeout(loadList, 2000)
    } catch {
      ElMessage.error('操作失败')
    }
  }

  function statusLabel(s: string) {
    return { pending: '待分析', analyzing: '分析中', done: '已完成', failed: '失败' }[s] || s
  }
  function statusTagType(s: string) {
    return ({ done: 'success', failed: 'danger', pending: 'info', analyzing: 'warning' }[s] ||
      'info') as any
  }
  function sentimentLabel(s: string) {
    return { positive: '积极', negative: '消极', neutral: '中性' }[s] || s
  }
  function sentimentType(s: string) {
    return ({ positive: 'success', negative: 'danger', neutral: 'info' }[s] || 'info') as any
  }

  onMounted(() => {
    loadDates()
    loadList()
  })
</script>

<style scoped>
  .cctv-page {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  .cctv-toolbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 12px;
  }
  .toolbar-left,
  .toolbar-right {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .date-input {
    width: 150px;
  }
  .range-input {
    width: 240px;
  }
  .search-input {
    width: 200px;
  }
  .status-select {
    width: 130px;
  }

  .date-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .chip {
    cursor: pointer;
    user-select: none;
  }

  .cctv-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
    gap: 16px;
    min-height: 200px;
  }
  .cctv-empty {
    grid-column: 1 / -1;
  }

  .news-card {
    position: relative;
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 14px 16px;
    border: 1px solid var(--el-border-color-lighter);
    border-radius: 10px;
    background: var(--el-bg-color);
    cursor: pointer;
    transition:
      box-shadow 0.2s,
      transform 0.2s;
  }
  .news-card:hover {
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.08);
    transform: translateY(-2px);
  }

  .card-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .head-right {
    display: flex;
    align-items: center;
    gap: 4px;
    flex-shrink: 0;
  }
  .card-badge {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
  .card-status {
    font-size: 12px;
  }
  .st-done {
    color: var(--el-color-success);
  }
  .st-failed {
    color: var(--el-color-danger);
  }
  .st-pending {
    color: var(--el-text-color-secondary);
  }
  .st-analyzing {
    color: var(--el-color-warning);
  }

  .card-title {
    font-size: 15px;
    font-weight: 600;
    line-height: 1.4;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }
  .card-tags {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .card-summary {
    font-size: 13px;
    color: var(--el-text-color-regular);
    line-height: 1.5;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }
  .text-muted {
    color: var(--el-text-color-secondary);
  }
  .card-industries {
    font-size: 12px;
    color: var(--el-color-warning);
  }

  .card-actions {
    display: flex;
    align-items: center;
    opacity: 0;
    transition: opacity 0.2s;
  }
  .news-card:hover .card-actions {
    opacity: 1;
  }
  .card-actions :deep(.el-button) {
    padding: 2px;
    height: auto;
  }

  .cctv-pagination {
    display: flex;
    justify-content: center;
  }

  /* 详情抽屉 */
  .detail-section {
    margin-bottom: 20px;
  }
  .detail-label {
    font-size: 14px;
    font-weight: 600;
    margin-bottom: 10px;
    padding-left: 8px;
    border-left: 3px solid var(--el-color-primary);
  }
  .detail-row {
    display: flex;
    gap: 12px;
    padding: 6px 0;
    font-size: 13px;
  }
  .detail-key {
    width: 72px;
    color: var(--el-text-color-secondary);
    flex-shrink: 0;
  }
  .detail-text {
    font-size: 13px;
    line-height: 1.7;
    color: var(--el-text-color-regular);
    white-space: pre-wrap;
  }
  .analysis-grid {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .analysis-item {
    display: flex;
    gap: 10px;
    font-size: 13px;
  }
  .analysis-key {
    width: 72px;
    color: var(--el-text-color-secondary);
    flex-shrink: 0;
  }
  .text-danger {
    color: var(--el-color-danger);
  }
  .text-warning {
    color: var(--el-color-warning);
  }
</style>
