<template>
  <div class="news-page">
    <el-tabs v-model="activeTab" class="news-tabs">
      <el-tab-pane label="抖音视频" name="douyin">
        <!-- 顶部操作栏 -->
        <div class="news-toolbar">
          <div class="toolbar-left">
            <el-input
              v-model="urlInput"
              placeholder="粘贴抖音视频链接，按回车提交"
              clearable
              class="url-input"
              @keyup.enter="handleSubmit"
            >
              <template #prefix>
                <ArtSvgIcon icon="ri:links-line" />
              </template>
            </el-input>
            <el-button type="primary" :loading="submitting" @click="handleSubmit">
              <ArtSvgIcon icon="ri:add-line" class="mr-1" />提交分析
            </el-button>
          </div>
          <div class="toolbar-right">
            <el-input
              v-model="keyword"
              placeholder="搜索标题/作者"
              clearable
              class="search-input"
              @clear="loadList"
              @keyup.enter="loadList"
            >
              <template #prefix>
                <ArtSvgIcon icon="ri:search-line" />
              </template>
            </el-input>
            <el-select
              v-model="statusFilter"
              placeholder="全部状态"
              clearable
              class="status-select"
              @change="loadList"
            >
              <el-option label="待处理" value="pending" />
              <el-option label="采集中" value="fetching" />
              <el-option label="转写中" value="transcribing" />
              <el-option label="分析中" value="analyzing" />
              <el-option label="已完成" value="done" />
              <el-option label="失败" value="failed" />
            </el-select>
            <el-button :icon="RefreshRight" circle @click="loadList" />
          </div>
        </div>

        <!-- 视频卡片列表 -->
        <div v-loading="loading" class="news-grid">
          <div v-if="!loading && list.length === 0" class="news-empty">
            <el-empty description="暂无视频数据，粘贴抖音链接开始分析" />
          </div>

          <div v-for="item in list" :key="item.id" class="video-card" @click="openDetail(item)">
            <!-- 封面 -->
            <div class="card-cover">
              <img v-if="item.cover_url" :src="item.cover_url" alt="" loading="lazy" />
              <div v-else class="cover-placeholder">
                <ArtSvgIcon icon="ri:video-line" class="text-3xl text-gray-300" />
              </div>
              <span v-if="item.duration" class="card-duration">{{
                fmtDuration(item.duration)
              }}</span>
              <span class="card-status" :class="'st-' + item.status">{{
                statusLabel(item.status)
              }}</span>
            </div>

            <!-- 内容 -->
            <div class="card-body">
              <div class="card-title">{{ item.title || item.desc || '无标题' }}</div>
              <div class="card-meta">
                <span class="card-author">
                  <ArtSvgIcon icon="ri:user-3-line" class="mr-0.5" />{{ item.author || '未知' }}
                </span>
                <span v-if="item.publish_time" class="card-time">{{
                  fmtDate(item.publish_time)
                }}</span>
              </div>

              <!-- 数据指标 -->
              <div class="card-stats">
                <span><ArtSvgIcon icon="ri:play-line" />{{ fmtNum(item.play_count) }}</span>
                <span><ArtSvgIcon icon="ri:heart-3-line" />{{ fmtNum(item.like_count) }}</span>
                <span><ArtSvgIcon icon="ri:chat-1-line" />{{ fmtNum(item.comment_count) }}</span>
              </div>

              <!-- AI 分析标签 -->
              <div v-if="item.analysis" class="card-analysis">
                <el-tag
                  :type="sentimentType(item.analysis.sentiment)"
                  size="small"
                  effect="plain"
                  round
                >
                  {{ sentimentLabel(item.analysis.sentiment) }}
                </el-tag>
                <el-tag
                  v-if="item.analysis.finance_related"
                  type="warning"
                  size="small"
                  effect="plain"
                  round
                >
                  财经相关
                </el-tag>
                <el-tag
                  v-for="kw in (item.analysis.keywords || []).slice(0, 3)"
                  :key="kw"
                  size="small"
                  effect="plain"
                  round
                >
                  {{ kw }}
                </el-tag>
              </div>
              <div v-if="item.analysis?.summary" class="card-summary">
                {{ item.analysis.summary }}
              </div>
            </div>

            <!-- 操作 -->
            <div class="card-actions" @click.stop>
              <el-button text size="small" @click="handleReanalyze(item.id)">
                <ArtSvgIcon icon="ri:refresh-line" />
              </el-button>
              <el-popconfirm title="确定删除？" @confirm="handleDelete(item.id)">
                <template #reference>
                  <el-button text size="small" type="danger">
                    <ArtSvgIcon icon="ri:delete-bin-line" />
                  </el-button>
                </template>
              </el-popconfirm>
            </div>
          </div>
        </div>

        <!-- 分页 -->
        <div v-if="total > pageSize" class="news-pagination">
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
          :title="detailData?.title || '视频详情'"
          size="520px"
          direction="rtl"
        >
          <template v-if="detailData">
            <div class="detail-section">
              <div class="detail-label">基本信息</div>
              <div class="detail-row">
                <span class="detail-key">作者</span>
                <span>{{ detailData.author }}</span>
              </div>
              <div class="detail-row">
                <span class="detail-key">发布时间</span>
                <span>{{ detailData.publish_time ? fmtDate(detailData.publish_time) : '--' }}</span>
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
              <div class="detail-row">
                <span class="detail-key">链接</span>
                <a :href="detailData.url" target="_blank" class="text-primary">{{
                  detailData.url
                }}</a>
              </div>
            </div>

            <div v-if="detailData.desc" class="detail-section">
              <div class="detail-label">视频文案</div>
              <div class="detail-text">{{ detailData.desc }}</div>
            </div>

            <div v-if="detailData.transcript" class="detail-section">
              <div class="detail-label">语音转写</div>
              <div class="detail-text transcript">{{ detailData.transcript }}</div>
            </div>

            <div v-if="detailData.analysis" class="detail-section">
              <div class="detail-label">AI 分析结果</div>
              <div class="analysis-grid">
                <div class="analysis-item">
                  <span class="analysis-key">摘要</span>
                  <span>{{ detailData.analysis.summary }}</span>
                </div>
                <div class="analysis-item">
                  <span class="analysis-key">情感</span>
                  <el-tag :type="sentimentType(detailData.analysis.sentiment)" size="small">
                    {{ sentimentLabel(detailData.analysis.sentiment) }}
                    ({{ detailData.analysis.sentiment_score?.toFixed(2) }})
                  </el-tag>
                </div>
                <div class="analysis-item">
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
                <div v-if="detailData.analysis.finance_related" class="analysis-item">
                  <span class="analysis-key">财经话题</span>
                  <div class="flex flex-wrap gap-1">
                    <el-tag
                      v-for="t in detailData.analysis.finance_topics"
                      :key="t"
                      size="small"
                      type="warning"
                      effect="plain"
                      >{{ t }}</el-tag
                    >
                  </div>
                </div>
                <div v-if="detailData.analysis.investment_signal" class="analysis-item">
                  <span class="analysis-key">投资信号</span>
                  <span class="text-warning font-medium">{{
                    detailData.analysis.investment_signal
                  }}</span>
                </div>
              </div>
            </div>
          </template>
        </el-drawer>
      </el-tab-pane>

      <el-tab-pane label="新闻联播" name="cctv" lazy>
        <CctvNews />
      </el-tab-pane>

      <el-tab-pane label="X 动态" name="x" lazy>
        <XPosts />
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup lang="ts">
  import { ref, onMounted } from 'vue'
  import { RefreshRight } from '@element-plus/icons-vue'
  import { ElMessage } from 'element-plus'
  import {
    submitVideo,
    fetchVideoList,
    fetchVideoDetail,
    reanalyzeVideo,
    deleteVideo,
    type DouyinVideoItem,
    type DouyinVideoDetail
  } from '@/api/news'
  import CctvNews from './CctvNews.vue'
  import XPosts from './XPosts.vue'

  defineOptions({ name: 'DataNews' })

  // ── Tab ───────────────────────────────────────────
  const activeTab = ref('douyin')

  // ── 状态 ──────────────────────────────────────────
  const urlInput = ref('')
  const submitting = ref(false)
  const loading = ref(false)
  const keyword = ref('')
  const statusFilter = ref('')
  const page = ref(1)
  const pageSize = 18
  const total = ref(0)
  const list = ref<DouyinVideoItem[]>([])

  const drawerVisible = ref(false)
  const detailData = ref<DouyinVideoDetail | null>(null)

  // ── 加载列表 ──────────────────────────────────────
  async function loadList() {
    loading.value = true
    try {
      const res = (await fetchVideoList({
        page: page.value,
        page_size: pageSize,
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

  // ── 提交链接 ──────────────────────────────────────
  async function handleSubmit() {
    const url = urlInput.value.trim()
    if (!url) return ElMessage.warning('请输入抖音视频链接')
    if (!url.includes('douyin.com') && !url.includes('iesdouyin.com')) {
      return ElMessage.warning('请输入有效的抖音链接')
    }
    submitting.value = true
    try {
      const res = (await submitVideo(url)) as any
      if (res?.duplicate) {
        ElMessage.info('该视频已存在')
      } else {
        ElMessage.success('已提交，正在后台分析')
        urlInput.value = ''
      }
      loadList()
    } catch {
      ElMessage.error('提交失败')
    } finally {
      submitting.value = false
    }
  }

  // ── 详情 ──────────────────────────────────────────
  async function openDetail(item: DouyinVideoItem) {
    drawerVisible.value = true
    detailData.value = null
    try {
      detailData.value = (await fetchVideoDetail(item.id)) as any
    } catch {
      ElMessage.error('获取详情失败')
    }
  }

  // ── 重新分析 ──────────────────────────────────────
  async function handleReanalyze(id: number) {
    try {
      await reanalyzeVideo(id)
      ElMessage.success('已重新提交分析')
      loadList()
    } catch {
      ElMessage.error('操作失败')
    }
  }

  // ── 删除 ──────────────────────────────────────────
  async function handleDelete(id: number) {
    try {
      await deleteVideo(id)
      ElMessage.success('已删除')
      loadList()
    } catch {
      ElMessage.error('删除失败')
    }
  }

  // ── 格式化工具 ────────────────────────────────────
  function fmtDuration(s: number) {
    const m = Math.floor(s / 60)
    const sec = s % 60
    return `${m}:${sec.toString().padStart(2, '0')}`
  }

  function fmtNum(n: number | null) {
    if (n == null) return '--'
    if (n >= 10000) return (n / 10000).toFixed(1) + '万'
    return n.toLocaleString()
  }

  function fmtDate(d: string) {
    if (!d) return ''
    return d.slice(0, 16).replace('T', ' ')
  }

  function statusLabel(s: string) {
    const map: Record<string, string> = {
      pending: '待处理',
      fetching: '采集中',
      transcribing: '转写中',
      analyzing: '分析中',
      done: '已完成',
      failed: '失败'
    }
    return map[s] || s
  }

  function statusTagType(s: string) {
    const map: Record<string, string> = {
      done: 'success',
      failed: 'danger',
      pending: 'info',
      fetching: 'warning',
      transcribing: 'warning',
      analyzing: 'warning'
    }
    return (map[s] || 'info') as any
  }

  function sentimentLabel(s: string) {
    return { positive: '积极', negative: '消极', neutral: '中性' }[s] || s
  }

  function sentimentType(s: string) {
    return ({ positive: 'success', negative: 'danger', neutral: 'info' }[s] || 'info') as any
  }

  onMounted(loadList)
</script>

<style scoped>
  .news-page {
    display: flex;
    flex-direction: column;
    gap: 16px;
    padding: 20px;
  }

  /* ── 工具栏 ────────────────────────────────────────── */
  .news-toolbar {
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
  }

  .url-input {
    width: 420px;
  }

  .search-input {
    width: 200px;
  }

  .status-select {
    width: 130px;
  }

  /* ── 卡片网格 ──────────────────────────────────────── */
  .news-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
    gap: 16px;
    min-height: 200px;
  }

  .news-empty {
    grid-column: 1 / -1;
    display: flex;
    justify-content: center;
    padding: 60px 0;
  }

  .video-card {
    display: flex;
    flex-direction: column;
    border-radius: 10px;
    background: var(--el-bg-color);
    border: 1px solid var(--el-border-color-lighter);
    overflow: hidden;
    cursor: pointer;
    transition:
      box-shadow 0.2s,
      transform 0.2s;
  }

  .video-card:hover {
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.08);
    transform: translateY(-2px);
  }

  /* ── 封面 ──────────────────────────────────────────── */
  .card-cover {
    position: relative;
    width: 100%;
    aspect-ratio: 16 / 9;
    background: var(--el-fill-color-light);
    overflow: hidden;
  }

  .card-cover img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }

  .cover-placeholder {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 100%;
    height: 100%;
  }

  .card-duration {
    position: absolute;
    bottom: 6px;
    right: 6px;
    background: rgba(0, 0, 0, 0.65);
    color: #fff;
    font-size: 11px;
    padding: 1px 6px;
    border-radius: 4px;
  }

  .card-status {
    position: absolute;
    top: 6px;
    left: 6px;
    font-size: 10px;
    padding: 1px 8px;
    border-radius: 10px;
    color: #fff;
    font-weight: 500;
  }

  .st-pending {
    background: var(--el-color-info);
  }
  .st-fetching,
  .st-transcribing,
  .st-analyzing {
    background: var(--el-color-warning);
  }
  .st-done {
    background: var(--el-color-success);
  }
  .st-failed {
    background: var(--el-color-danger);
  }

  /* ── 卡片正文 ──────────────────────────────────────── */
  .card-body {
    flex: 1;
    padding: 12px 14px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .card-title {
    font-size: 13px;
    font-weight: 600;
    line-height: 1.4;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
    color: var(--el-text-color-primary);
  }

  .card-meta {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 11px;
    color: var(--el-text-color-secondary);
  }

  .card-author {
    display: flex;
    align-items: center;
    gap: 2px;
  }

  .card-stats {
    display: flex;
    gap: 14px;
    font-size: 11px;
    color: var(--el-text-color-secondary);
  }

  .card-stats span {
    display: flex;
    align-items: center;
    gap: 3px;
  }

  .card-analysis {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
  }

  .card-summary {
    font-size: 12px;
    color: var(--el-text-color-regular);
    line-height: 1.5;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  /* ── 操作按钮 ──────────────────────────────────────── */
  .card-actions {
    display: flex;
    justify-content: flex-end;
    padding: 4px 10px 8px;
    gap: 4px;
  }

  /* ── 分页 ──────────────────────────────────────────── */
  .news-pagination {
    display: flex;
    justify-content: center;
    padding: 8px 0;
  }

  /* ── 详情抽屉 ──────────────────────────────────────── */
  .detail-section {
    margin-bottom: 20px;
  }

  .detail-label {
    font-size: 13px;
    font-weight: 600;
    color: var(--el-text-color-primary);
    margin-bottom: 10px;
    padding-bottom: 6px;
    border-bottom: 1px solid var(--el-border-color-lighter);
  }

  .detail-row {
    display: flex;
    gap: 12px;
    margin-bottom: 8px;
    font-size: 13px;
    line-height: 1.5;
  }

  .detail-key {
    flex-shrink: 0;
    width: 64px;
    color: var(--el-text-color-secondary);
  }

  .detail-text {
    font-size: 13px;
    line-height: 1.7;
    color: var(--el-text-color-regular);
    white-space: pre-wrap;
    word-break: break-all;
  }

  .detail-text.transcript {
    max-height: 300px;
    overflow-y: auto;
    padding: 10px;
    background: var(--el-fill-color-lighter);
    border-radius: 6px;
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
    line-height: 1.5;
  }

  .analysis-key {
    flex-shrink: 0;
    width: 56px;
    color: var(--el-text-color-secondary);
    font-weight: 500;
  }
</style>
