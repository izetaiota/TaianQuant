import request from '@/utils/http'

// ── Types ─────────────────────────────────────────────────
export interface DouyinVideoItem {
  id: number
  video_id: string
  url: string
  title: string | null
  desc: string | null
  author: string | null
  author_id: string | null
  cover_url: string | null
  duration: number | null
  play_count: number | null
  like_count: number | null
  comment_count: number | null
  share_count: number | null
  publish_time: string | null
  status: 'pending' | 'fetching' | 'transcribing' | 'analyzing' | 'done' | 'failed'
  source: 'manual' | 'extension' | 'auto_scan'
  has_transcript: boolean
  analysis: VideoAnalysis | null
  created_at: string | null
}

export interface VideoAnalysis {
  summary: string
  keywords: string[]
  sentiment: 'positive' | 'negative' | 'neutral'
  sentiment_score: number
  finance_related: boolean
  finance_topics: string[]
  investment_signal: string
  risk_level: 'high' | 'medium' | 'low'
}

export interface DouyinVideoDetail extends DouyinVideoItem {
  share_url: string | null
  transcript: string | null
  error_msg: string | null
  updated_at: string | null
}

export interface VideoListResult {
  total: number
  page: number
  page_size: number
  items: DouyinVideoItem[]
}

export interface WatchUser {
  id: number
  user_id: string
  nickname: string | null
  homepage_url: string | null
  is_active: boolean
  last_scan_at: string | null
}

// ── API ───────────────────────────────────────────────────

export function submitVideo(url: string, source = 'manual') {
  return request.post<{ id: number; video_id: string; status: string; duplicate: boolean }>({
    url: '/api/v1/news/submit',
    data: { url, source }
  })
}

export function fetchVideoList(params: {
  page?: number
  page_size?: number
  status?: string
  keyword?: string
}) {
  return request.get<VideoListResult>({
    url: '/api/v1/news/videos',
    params
  })
}

export function fetchVideoDetail(id: number) {
  return request.get<DouyinVideoDetail>({
    url: `/api/v1/news/videos/${id}`
  })
}

export function reanalyzeVideo(id: number) {
  return request.post<{ id: number; status: string }>({
    url: `/api/v1/news/videos/${id}/reanalyze`
  })
}

export function deleteVideo(id: number) {
  return request.del<null>({
    url: `/api/v1/news/videos/${id}`
  })
}

export function fetchWatchUsers() {
  return request.get<WatchUser[]>({
    url: '/api/v1/news/watch-users'
  })
}

export function addWatchUser(data: { user_id: string; nickname?: string; homepage_url?: string }) {
  return request.post<null>({
    url: '/api/v1/news/watch-users',
    data
  })
}

export function removeWatchUser(id: number) {
  return request.del<null>({
    url: `/api/v1/news/watch-users/${id}`
  })
}

// ── 新闻联播 (CCTV News) ───────────────────────────────────

export interface CctvAnalysis {
  summary: string
  keywords: string[]
  category: string
  sentiment: 'positive' | 'negative' | 'neutral'
  sentiment_score: number
  market_related: boolean
  related_industries: string[]
  related_concepts: string[]
  policy_signal: string
  importance: 'high' | 'medium' | 'low'
}

export interface CctvNewsItem {
  id: number
  news_date: string
  seq: number
  title: string | null
  content: string | null
  source: string
  analysis: CctvAnalysis | null
  status: 'pending' | 'analyzing' | 'done' | 'failed'
  created_at: string | null
}

export interface CctvNewsDetail extends CctvNewsItem {
  error_msg: string | null
  updated_at: string | null
}

export interface CctvListResult {
  total: number
  page: number
  page_size: number
  items: CctvNewsItem[]
}

export interface CctvDateSummary {
  news_date: string
  count: number
  analyzed: number
}

export function syncCctv(date?: string, provider?: string) {
  return request.post<{ date: string; status: string }>({
    url: '/api/v1/news/cctv/sync',
    data: { date, provider }
  })
}

export function backfillCctv(start: string, end: string, analyze = true) {
  return request.post<{ start: string; end: string; status: string }>({
    url: '/api/v1/news/cctv/backfill',
    data: { start, end, analyze }
  })
}

