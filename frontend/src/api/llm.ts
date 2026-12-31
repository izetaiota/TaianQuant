import request from '@/utils/http'

export interface ProviderConfig {
  apiKey: string
  model: string
  baseUrl: string
  name?: string
  vendor?: string
  isCustom?: boolean
  supportsTools?: boolean
  supportsVision?: boolean
  thinkingMode?: boolean
  customProtocol?: boolean
  maxInputTokens?: number | null
  maxTokens?: number | null
}

export interface ConfiguredLlmProvider {
  id: string
  name: string
  vendor: string
  model: string
  baseUrl: string
  isActive: boolean
  isCustom: boolean
  supportsTools: boolean
  supportsVision: boolean
  thinkingMode: boolean
  customProtocol: boolean
  maxInputTokens?: number | null
  maxTokens?: number | null
}

export interface CustomModelPayload {
  id?: string
  name?: string
  vendor?: string
  baseUrl: string
  apiKey: string
  model: string
  supportsTools?: boolean
  supportsVision?: boolean
  thinkingMode?: boolean
  customProtocol?: boolean
  maxInputTokens?: number | null
  maxTokens?: number | null
  setActive?: boolean
}

export interface LlmGlobalParams {
  temperature: number
  maxTokens: number
  systemPrompt: string
}

export interface LlmConfig {
  active: string
  configs: Record<string, ProviderConfig>
  globalParams: LlmGlobalParams
  roleModels?: Record<string, string>
}

export interface LlmChatResult {
  content?: string
  reasoning?: string | null
  provider?: string
  model?: string
  sessionId?: number
  success?: boolean
  message?: string
}

export interface LlmChatMessageItem {
  id: number | string
  role: 'user' | 'assistant' | 'system'
  message: string
  provider?: string
  model?: string
  createdAt?: string
}

export interface LlmChatSessionItem {
  id: number
  title: string
  provider?: string
  model?: string
  messageCount?: number
  updatedAt?: string
  createdAt?: string
}

export interface LlmChatSessionDetail extends LlmChatSessionItem {
  messages: LlmChatMessageItem[]
  success?: boolean
  message?: string
}

export function fetchLlmConfig() {
  return request.get<LlmConfig>({
    url: '/api/config/llm',
    showErrorMessage: false,
  })
}

export function saveLlmConfig(data: LlmConfig) {
  return request.put<{ ok: boolean }>({
    url: '/api/config/llm',
    data,
  })
}

export function testLlmConfig(data: {
  provider: string
  apiKey?: string
  baseUrl?: string
  model?: string
  verifyChat?: boolean
}) {
  return request.post<{ success: boolean; message: string; latencyMs?: number }>({
    url: '/api/config/llm/test',
    data,
    showErrorMessage: false,
  })
}

export function fetchAvailableModels(data: {
  provider: string
  apiKey?: string
  baseUrl?: string
}) {
  return request.post<{ success: boolean; models: string[]; message: string }>({
    url: '/api/config/llm/fetch-models',
    data,
    showErrorMessage: false,
  })
}

export function fetchConfiguredLlmProviders() {
  return request.get<ConfiguredLlmProvider[]>({
    url: '/api/config/llm/providers',
    showErrorMessage: false,
  })
}

export function upsertCustomModel(data: CustomModelPayload) {
  return request.post<ConfiguredLlmProvider>({
    url: '/api/config/llm/custom-models',
    data,
  })
}

export function deleteCustomModel(providerId: string) {
  return request.del<{ deleted: string; active: string }>({
    url: `/api/config/llm/custom-models/${encodeURIComponent(providerId)}`,
  })
}

export function sendLlmChat(data: {
  message: string
  provider?: string
  session_id?: number
  context_ts_code?: string
}) {
  return request.post<LlmChatResult>({
    url: '/api/config/llm/chat',
    data,
    showErrorMessage: false,
  })
}

export function deleteChatSession(sessionId: number) {
  return request.del<{ deleted: number }>({
    url: `/api/config/llm/chat/sessions/${sessionId}`,
    showErrorMessage: false,
  })
}

export function fetchChatSessions() {
  return request.get<LlmChatSessionItem[]>({
    url: '/api/config/llm/chat/sessions',
    showErrorMessage: false,
  })
}

export function createChatSession(data?: { title?: string }) {
  return request.post<LlmChatSessionItem>({
    url: '/api/config/llm/chat/sessions',
    data,
    showErrorMessage: false,
  })
}

export function fetchChatSessionDetail(sessionId: number) {
  return request.get<LlmChatSessionDetail>({
    url: `/api/config/llm/chat/sessions/${sessionId}`,
    showErrorMessage: false,
  })
}
