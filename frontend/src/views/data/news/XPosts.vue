<template>
  <div class="x-page">
    <!-- 博主管理 -->
    <div class="watch-panel">
      <div class="watch-head">
        <span class="watch-title">
          <ArtSvgIcon icon="ri:twitter-x-line" class="mr-1" />关注博主
        </span>
        <div class="watch-ops">
          <el-input
            v-model="newScreenName"
            placeholder="X 用户名(@handle)"
            class="add-input"
            clearable
            @keyup.enter="handleAddUser"
          >
            <template #prepend>@</template>
          </el-input>
          <el-button type="primary" :loading="adding" @click="handleAddUser">
            <ArtSvgIcon icon="ri:add-line" class="mr-1" />添加
          </el-button>
          <el-button :loading="scanning" @click="handleScanAll">
            <ArtSvgIcon icon="ri:refresh-line" class="mr-1" />全量拉取
          </el-button>
        </div>
      </div>

      <div v-if="users.length" class="watch-list">
        <div v-for="u in users" :key="u.id" class="watch-chip" :class="{ off: !u.is_active }">
          <el-avatar v-if="u.avatar_url" :size="22" :src="u.avatar_url" />
          <div class="watch-info">
            <span class="watch-name">@{{ u.screen_name }}</span>
            <span v-if="u.display_name" class="watch-nick">{{ u.display_name }}</span>
          </div>
          <div class="watch-btns">
            <el-tooltip content="立即拉取" placement="top">
              <el-button text size="small" @click="handleSyncUser(u.id)">
                <ArtSvgIcon icon="ri:download-cloud-line" />
              </el-button>
            </el-tooltip>
            <el-tooltip :content="u.is_active ? '停用监控' : '启用监控'" placement="top">
              <el-button text size="small" @click="handleToggleUser(u.id)">
                <ArtSvgIcon :icon="u.is_active ? 'ri:pause-circle-line' : 'ri:play-circle-line'" />
              </el-button>
            </el-tooltip>
            <el-tooltip content="移除" placement="top">
              <el-button text size="small" @click="handleRemoveUser(u)">
                <ArtSvgIcon icon="ri:delete-bin-line" />
              </el-button>
            </el-tooltip>
          </div>
        </div>
      </div>
      <el-empty v-else description="暂无关注博主，添加后自动拉取推文" :image-size="60" />
    </div>

    <!-- 工具栏 -->
    <div class="x-toolbar">
      <el-select
        v-model="userFilter"
        placeholder="全部博主"
        clearable
        class="user-select"
        @change="reload"
      >
        <el-option v-for="u in users" :key="u.id" :label="'@' + u.screen_name" :value="u.screen_name" />
      </el-select>
      <el-input
        v-model="keyword"
        placeholder="搜索正文/作者"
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

    <!-- 推文列表 -->
    <div v-loading="loading" class="x-grid">
      <div v-if="!loading && list.length === 0" class="x-empty">
        <el-empty description="暂无推文，添加博主并拉取后展示" />
      </div>

      <div v-for="item in list" :key="item.id" class="x-card" @click="openDetail(item)">
        <div class="card-head">
          <div class="author">
            <el-avatar :size="24" :src="avatarOf(item.screen_name) || undefined" class="author-avatar">
              <ArtSvgIcon icon="ri:twitter-x-line" />
            </el-avatar>
            <span class="author-name">{{ item.author_name || item.screen_name }}</span>
            <span class="author-handle">@{{ item.screen_name }}</span>
          </div>
          <div class="head-right">
            <span class="card-status" :class="'st-' + item.status">{{
              statusLabel(item.status)
            }}</span>
            <div class="card-actions" @click.stop>
              <el-button text size="small" @click="handleReanalyze(item.id)">
                <ArtSvgIcon icon="ri:refresh-line" />
              </el-button>
              <el-button text size="small" @click="handleDelete(item.id)">
                <ArtSvgIcon icon="ri:delete-bin-line" />
              </el-button>
            </div>
          </div>
        </div>

        <div v-if="item.content" class="card-content">{{ item.content }}</div>

        <div v-if="hasMedia(item.media)" class="card-media" @click.stop>
          <div
            v-for="(tile, i) in cardMedia(item.media).tiles"
            :key="'m' + i"
            class="media-thumb"
          >
            <el-image
              v-if="tile.type === 'photo'"
              :src="tile.src || ''"
              fit="cover"
              class="media-fill"
              :preview-src-list="photoUrls(item.media)"
              :initial-index="tile.photoIndex ?? 0"
              preview-teleported
              hide-on-click-modal
            />
            <a
              v-else
              :href="tile.href || undefined"
              target="_blank"
              class="media-fill media-video"
              :style="tile.src ? { backgroundImage: `url(${tile.src})` } : {}"
            >
              <ArtSvgIcon icon="ri:play-circle-fill" class="play-ic" />
            </a>
            <span
              v-if="i === cardMedia(item.media).tiles.length - 1 && cardMedia(item.media).more"
              class="media-more"
              >+{{ cardMedia(item.media).more }}</span
            >
          </div>
        </div>

        <div v-if="item.analysis" class="card-tags">
          <el-tag
            v-if="item.analysis.is_a_share_related"
            type="danger"
            size="small"
            effect="dark"
            round
            >A股相关</el-tag
          >
          <el-tag :type="sentimentType(item.analysis.sentiment)" size="small" effect="plain" round>
            {{ sentimentLabel(item.analysis.sentiment) }}
          </el-tag>
          <el-tag v-if="item.analysis.importance === 'high'" type="warning" size="small" effect="plain" round
            >重要</el-tag
          >
          <el-tag
            v-for="s in (item.analysis.related_sectors || []).slice(0, 3)"
            :key="s"
            size="small"
            effect="plain"
            round
            >{{ s }}</el-tag
          >
        </div>

        <div v-if="item.analysis?.mapping_logic" class="card-mapping">
          <ArtSvgIcon icon="ri:arrow-right-circle-line" class="mr-1" />
          {{ item.analysis.mapping_logic }}
        </div>

        <div class="card-foot">
          <span class="foot-time">{{ formatTime(item.tweet_time) }}</span>
          <span class="foot-metrics">
            <span><ArtSvgIcon icon="ri:heart-line" /> {{ fmtNum(item.like_count) }}</span>
            <span><ArtSvgIcon icon="ri:repeat-line" /> {{ fmtNum(item.retweet_count) }}</span>
            <span><ArtSvgIcon icon="ri:eye-line" /> {{ fmtNum(item.view_count) }}</span>
          </span>
        </div>
      </div>
    </div>

    <!-- 分页 -->
    <div v-if="total > pageSize" class="x-pagination">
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
    <el-drawer v-model="drawerVisible" title="推文详情" size="560px" direction="rtl">
      <template v-if="detailData">
        <div class="detail-section">
          <div class="detail-row">
            <span class="detail-key">作者</span>
            <span>{{ detailData.author_name }} (@{{ detailData.screen_name }})</span>
          </div>
          <div class="detail-row">
            <span class="detail-key">时间</span>
            <span>{{ formatTime(detailData.tweet_time) }}</span>
          </div>
          <div class="detail-row">
            <span class="detail-key">状态</span>
            <el-tag :type="statusTagType(detailData.status)" size="small">{{
              statusLabel(detailData.status)
            }}</el-tag>
          </div>
          <div class="detail-row">
            <span class="detail-key">互动</span>
            <span
              >赞 {{ fmtNum(detailData.like_count) }} · 转 {{ fmtNum(detailData.retweet_count) }} · 评
              {{ fmtNum(detailData.reply_count) }} · 阅 {{ fmtNum(detailData.view_count) }}</span
            >
          </div>
          <div v-if="detailData.url" class="detail-row">
            <span class="detail-key">原文</span>
            <a :href="detailData.url" target="_blank" class="link">在 X 打开</a>
          </div>
          <div v-if="detailData.error_msg" class="detail-row">
            <span class="detail-key">错误</span>
            <span class="text-danger">{{ detailData.error_msg }}</span>
          </div>
        </div>

        <div v-if="detailData.content" class="detail-section">
          <div class="detail-label">推文正文</div>
          <div class="detail-text">{{ detailData.content }}</div>
        </div>

        <div v-if="hasMedia(detailData.media)" class="detail-section">
          <div class="detail-label">图片 / 视频</div>
          <div class="detail-media">
            <el-image
              v-for="(img, i) in photoUrls(detailData.media)"
              :key="'dp' + i"
              :src="img"
              fit="cover"
              class="detail-thumb"
              :preview-src-list="photoUrls(detailData.media)"
              :initial-index="i"
              preview-teleported
              hide-on-click-modal
            />
            <template v-for="(v, i) in videoList(detailData.media)" :key="'dv' + i">
              <video
                v-if="v.url"
                class="detail-video"
                :src="v.url"
                :poster="v.thumb || undefined"
                controls
                preload="metadata"
              />
              <a
                v-else
                :href="v.thumb || undefined"
                target="_blank"
                class="detail-thumb media-video"
                :style="v.thumb ? { backgroundImage: `url(${v.thumb})` } : {}"
              >
                <ArtSvgIcon icon="ri:play-circle-fill" class="play-ic" />
              </a>
            </template>
          </div>
        </div>

        <div v-if="detailData.analysis" class="detail-section">
          <div class="detail-label">AI 分析（美股→A股映射）</div>
          <div class="analysis-grid">
            <div class="analysis-item">
              <span class="analysis-key">摘要</span>
              <span>{{ detailData.analysis.summary }}</span>
            </div>
            <div class="analysis-item">
              <span class="analysis-key">A股相关</span>
              <el-tag :type="detailData.analysis.is_a_share_related ? 'danger' : 'info'" size="small">
                {{ detailData.analysis.is_a_share_related ? '相关' : '不相关' }}
              </el-tag>
            </div>
            <div class="analysis-item">
              <span class="analysis-key">情绪</span>
              <el-tag :type="sentimentType(detailData.analysis.sentiment)" size="small">
                {{ sentimentLabel(detailData.analysis.sentiment) }} ({{
                  detailData.analysis.sentiment_score?.toFixed(2)
                }})
              </el-tag>
            </div>
            <div v-if="detailData.analysis.mapping_logic" class="analysis-item">
              <span class="analysis-key">映射逻辑</span>
              <span class="text-warning">{{ detailData.analysis.mapping_logic }}</span>
            </div>
            <div v-if="detailData.analysis.related_sectors?.length" class="analysis-item">
              <span class="analysis-key">关联板块</span>
              <div class="flex flex-wrap gap-1">
                <el-tag
                  v-for="t in detailData.analysis.related_sectors"
                  :key="t"
                  size="small"
                  type="warning"
                  effect="plain"
                  >{{ t }}</el-tag
                >
              </div>
            </div>
            <div v-if="detailData.analysis.related_stocks?.length" class="analysis-item">
              <span class="analysis-key">关联个股</span>
              <div class="flex flex-wrap gap-1">
                <el-tag
                  v-for="t in detailData.analysis.related_stocks"
                  :key="t"
                  size="small"
                  type="success"
                  effect="plain"
                  >{{ t }}</el-tag
                >
              </div>
            </div>
            <div v-if="detailData.analysis.keywords?.length" class="analysis-item">
              <span class="analysis-key">关键词</span>
              <div class="flex flex-wrap gap-1">
                <el-tag v-for="kw in detailData.analysis.keywords" :key="kw" size="small" effect="plain">{{
                  kw
                }}</el-tag>
              </div>
            </div>
            <div class="analysis-item">
              <span class="analysis-key">置信度</span>
              <span>{{ (detailData.analysis.confidence ?? 0).toFixed(2) }}</span>
            </div>
          </div>
        </div>
      </template>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
  import { ref, computed, onMounted } from 'vue'
  import { RefreshRight } from '@element-plus/icons-vue'
  import { ElMessage, ElMessageBox } from 'element-plus'
  import {
    fetchXWatchUsers,
    addXWatchUser,
    toggleXWatchUser,
    removeXWatchUser,
    syncXUser,
    syncXAll,
    fetchXPosts,
    fetchXPost,
    reanalyzeXPost,
    deleteXPost,
    type XWatchUser,
    type XPostItem,
    type XPostDetail,
    type XMedia
  } from '@/api/news'

  defineOptions({ name: 'XPosts' })

  const users = ref<XWatchUser[]>([])
  const newScreenName = ref('')
  const adding = ref(false)
  const scanning = ref(false)

  const loading = ref(false)
  const keyword = ref('')
  const statusFilter = ref('')
  const userFilter = ref('')
  const page = ref(1)
  const pageSize = 18
  const total = ref(0)
  const list = ref<XPostItem[]>([])

  const drawerVisible = ref(false)
  const detailData = ref<XPostDetail | null>(null)

  // screen_name -> 头像 URL（来自关注博主信息）
  const avatarMap = computed(() => {
    const m: Record<string, string> = {}
    users.value.forEach((u) => {
      if (u.avatar_url) m[u.screen_name] = u.avatar_url
    })
    return m
  })
  function avatarOf(screenName: string) {
    return avatarMap.value[(screenName || '').replace(/^@/, '')] || ''
  }

  // 媒体（图片/视频）辅助
  function hasMedia(m: XMedia | null | undefined) {
    return !!m && ((m.images?.length || 0) + (m.videos?.length || 0)) > 0
  }
  function photoUrls(m: XMedia | null | undefined): string[] {
    return m?.images || []
  }
  function videoList(m: XMedia | null | undefined) {
    return m?.videos || []
  }

  // 卡片媒体折叠：最多展示 4 格，多余用 +N 覆盖在最后一格
  const CARD_MEDIA_MAX = 4
  interface MediaTile {
    type: 'photo' | 'video'
    src: string | null
    href?: string | null
    photoIndex?: number
  }
  function cardMedia(m: XMedia | null | undefined): { tiles: MediaTile[]; more: number } {
    const photos = m?.images || []
    const videos = m?.videos || []
    const all: MediaTile[] = [
      ...photos.map((u, i) => ({ type: 'photo' as const, src: u, photoIndex: i })),
      ...videos.map((v) => ({ type: 'video' as const, src: v.thumb, href: v.url || v.thumb }))
    ]
    return { tiles: all.slice(0, CARD_MEDIA_MAX), more: Math.max(0, all.length - CARD_MEDIA_MAX) }
  }

  async function loadUsers() {
    try {
      users.value = ((await fetchXWatchUsers()) as any) || []
    } catch {
      users.value = []
    }
  }

  async function loadList() {
    loading.value = true
    try {
      const res = (await fetchXPosts({
        page: page.value,
        page_size: pageSize,
        screen_name: userFilter.value || undefined,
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

  async function handleAddUser() {
    const name = newScreenName.value.trim().replace(/^@/, '')
    if (!name) return ElMessage.warning('请输入 X 用户名')
    adding.value = true
    try {
      await addXWatchUser({ screen_name: name })
      ElMessage.success('添加成功，可点击拉取')
      newScreenName.value = ''
      await loadUsers()
    } catch {
      ElMessage.error('添加失败')
    } finally {
      adding.value = false
    }
  }

  async function handleToggleUser(id: number) {
    try {
      await toggleXWatchUser(id)
      await loadUsers()
    } catch {
      ElMessage.error('操作失败')
    }
  }

  async function handleRemoveUser(u: XWatchUser) {
    try {
      await ElMessageBox.confirm(`确定移除博主 @${u.screen_name}？`, '提示', { type: 'warning' })
    } catch {
      return
    }
    try {
      await removeXWatchUser(u.id)
      ElMessage.success('已移除')
      await loadUsers()
    } catch {
      ElMessage.error('移除失败')
    }
  }

  async function handleSyncUser(id: number) {
    try {
      await syncXUser(id)
      ElMessage.success('已提交拉取，稍候刷新查看')
      setTimeout(() => {
        loadUsers()
        reload()
      }, 3000)
    } catch {
      ElMessage.error('拉取失败')
    }
  }

  async function handleScanAll() {
    scanning.value = true
    try {
      await syncXAll()
      ElMessage.success('已提交全量拉取，后台处理中')
      setTimeout(() => {
        loadUsers()
        reload()
      }, 3500)
    } catch {
      ElMessage.error('拉取失败')
    } finally {
      scanning.value = false
    }
  }

  async function openDetail(item: XPostItem) {
    drawerVisible.value = true
    detailData.value = null
    try {
      detailData.value = (await fetchXPost(item.id)) as any
    } catch {
      ElMessage.error('获取详情失败')
    }
  }

  async function handleReanalyze(id: number) {
    try {
      await reanalyzeXPost(id)
      ElMessage.success('已重新提交分析')
      setTimeout(loadList, 2500)
    } catch {
      ElMessage.error('操作失败')
    }
  }

  async function handleDelete(id: number) {
    try {
      await ElMessageBox.confirm('确定删除该推文？', '提示', { type: 'warning' })
    } catch {
      return
    }
    try {
      await deleteXPost(id)
      ElMessage.success('已删除')
      loadList()
    } catch {
      ElMessage.error('删除失败')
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
  function fmtNum(n: number | null) {
    if (n == null) return '0'
    if (n >= 10000) return (n / 10000).toFixed(1) + 'w'
    if (n >= 1000) return (n / 1000).toFixed(1) + 'k'
    return String(n)
  }
  function formatTime(t: string | null) {
    if (!t) return '-'
    return new Date(t).toLocaleString('zh-CN', { hour12: false })
  }

  onMounted(() => {
    loadUsers()
    loadList()
  })
</script>

<style scoped>
  .x-page {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  /* 博主管理面板 */
  .watch-panel {
    padding: 14px 16px;
    border: 1px solid var(--el-border-color-lighter);
    border-radius: 10px;
    background: var(--el-bg-color);
  }
  .watch-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 12px;
    margin-bottom: 12px;
  }
  .watch-title {
    font-size: 15px;
    font-weight: 600;
  }
  .watch-ops {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .add-input {
    width: 220px;
  }
  .watch-list {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
  }
  .watch-chip {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 6px 10px;
    border: 1px solid var(--el-border-color-lighter);
    border-radius: 8px;
    background: var(--el-fill-color-light);
  }
  .watch-chip.off {
    opacity: 0.5;
  }
  .watch-info {
    display: flex;
    flex-direction: column;
    line-height: 1.2;
  }
  .watch-name {
    font-size: 13px;
    font-weight: 600;
  }
  .watch-nick {
    font-size: 11px;
    color: var(--el-text-color-secondary);
  }
  .watch-btns {
    display: flex;
    align-items: center;
  }

  .x-toolbar {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .user-select {
    width: 180px;
  }
  .search-input {
    width: 220px;
  }
  .status-select {
    width: 130px;
  }

  .x-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
    gap: 16px;
    min-height: 200px;
  }
  .x-empty {
    grid-column: 1 / -1;
  }

  .x-card {
    position: relative;
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 14px 16px;
    border: 1px solid var(--el-border-color-lighter);
    border-radius: 10px;
    background: var(--el-bg-color);
    cursor: pointer;
    transition:
      box-shadow 0.2s,
      transform 0.2s;
  }
  .x-card:hover {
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
  .author {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 13px;
    min-width: 0;
  }
  .author-avatar {
    flex-shrink: 0;
    background: var(--el-fill-color);
    color: var(--el-text-color-secondary);
  }
  .author-name {
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .author-handle {
    color: var(--el-text-color-secondary);
    font-size: 12px;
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

  .card-content {
    font-size: 14px;
    line-height: 1.6;
    color: var(--el-text-color-primary);
    display: -webkit-box;
    -webkit-line-clamp: 4;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }
  .card-media {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(72px, 1fr));
    gap: 6px;
  }
  .media-thumb {
    position: relative;
    width: 100%;
    height: 72px;
    border-radius: 8px;
    overflow: hidden;
    cursor: pointer;
    background-color: var(--el-fill-color-light);
  }
  .media-fill {
    display: block;
    width: 100%;
    height: 100%;
  }
  .media-video {
    display: flex;
    align-items: center;
    justify-content: center;
    background-size: cover;
    background-position: center;
  }
  .media-video .play-ic {
    font-size: 26px;
    color: #fff;
    filter: drop-shadow(0 1px 3px rgba(0, 0, 0, 0.6));
  }
  .media-more {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    background: rgba(0, 0, 0, 0.55);
    color: #fff;
    font-size: 16px;
    font-weight: 600;
    pointer-events: none;
  }

  .card-tags {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .card-mapping {
    font-size: 12px;
    color: var(--el-color-warning);
    line-height: 1.5;
  }
  .card-foot {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
  .foot-metrics {
    display: flex;
    gap: 12px;
  }
  .foot-metrics span {
    display: inline-flex;
    align-items: center;
    gap: 3px;
  }

  .card-actions {
    display: flex;
    align-items: center;
    opacity: 0;
    transition: opacity 0.2s;
  }
  .x-card:hover .card-actions {
    opacity: 1;
  }
  .card-actions :deep(.el-button) {
    padding: 2px;
    height: auto;
    margin-left: 0;
  }
  .card-actions :deep(.el-button + .el-button) {
    margin-left: 2px;
  }

  .x-pagination {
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
    font-size: 14px;
    line-height: 1.7;
    color: var(--el-text-color-regular);
    white-space: pre-wrap;
  }
  .detail-media {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
    gap: 8px;
  }
  .detail-thumb {
    width: 100%;
    height: 120px;
    border-radius: 8px;
    overflow: hidden;
    cursor: pointer;
    background-color: var(--el-fill-color-light);
  }
  .detail-video {
    grid-column: 1 / -1;
    width: 100%;
    max-height: 360px;
    border-radius: 8px;
    background: #000;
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
  .link {
    color: var(--el-color-primary);
  }
  .text-danger {
    color: var(--el-color-danger);
  }
  .text-warning {
    color: var(--el-color-warning);
  }
</style>