export function fetchCctvDates(limit = 30) {
  return request.get<CctvDateSummary[]>({
    url: '/api/v1/news/cctv/dates',
    params: { limit }
  })
}

export function fetchCctvList(
  params: {
    page?: number
    page_size?: number
    news_date?: string
    status?: string
    keyword?: string
  },
  showErrorMessage = true
) {
  return request.get<CctvListResult>({
    url: '/api/v1/news/cctv',
    params,
    showErrorMessage
  })
}

export function fetchCctvItem(id: number) {
  return request.get<CctvNewsDetail>({
    url: `/api/v1/news/cctv/items/${id}`
  })
}

export function reanalyzeCctvItem(id: number, provider?: string) {
  return request.post<{ id: number; status: string }>({
    url: `/api/v1/news/cctv/items/${id}/reanalyze`,
    params: provider ? { provider } : undefined
  })
}

export function deleteCctvDay(newsDate: string) {
  return request.del<null>({
    url: `/api/v1/news/cctv/${newsDate}`
  })
}

// ── X（推特）动态 ─────────────────────────────────────────

export interface XAnalysis {
  summary: string
  is_a_share_related: boolean
  related_sectors: string[]
  related_stocks: string[]
  mapping_logic: string
  sentiment: 'positive' | 'negative' | 'neutral'
  sentiment_score: number
  keywords: string[]
  importance: 'high' | 'medium' | 'low'
  confidence: number
}

export interface XWatchUser {
  id: number
  screen_name: string
  user_id: string | null
  display_name: string | null
  avatar_url: string | null
  is_active: boolean
  last_tweet_id: string | null
  last_scan_at: string | null
}

export interface XMediaVideo {
  thumb: string | null
  url: string | null
}

export interface XMedia {
  images: string[]
  videos: XMediaVideo[]
}

export interface XPostItem {
  id: number
  tweet_id: string
  screen_name: string
  author_name: string | null
  content: string | null
  lang: string | null
  media: XMedia | null
  url: string | null
  like_count: number | null
  retweet_count: number | null
  reply_count: number | null
  view_count: number | null
  tweet_time: string | null
  analysis: XAnalysis | null
  status: 'pending' | 'analyzing' | 'done' | 'failed'
  source: string
  created_at: string | null
}

export interface XPostDetail extends XPostItem {
  error_msg: string | null
  updated_at: string | null
}

export interface XPostListResult {
  total: number
  page: number
  page_size: number
  items: XPostItem[]
}

export function fetchXWatchUsers() {
  return request.get<XWatchUser[]>({
    url: '/api/v1/news/x/watch-users'
  })
}

export function addXWatchUser(data: { screen_name: string; display_name?: string }) {
  return request.post<null>({
    url: '/api/v1/news/x/watch-users',
    data
  })
}

export function toggleXWatchUser(id: number) {
  return request.request<{ id: number; is_active: boolean }>({
    url: `/api/v1/news/x/watch-users/${id}`,
    method: 'PATCH'
  })
}

export function removeXWatchUser(id: number) {
  return request.del<null>({
    url: `/api/v1/news/x/watch-users/${id}`
  })
}

export function syncXUser(id: number, provider?: string) {
  return request.post<{ screen_name: string; status: string }>({
    url: `/api/v1/news/x/watch-users/${id}/sync`,
    params: provider ? { provider } : undefined
  })
}

export function syncXAll(provider?: string) {
  return request.post<{ status: string }>({
    url: '/api/v1/news/x/sync-all',
    params: provider ? { provider } : undefined
  })
}

export function fetchXPosts(params: {
  page?: number
  page_size?: number
  screen_name?: string
  status?: string
  keyword?: string
}) {
  return request.get<XPostListResult>({
    url: '/api/v1/news/x/posts',
    params
  })
}

export function fetchXPost(id: number) {
  return request.get<XPostDetail>({
    url: `/api/v1/news/x/posts/${id}`
  })
}

export function reanalyzeXPost(id: number, provider?: string) {
  return request.post<{ id: number; status: string }>({
    url: `/api/v1/news/x/posts/${id}/reanalyze`,
    params: provider ? { provider } : undefined
  })
}

export function deleteXPost(id: number) {
  return request.del<null>({
    url: `/api/v1/news/x/posts/${id}`
  })
}
