<template>
  <div class="ds-page">
    <!-- 总览 -->
    <div class="ds-stats">
      <div class="stat-card">
        <div class="stat-label">数据源总数</div>
        <div class="stat-value">{{ overview?.total ?? '-' }}</div>
      </div>
      <div class="stat-card st-ok">
        <div class="stat-label">正常</div>
        <div class="stat-value">{{ overview?.status_counts?.ok ?? 0 }}</div>
      </div>
      <div class="stat-card st-degraded">
        <div class="stat-label">降级</div>
        <div class="stat-value">{{ overview?.status_counts?.degraded ?? 0 }}</div>
      </div>
      <div class="stat-card st-failed">
        <div class="stat-label">失败</div>
        <div class="stat-value">{{ overview?.status_counts?.failed ?? 0 }}</div>
      </div>
      <div class="stat-card st-nokey">
        <div class="stat-label">未配置 / 停用</div>
        <div class="stat-value">
          {{ (overview?.status_counts?.no_key ?? 0) + (overview?.status_counts?.disabled ?? 0) }}
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-label">缓存命中率</div>
        <div class="stat-value">{{ overview?.cache?.hit_rate ?? 0 }}<span class="unit">%</span></div>
        <div class="stat-sub">
          合并 {{ overview?.cache?.merged ?? 0 }} · 上游 {{ overview?.cache?.upstream ?? 0 }}
        </div>
      </div>
    </div>

    <!-- 调用趋势 -->
    <DsTrendChart ref="trendRef" />

    <!-- 工具栏 -->
    <div class="ds-toolbar">
      <el-radio-group v-model="categoryFilter" @change="() => loadList()">
        <el-radio-button label="">全部</el-radio-button>
        <el-radio-button v-for="c in categories" :key="c.value" :label="c.value">
          {{ c.label }}({{ c.count }})
        </el-radio-button>
      </el-radio-group>
      <div class="toolbar-right">
        <el-button :loading="loading" @click="loadAll">
          <ArtSvgIcon icon="ri:refresh-line" class="mr-1" />重新探活
        </el-button>
        <el-button @click="handleSweep">
          <ArtSvgIcon icon="ri:brush-line" class="mr-1" />清理过期缓存
        </el-button>
      </div>
    </div>

    <!-- 数据源卡片 -->
    <div v-loading="loading" class="ds-grid">
      <div v-if="!loading && list.length === 0" class="ds-empty">
        <el-empty description="暂无数据源" />
      </div>

      <div v-for="item in list" :key="item.id" class="ds-card" :class="{ 'is-disabled': !item.enabled }">
        <div class="card-head">
          <div class="head-left">
            <span class="dot" :class="'dot-' + (item.health?.status || 'unknown')"></span>
            <span class="ds-name">{{ item.name }}</span>
          </div>
          <div class="head-right">
            <el-switch
              :model-value="item.enabled"
              size="small"
              :loading="toggling === item.id"
              inline-prompt
              active-text="开"
              inactive-text="停"
              @change="(val: any) => handleToggleEnabled(item, Boolean(val))"
            />
            <el-tag size="small" effect="plain" round>{{ item.category_label }}</el-tag>
          </div>
        </div>

        <div class="ds-provider">
          <ArtSvgIcon icon="ri:cloud-line" />
          <span>{{ item.provider }}</span>
        </div>

        <div class="ds-desc">{{ item.description }}</div>

        <!-- 健康状态 -->
        <div class="ds-health" :class="'hl-' + (item.health?.status || 'unknown')">
          <div class="health-row">
            <el-tag :type="statusTagType(item.health?.status)" size="small" effect="dark">
              {{ item.health?.status_label || '未探活' }}
            </el-tag>
            <span v-if="item.health?.latency_ms != null" class="latency">
              {{ item.health.latency_ms }}ms
            </span>
            <el-tag v-if="item.needs_key && !item.key_configured" type="info" size="small">
              缺密钥
            </el-tag>
          </div>
          <div v-if="item.health?.message" class="health-msg">{{ item.health.message }}</div>
          <div v-if="item.health?.upstream_time" class="health-upstream">
            <ArtSvgIcon icon="ri:time-line" />
            上游数据时间：<b>{{ item.health.upstream_time }}</b>
          </div>
        </div>

        <!-- 附加指标 -->
        <div v-if="extraPairs(item).length" class="ds-extra">
          <span v-for="[k, v] in extraPairs(item)" :key="k" class="extra-chip">
            {{ k }}: <b>{{ v }}</b>
          </span>
        </div>

        <!-- 元信息 -->
        <div class="ds-meta">
          <span class="meta-ttl">
            TTL {{ fmtTtl(item.effective_ttl ?? item.default_ttl) }}
            <span v-if="item.effective_ttl !== item.default_ttl" class="ttl-custom">(已自定义)</span>
          </span>
          <el-popover placement="top" :width="250" trigger="click" @show="openTtlEditor(item)">
            <template #reference>
              <span class="meta-link">调 TTL</span>
            </template>
            <div class="ttl-editor">
              <div class="ttl-presets">
                <el-button size="small" @click="applyTtl(item, 0)">不缓存</el-button>
                <el-button size="small" @click="applyTtl(item, 10)">10s</el-button>
                <el-button size="small" @click="applyTtl(item, 300)">5m</el-button>
                <el-button size="small" @click="applyTtl(item, 3600)">1h</el-button>
              </div>
              <div class="ttl-input-row">
                <el-input-number v-model="ttlDraft" :min="0" :max="604800" size="small" />
                <el-button type="primary" size="small" :loading="savingTtl === item.id" @click="applyTtl(item, ttlDraft)">
                  保存
                </el-button>
              </div>
              <el-button link size="small" @click="resetTtl(item)">恢复默认 ({{ fmtTtl(item.default_ttl) }})</el-button>
            </div>
          </el-popover>
          <el-popover
            v-if="item.endpoints.length"
            placement="top"
            :width="320"
            trigger="hover"
          >
            <template #reference>
              <span class="meta-link">端点 {{ item.endpoints.length }}</span>
            </template>
            <div class="pop-list">
              <div v-for="e in item.endpoints" :key="e" class="pop-item">{{ e }}</div>
            </div>
          </el-popover>
          <el-popover
            v-if="item.consumers.length"
            placement="top"
            :width="260"
            trigger="hover"
          >
            <template #reference>
              <span class="meta-link">影响 {{ item.consumers.length }} 处</span>
            </template>
            <div class="pop-list">
              <div v-for="c in item.consumers" :key="c" class="pop-item">{{ c }}</div>
            </div>
          </el-popover>
        </div>

        <!-- 操作 -->
        <div class="ds-actions">
          <el-button text size="small" :loading="probing === item.id" @click="handleProbe(item)">
            <ArtSvgIcon icon="ri:pulse-line" class="mr-1" />探活
          </el-button>
          <el-button text size="small" @click="handleRefresh(item)">
            <ArtSvgIcon icon="ri:delete-back-2-line" class="mr-1" />清缓存
          </el-button>
          <el-button
            v-if="item.supports_preview"
            text
            size="small"
            :disabled="!item.enabled"
            :loading="previewing === item.id"
            @click="handlePreview(item)"
          >
            <ArtSvgIcon icon="ri:table-line" class="mr-1" />预览
          </el-button>
          <el-button v-if="item.doc_url" text size="small" @click="openDoc(item.doc_url)">
            <ArtSvgIcon icon="ri:book-2-line" class="mr-1" />文档
          </el-button>
        </div>
      </div>
    </div>

    <!-- 实时取数预览（不同数据源结构不同，按 id 分支渲染） -->
    <el-drawer v-model="previewOpen" :title="previewTitle" size="560px">
      <div v-if="previewFallback" class="preview-fallback">
        <ArtSvgIcon icon="ri:alert-line" />
        主源不可用，已自动回退：{{ previewFallback }}
      </div>

      <!-- 实时行情 -->
      <template v-if="previewKind === 'quote'">
        <el-table :data="previewRows" size="small" border stripe>
          <el-table-column prop="name" label="名称" min-width="96" />
          <el-table-column prop="code" label="代码" width="84" />
          <el-table-column prop="price" label="最新" width="88" align="right" />
          <el-table-column label="涨跌" width="84" align="right">
            <template #default="{ row }">
              <span :class="changeClass(row)">{{ changeText(row) }}</span>
            </template>
          </el-table-column>
        </el-table>
        <div v-if="previewRows.length" class="preview-meta">
          快照时间：{{ previewRows[0].snapshot_time || '-' }} · 生效源：{{ previewSource }}
        </div>
      </template>

      <!-- 沪深港通资金流向 -->
      <template v-else-if="previewKind === 'hsgt'">
        <div class="flow-cards">
          <div class="flow-card">
            <div class="flow-label">北向合计</div>
            <div class="flow-value">{{ fmtNum(hsgt?.latest?.north_money) }}</div>
          </div>
          <div class="flow-card">
            <div class="flow-label">南向合计</div>
            <div class="flow-value">{{ fmtNum(hsgt?.latest?.south_money) }}</div>
          </div>
          <div class="flow-card">
            <div class="flow-label">沪股通</div>
            <div class="flow-value">{{ fmtNum(hsgt?.latest?.hgt) }}</div>
          </div>
          <div class="flow-card">
            <div class="flow-label">深股通</div>
            <div class="flow-value">{{ fmtNum(hsgt?.latest?.sgt) }}</div>
          </div>
        </div>
        <div class="preview-meta">
          交易日：{{ hsgt?.trade_date }} · 单位：{{ hsgt?.unit }}（Tushare 原始口径）
        </div>

        <div class="preview-subtitle">沪深股通十大成交股</div>
        <el-table :data="hsgt?.top10 || []" size="small" border stripe max-height="420">
          <el-table-column prop="rank" label="#" width="46" align="center" />
          <el-table-column prop="name" label="名称" min-width="96" />
          <el-table-column prop="close" label="收盘" width="80" align="right" />
          <el-table-column label="涨跌" width="72" align="right">
            <template #default="{ row }">
              <span :class="row.change >= 0 ? 'up' : 'down'">{{ row.change ?? '-' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="成交额(亿)" width="96" align="right">
            <template #default="{ row }">
              {{ row.amount != null ? (row.amount / 1e8).toFixed(2) : '-' }}
            </template>
          </el-table-column>
        </el-table>
      </template>

      <el-empty v-else description="暂无可展示的预览数据" />
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
  import { ref, onMounted } from 'vue'
  import { ElMessage } from 'element-plus'
  import {
    fetchDataSources,
    fetchDataSourceOverview,
    patchDataSource,
    probeDataSource,
    refreshDataSource,
    sweepDataSourceCache,
    previewDataSource,
    type DataSourceItem,
    type DsCategory,
    type DsOverview,
    type DsHealthStatus,
    type DsQuoteRow,
    type DsHsgtPreview
  } from '@/api/datasource'
  import DsTrendChart from './DsTrendChart.vue'

  defineOptions({ name: 'DataSources' })

  const loading = ref(false)
  const probing = ref('')
  const toggling = ref('')
  const savingTtl = ref('')
  const ttlDraft = ref(60)
  const list = ref<DataSourceItem[]>([])
  const categories = ref<DsCategory[]>([])
  const categoryFilter = ref('')
  const overview = ref<DsOverview | null>(null)
  const trendRef = ref<InstanceType<typeof DsTrendChart> | null>(null)

  const previewing = ref('')
  const previewOpen = ref(false)
  const previewTitle = ref('')
  const previewRows = ref<DsQuoteRow[]>([])
  const previewSource = ref('')
  const previewFallback = ref<string | null>(null)
  const previewKind = ref<'quote' | 'hsgt' | 'none'>('none')
  const hsgt = ref<DsHsgtPreview | null>(null)

  type TagType = 'success' | 'warning' | 'danger' | 'info' | 'primary'

  function statusTagType(s?: DsHealthStatus): TagType {
    const map: Record<string, TagType> = {
      ok: 'success',
      degraded: 'warning',
      failed: 'danger',
      no_key: 'info',
      disabled: 'info',
      unknown: 'info'
    }
    return map[s || 'unknown'] || 'info'
  }

  function openTtlEditor(item: DataSourceItem) {
    ttlDraft.value = item.effective_ttl ?? item.default_ttl
  }

  async function handleToggleEnabled(item: DataSourceItem, enabled: boolean) {
    toggling.value = item.id
    try {
      const res: any = await patchDataSource(item.id, { enabled })
      Object.assign(item, {
        enabled: res.enabled,
        effective_ttl: res.effective_ttl,
        health: res.health
      })
      ElMessage.success(`${item.name} 已${enabled ? '启用' : '停用'}`)
      await loadOverview()
    } catch {
      ElMessage.error('更新状态失败')
    } finally {
      toggling.value = ''
    }
  }

  async function applyTtl(item: DataSourceItem, ttl: number) {
    savingTtl.value = item.id
    try {
      const res: any = await patchDataSource(item.id, { ttl: Math.max(0, Math.round(ttl)) })
      Object.assign(item, {
        effective_ttl: res.effective_ttl,
        health: res.health
      })
      ttlDraft.value = res.effective_ttl
      ElMessage.success(`${item.name} TTL 已更新为 ${fmtTtl(res.effective_ttl)}`)
      await loadOverview()
    } catch {
      ElMessage.error('更新 TTL 失败')
    } finally {
      savingTtl.value = ''
    }
  }

  async function resetTtl(item: DataSourceItem) {
    savingTtl.value = item.id
    try {
      const res: any = await patchDataSource(item.id, { reset_ttl: true })
      Object.assign(item, {
        effective_ttl: res.effective_ttl,
        health: res.health
      })
      ttlDraft.value = res.effective_ttl
      ElMessage.success(`${item.name} 已恢复默认 TTL`)
      await loadOverview()
    } catch {
      ElMessage.error('恢复默认失败')
    } finally {
      savingTtl.value = ''
    }
  }

  function fmtTtl(sec: number) {
    if (!sec) return '不缓存'
    if (sec < 60) return `${sec}s`
    if (sec < 3600) return `${Math.round(sec / 60)}min`
    return `${Math.round(sec / 3600)}h`
  }

  /** extra 字段名较技术化，这里做中文映射并过滤空值 */
  const EXTRA_LABELS: Record<string, string> = {
    latest_trade_date: '最新交易日',
    stock_count: '股票数',
    item_count: '条目数',
    post_count: '推文数',
    active_watch_users: '启用博主',
    last_scan_at: '最后扫描',
    northbound_rows: '北向记录',
    institution_rows: '机构记录',
    latest_holding_period: '最新报告期',
    video_count: '视频数',
    failed_count: '失败数',
    age_days: '滞后天数',
    provider: '供应商',
    model: '模型'
  }

  function extraPairs(item: DataSourceItem): [string, any][] {
    const extra = item.health?.extra || {}
    const out: [string, any][] = []
    for (const [k, label] of Object.entries(EXTRA_LABELS)) {
      const v = extra[k]
      if (v === undefined || v === null || v === '') continue
      out.push([label, v])
    }
    return out
  }

  async function loadList(withHealth = true) {
    // 首次进入先用 with_health=false 秒开列表，再异步补全健康探活，避免阻塞首屏 4+ 秒
    loading.value = true
    try {
      const fastRes: any = await fetchDataSources({
        category: categoryFilter.value || undefined,
        with_health: false
      })
      list.value = fastRes?.items || []
      if (fastRes?.categories?.length) categories.value = fastRes.categories
    } catch {
      list.value = []
    } finally {
      loading.value = false
    }

    if (!withHealth) return
    try {
      const healthRes: any = await fetchDataSources({
        category: categoryFilter.value || undefined,
        with_health: true
      })
      if (Array.isArray(healthRes?.items)) {
        list.value = healthRes.items
      }
      if (healthRes?.categories?.length) categories.value = healthRes.categories
    } catch {
      // 保留基础列表，探活可手动重试
    }
  }

  async function loadOverview() {
    try {
      overview.value = (await fetchDataSourceOverview()) as any
    } catch {
      overview.value = null
    }
  }

  async function loadAll() {
    await Promise.all([loadList(), loadOverview()])
  }

  async function handleProbe(item: DataSourceItem) {
    probing.value = item.id
    try {
      // 探活也会产生上游调用，顺便刷新趋势图
      const res: any = await probeDataSource(item.id)
      item.health = {
        status: res.status,
        status_label: res.status_label,
        latency_ms: res.latency_ms,
        message: res.message,
        upstream_time: res.upstream_time,
        extra: res.extra || {}
      }
      item.key_configured = res.key_configured
      ElMessage.success(`${item.name}：${res.status_label}`)
      trendRef.value?.load()
    } catch {
      ElMessage.error('探活失败')
    } finally {
      probing.value = ''
    }
  }

  async function handleRefresh(item: DataSourceItem) {
    try {
      const res: any = await refreshDataSource(item.id)
      ElMessage.success(`已清除 ${res.invalidated ?? 0} 个缓存键`)
      await loadOverview()
    } catch {
      ElMessage.error('操作失败')
    }
  }

  async function handleSweep() {
    try {
      const res: any = await sweepDataSourceCache()
      ElMessage.success(`已清理 ${res.removed ?? 0} 个过期条目`)
      await loadOverview()
    } catch {
      ElMessage.error('操作失败')
    }
  }

  async function handlePreview(item: DataSourceItem) {
    previewing.value = item.id
    try {
      const res: any = await previewDataSource(item.id)
      const payload = res?.data || {}
      previewRows.value = []
      hsgt.value = null
      previewFallback.value = payload.fallback_reason || null

      if (Array.isArray(payload.rows)) {
        previewKind.value = 'quote'
        previewRows.value = payload.rows
        previewSource.value = payload.source || '-'
      } else if (payload.latest || payload.top10) {
        previewKind.value = 'hsgt'
        hsgt.value = payload as DsHsgtPreview
      } else {
        previewKind.value = 'none'
      }

      previewTitle.value = `${item.name} — 实时取数`
      previewOpen.value = true
      trendRef.value?.load()
    } catch {
      ElMessage.error('取数失败')
    } finally {
      previewing.value = ''
    }
  }

  function fmtNum(v: number | null | undefined) {
    if (v == null) return '-'
    return v.toLocaleString('zh-CN', { maximumFractionDigits: 2 })
  }

  function changeText(row: DsQuoteRow) {
    if (row.price == null || !row.prev_close) return '-'
    const pct = ((row.price - row.prev_close) / row.prev_close) * 100
    return `${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%`
  }

  function changeClass(row: DsQuoteRow) {
    if (row.price == null || !row.prev_close) return ''
    return row.price >= row.prev_close ? 'up' : 'down'
  }

  function openDoc(url: string) {
    window.open(url, '_blank')
  }

  onMounted(loadAll)
</script>

<style lang="scss" scoped>
  .ds-page {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  /* 总览 */
  .ds-stats {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 12px;
  }
  .stat-card {
    padding: 14px 16px;
    background: var(--el-bg-color);
    border: 1px solid var(--el-border-color-lighter);
    border-radius: 10px;
  }
  .stat-label {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
  .stat-value {
    margin-top: 4px;
    font-size: 24px;
    font-weight: 600;
    line-height: 1.2;
  }
  .stat-value .unit {
    margin-left: 2px;
    font-size: 13px;
    font-weight: 400;
    color: var(--el-text-color-secondary);
  }
  .stat-sub {
    margin-top: 2px;
    font-size: 11px;
    color: var(--el-text-color-secondary);
  }
  .st-ok .stat-value {
    color: var(--el-color-success);
  }
  .st-degraded .stat-value {
    color: var(--el-color-warning);
  }
  .st-failed .stat-value {
    color: var(--el-color-danger);
  }
  .st-nokey .stat-value {
    color: var(--el-text-color-secondary);
  }

  /* 工具栏 */
  .ds-toolbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 10px;
  }
  .toolbar-right {
    display: flex;
    gap: 8px;
  }

  /* 卡片 */
  .ds-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(330px, 1fr));
    gap: 14px;
    align-items: stretch;
    min-height: 200px;
  }
  .ds-empty {
    grid-column: 1 / -1;
  }
  .ds-card {
    display: flex;
    flex-direction: column;
    height: 100%;
    gap: 10px;
    padding: 16px;
    background: var(--el-bg-color);
    border: 1px solid var(--el-border-color-lighter);
    border-radius: 12px;
    transition: box-shadow 0.2s;
  }
  .ds-card:hover {
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.08);
  }

  .card-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .head-left {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }
  .ds-name {
    font-size: 15px;
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex-shrink: 0;
    background: var(--el-text-color-disabled);
  }
  .dot-ok {
    background: var(--el-color-success);
    box-shadow: 0 0 0 3px rgba(103, 194, 58, 0.18);
  }
  .dot-degraded {
    background: var(--el-color-warning);
    box-shadow: 0 0 0 3px rgba(230, 162, 60, 0.18);
  }
  .dot-failed {
    background: var(--el-color-danger);
    box-shadow: 0 0 0 3px rgba(245, 108, 108, 0.18);
  }

  .ds-provider {
    display: flex;
    align-items: center;
    gap: 5px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
  .ds-desc {
    font-size: 13px;
    line-height: 1.55;
    color: var(--el-text-color-regular);
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  /* 健康块 */
  .ds-health {
    padding: 10px;
    border-radius: 8px;
    background: var(--el-fill-color-lighter);
    border-left: 3px solid var(--el-border-color);
  }
  .hl-ok {
    border-left-color: var(--el-color-success);
  }
  .hl-degraded {
    border-left-color: var(--el-color-warning);
  }
  .hl-failed {
    border-left-color: var(--el-color-danger);
  }
  .health-row {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .latency {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
  .health-msg {
    margin-top: 6px;
    font-size: 12px;
    line-height: 1.5;
    color: var(--el-text-color-regular);
  }
  .health-upstream {
    display: flex;
    align-items: center;
    gap: 4px;
    margin-top: 6px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }

  /* 附加指标 */
  .ds-extra {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .extra-chip {
    padding: 2px 8px;
    font-size: 11px;
    color: var(--el-text-color-secondary);
    background: var(--el-fill-color);
    border-radius: 10px;
    white-space: nowrap;
  }

  .ds-meta {
    margin-top: auto;
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
  .meta-link {
    cursor: pointer;
    border-bottom: 1px dashed var(--el-border-color);
  }
  .pop-list {
    max-height: 240px;
    overflow-y: auto;
  }
  .pop-item {
    padding: 3px 0;
    font-size: 12px;
    word-break: break-all;
    color: var(--el-text-color-regular);
  }

  .ds-card.is-disabled {
    opacity: 0.72;
  }
  .head-right {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-shrink: 0;
  }
  .ttl-custom {
    color: var(--el-color-primary);
  }
  .ttl-editor {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .ttl-presets {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
  }
  .ttl-input-row {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .dot-disabled {
    background: var(--el-text-color-placeholder);
  }
  .ds-actions {
    display: flex;
    gap: 4px;
    padding-top: 4px;
    margin-top: auto;
    border-top: 1px solid var(--el-border-color-lighter);
  }

  /* 预览抽屉 */
  .preview-fallback {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 8px 10px;
    margin-bottom: 12px;
    font-size: 12px;
    color: var(--el-color-warning);
    background: var(--el-color-warning-light-9);
    border-radius: 6px;
  }
  .preview-meta {
    margin-top: 10px;
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
  .preview-subtitle {
    margin: 16px 0 8px;
    font-size: 13px;
    font-weight: 600;
  }
  .flow-cards {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 10px;
  }
  .flow-card {
    padding: 12px 14px;
    background: var(--el-fill-color-lighter);
    border-radius: 8px;
  }
  .flow-label {
    font-size: 12px;
    color: var(--el-text-color-secondary);
  }
  .flow-value {
    margin-top: 4px;
    font-size: 18px;
    font-weight: 600;
  }
  .up {
    color: var(--el-color-danger);
  }
  .down {
    color: var(--el-color-success);
  }
</style>
