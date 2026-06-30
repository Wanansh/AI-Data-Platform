import axios from 'axios'
import type { Session, Message, SearchResult, PaginatedResponse } from './types'

const api = axios.create({
  baseURL: '/api',
  timeout: 30000,
})

// 请求拦截器：自动带上 token
api.interceptors.request.use(config => {
  const token = localStorage.getItem('access_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// 响应拦截器：处理 401 退出登录
api.interceptors.response.use(
  response => response,
  error => {
    if (error.response?.status === 401) {
      // Token 过期或无效，清除并派发事件（AuthContext 会监听）
      localStorage.removeItem('access_token')
      localStorage.removeItem('refresh_token')
      window.dispatchEvent(new Event('auth:unauthorized'))
    }
    return Promise.reject(error)
  }
)

// 会话相关
export async function getSessions(params: {
  page?: number
  page_size?: number
  search?: string
  session_type?: 'all' | 'private' | 'chatroom'  // 新参数：会话类型
  exclude_chatroom?: boolean  // 是否排除群聊（默认true）
}): Promise<PaginatedResponse<Session>> {
  const { data } = await api.get('/chats/sessions', { params })
  return data
}

export async function getSession(sessionId: string): Promise<Session> {
  const { data } = await api.get(`/chats/sessions/${encodeURIComponent(sessionId)}`)
  return data
}

// 聊天历史
export async function getChatHistory(
  sessionId: string,
  params: {
    page?: number
    page_size?: number
    before_time?: number
    after_time?: number
    msg_type?: number
  }
): Promise<PaginatedResponse<Message>> {
  const { data } = await api.get(`/chats/history/${encodeURIComponent(sessionId)}`, { params })
  return data
}

// 消息上下文（搜索跳转定位用）
export async function getMessageContext(
  messageId: number,
  contextSize: number = 25
): Promise<{
  target_message_id: number
  session_id: string
  items: Message[]
  total: number
}> {
  const { data } = await api.get(`/chats/context/${messageId}`, {
    params: { context_size: contextSize }
  })
  return data
}

// 搜索相关
export async function searchMessages(params: {
  q: string
  page?: number
  page_size?: number
  session_id?: string
  start_time?: number
  end_time?: number
}): Promise<{
  items: SearchResult[]
  total: number
  query: string
  page: number
  page_size: number
  has_more: boolean
}> {
  const { data } = await api.get('/search/messages', { params })
  return data
}

export async function searchSessions(q: string, limit = 10): Promise<{
  session_id: string
  display_name: string
  is_chatroom: boolean
  message_count: number
}[]> {
  const { data } = await api.get('/search/sessions', { params: { q, limit } })
  return data
}

// 后台管理相关
export interface StagingConversation {
  id: number
  session_id: string
  original_text: string
  cleaned_text: string
  conversation_json: Array<{ role: string; content: string; sender_name?: string; msg_id: number; timestamp: number }>
  auto_question?: string
  auto_answer?: string
  human_question?: string
  human_answer?: string
  auto_category?: string
  human_category?: string
  auto_quality_score?: number
  auto_flags?: Record<string, any>
  human_notes?: string
  status: string
  start_time: number
  end_time: number
  source_message_ids: number[]
  created_at?: string
}

export interface AdminStats {
  raw_chats: {
    total: number
    pending: number
    approved: number
    rejected: number
  }
  sessions: {
    total: number
    processed: number
    unprocessed: number
  }
  staging_conversations: {
    total: number
    pending: number
    approved: number
    rejected: number
  }
}

export async function getAdminStats(): Promise<AdminStats> {
  const { data } = await api.get('/admin/stats')
  return data
}

export async function preprocessSessions(params: {
  session_ids?: string[]
  window_seconds?: number
  limit?: number
  process_all?: boolean
}): Promise<{ total_created: number; results: Array<{ session_id: string; created?: number; error?: string }>; processed: number; total: number; has_more: boolean }> {
  const timeout = params.process_all ? 300000 : 30000
  const { data } = await api.post('/admin/preprocess', params, { timeout })
  return data
}

export async function getStagingConversations(params: {
  status?: string
  session_id?: string
  category?: string
  min_quality?: number
  page?: number
  page_size?: number
}): Promise<{ total: number; page: number; page_size: number; items: StagingConversation[] }> {
  const { data } = await api.get('/admin/staging/list', { params })
  return data
}

export async function getStagingDetail(stagingId: number): Promise<{
  staging: StagingConversation
  original_messages: Array<{
    id: number
    sender_name?: string
    content: string
    clean_content?: string
    timestamp: number
    msg_type: number
    is_sender: boolean
    status: string
    auto_category?: string
  }>
}> {
  const { data } = await api.get(`/admin/staging/${stagingId}`)
  return data
}

export async function updateStaging(stagingId: number, params: {
  cleaned_text?: string
  human_question?: string
  human_answer?: string
  human_category?: string
  human_notes?: string
}): Promise<{ success: boolean; message: string }> {
  const { data } = await api.put(`/admin/staging/${stagingId}`, params)
  return data
}

export async function approveStaging(stagingId: number, category?: string): Promise<{ success: boolean; message: string }> {
  const { data } = await api.post(`/admin/staging/${stagingId}/approve`, null, { params: { category } })
  return data
}

export async function rejectStaging(stagingId: number, notes?: string): Promise<{ success: boolean; message: string }> {
  const { data } = await api.post(`/admin/staging/${stagingId}/reject`, null, { params: { notes } })
  return data
}

export async function batchActionStaging(params: {
  staging_ids: number[]
  action: 'approve' | 'reject' | 'delete'
  category?: string
  notes?: string
}): Promise<{ success: boolean; updated: number; deleted: number }> {
  const { data } = await api.post('/admin/staging/batch', params)
  return data
}

export async function mergeMessages(messageIds: number[]): Promise<{ success: boolean; staging_id: number; message: string }> {
  const { data } = await api.post('/admin/messages/merge', { message_ids: messageIds })
  return data
}

export async function bulkFilter(params: {
  keyword: string
  action: 'reject' | 'approve'
  session_ids?: string[]
}): Promise<{ success: boolean; updated: number; keyword: string }> {
  const { data } = await api.post('/admin/bulk-filter', params)
  return data
}

export async function publishStaging(stagingId: number): Promise<{ success: boolean; message: string }> {
  const { data } = await api.post(`/admin/staging/${stagingId}/publish`)
  return data
}

export async function cleanOldData(): Promise<{ success: boolean; deleted_old_time: number; deleted_chatroom: number; total_deleted: number; message: string }> {
  const { data } = await api.post('/admin/clean-old-data')
  return data
}

// 已标注数据导出相关
export async function previewLabeledExport(config: {
  format?: string
  include_system_prompt?: boolean
  categories?: string[]
}, limit: number = 10): Promise<{
  preview: any[]
  statistics: {
    total: number
    previewed?: number
    by_category?: Record<string, number>
    message?: string
  }
  config: any
}> {
  const { data } = await api.post('/export/labeled/preview', config, {
    params: { limit }
  })
  return data
}

export async function exportLabeledDataset(config: {
  format?: string
  include_system_prompt?: boolean
  categories?: string[]
}): Promise<Blob> {
  const response = await api.post('/export/labeled/dataset', config, {
    responseType: 'blob'
  })
  return response.data
}


// ==================== 数据采集（Ingest） ====================

export interface IngestedDocumentData {
  id: number
  filename: string
  source_type: string
  status: string
  chunk_count: number
  file_size: number
  error_message: string | null
  created_at: string | null
  updated_at: string | null
}

export interface IngestedDocumentDetail extends IngestedDocumentData {
  file_hash: string
  parsed_content: string | null
  cleaned_content: string | null
  parsed_metadata: Record<string, any> | null
  parsed_char_count: number
  cleaned_char_count: number
}

export interface IngestDocumentChunk {
  id: number
  content: string
  chunk_index: number
  char_count: number
  created_at: string | null
}

export interface IngestDocumentChunksResponse {
  total: number
  page: number
  page_size: number
  items: IngestDocumentChunk[]
}

export interface IngestStats {
  total_documents: number
  done_documents: number
  failed_documents: number
  processing_documents: number
  total_chunks: number
  document_chunks_in_db: number
  last_updated: string | null
  watch_dir: string
  watcher_enabled: boolean
  scheduler_enabled: boolean
  scan_interval_minutes: number
}

export async function getIngestStats(): Promise<IngestStats> {
  const { data } = await api.get('/ingest/stats')
  return data
}

export async function getIngestDocuments(params?: {
  page?: number
  page_size?: number
  status?: string
}): Promise<{ total: number; page: number; page_size: number; items: IngestedDocumentData[] }> {
  const { data } = await api.get('/ingest/list', { params })
  return data
}

export async function uploadIngestFile(file: File): Promise<{ message: string; filename: string; status: string }> {
  const formData = new FormData()
  formData.append('file', file)
  const { data } = await api.post('/ingest/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 120000,
  })
  return data
}

export async function triggerIngestScan(incremental: boolean = true): Promise<{ message: string }> {
  const { data } = await api.post('/ingest/scan', null, { params: { incremental } })
  return data
}

export async function triggerIngestRebuild(): Promise<{ message: string }> {
  const { data } = await api.post('/ingest/rebuild')
  return data
}

export async function deleteIngestDocument(docId: number): Promise<{ message: string }> {
  const { data } = await api.delete(`/ingest/${docId}`)
  return data
}

export async function getIngestDocumentDetail(docId: number): Promise<IngestedDocumentDetail> {
  const { data } = await api.get(`/ingest/${docId}`)
  return data
}

export async function getIngestDocumentChunks(
  docId: number,
  params?: { page?: number; page_size?: number }
): Promise<IngestDocumentChunksResponse> {
  const { data } = await api.get(`/ingest/${docId}/chunks`, { params })
  return data
}

export default api


// ==================== 提示词管理（Prompt） ====================

export interface PromptVersion {
  id: number
  version_name: string
  category: string
  prompt_content: string
  description?: string
  changelog?: string
  status: string
  is_active: boolean
  created_by?: string
  created_at: string
  updated_at?: string
}

export async function listPrompts(params?: { category?: string; status?: string }): Promise<PromptVersion[]> {
  const { data } = await api.get('/prompts', { params })
  return data
}

export async function createPrompt(payload: {
  version_name: string; category?: string; prompt_content: string;
  description?: string; changelog?: string; auto_activate?: boolean;
}): Promise<PromptVersion> {
  const { data } = await api.post('/prompts', payload)
  return data
}

export async function getPrompt(promptId: number): Promise<PromptVersion> {
  const { data } = await api.get(`/prompts/${promptId}`)
  return data
}

export async function updatePrompt(promptId: number, payload: {
  prompt_content?: string; description?: string; changelog?: string;
}): Promise<PromptVersion> {
  const { data } = await api.put(`/prompts/${promptId}`, payload)
  return data
}

export async function activatePrompt(promptId: number): Promise<PromptVersion> {
  const { data } = await api.post(`/prompts/${promptId}/activate`)
  return data
}

export async function archivePrompt(promptId: number): Promise<PromptVersion> {
  const { data } = await api.post(`/prompts/${promptId}/archive`)
  return data
}

export async function getActivePrompts(): Promise<Record<string, string>> {
  const { data } = await api.get('/prompts/active')
  return data
}

export async function getPromptCategories(): Promise<string[]> {
  const { data } = await api.get('/prompts/categories')
  return data
}

export async function comparePrompts(id1: number, id2: number): Promise<{ p1: PromptVersion; p2: PromptVersion; diff: string; same: boolean }> {
  const { data } = await api.post('/prompts/compare', { id1, id2 })
  return data
}


// ==================== 评测集管理（Eval） ====================

// --- 知识库版本 ---

export interface KBVersion {
  id: number
  version_name: string
  description?: string
  snapshot_type: string
  chunk_count: number
  build_config?: Record<string, any>
  status: string
  is_production: boolean
  qdrant_collection?: string
  created_by?: string
  created_at: string
  ready_at?: string
}

export async function listKBVersions(params?: { status?: string }): Promise<KBVersion[]> {
  const { data } = await api.get('/eval/kb-versions', { params })
  return data
}

export async function createKBVersion(payload: {
  version_name: string
  description?: string
  build_config?: Record<string, any>
}): Promise<KBVersion> {
  const { data } = await api.post('/eval/kb-versions', payload)
  return data
}

export async function archiveKBVersion(versionId: number): Promise<KBVersion> {
  const { data } = await api.post(`/eval/kb-versions/${versionId}/archive`)
  return data
}

export async function promoteKBVersion(versionId: number): Promise<KBVersion> {
  const { data } = await api.post(`/eval/kb-versions/${versionId}/promote`)
  return data
}

export async function getKBVersionStats(versionId: number): Promise<Record<string, any>> {
  const { data } = await api.get(`/eval/kb-versions/${versionId}/stats`)
  return data
}

// --- 评测任务 ---

export interface EvalTaskDetail {
  id: number
  task_name: string
  project_id: number
  project_name?: string
  project_code?: string
  dataset_version_id: number
  dataset_version?: string
  dataset_title?: string
  knowledge_version_id: number
  knowledge_version_name?: string
  knowledge_qdrant_collection?: string
  eval_config?: Record<string, any>
  sample_size?: number
  status: string
  progress: number
  total_cases: number
  completed_cases: number
  started_at?: string
  completed_at?: string
  error_message?: string
  created_by?: string
  created_at: string
}

export async function listEvalTasks(params?: { project_id?: number; status?: string }): Promise<EvalTaskDetail[]> {
  const { data } = await api.get('/eval/tasks', { params })
  return data
}

export async function createEvalTask(payload: {
  task_name: string
  project_id: number
  dataset_version_id: number
  knowledge_version_id: number
  eval_config?: Record<string, any>
  sample_size?: number
}): Promise<any> {
  const { data } = await api.post('/eval/tasks', payload)
  return data
}

export async function getEvalTask(taskId: number): Promise<EvalTaskDetail> {
  const { data } = await api.get(`/eval/tasks/${taskId}`)
  return data
}

export async function getEvalTaskData(taskId: number): Promise<Record<string, any>> {
  const { data } = await api.get(`/eval/tasks/${taskId}/data`)
  return data
}

export async function startEvalTask(taskId: number): Promise<any> {
  const { data } = await api.post(`/eval/tasks/${taskId}/start`)
  return data
}

export async function cancelEvalTask(taskId: number): Promise<any> {
  const { data } = await api.post(`/eval/tasks/${taskId}/cancel`)
  return data
}

export async function deleteEvalTask(taskId: number): Promise<{ message: string }> {
  const { data } = await api.delete(`/eval/tasks/${taskId}`)
  return data
}

// --- 评测结果 ---

export interface EvalResultItem {
  id: number
  task_id: number
  case_id: number
  faithfulness?: number
  answer_relevancy?: number
  context_relevancy?: number
  context_precision?: number
  answer_correctness?: number
  answer_similarity?: number
  retrieved_chunks?: string[]
  generated_answer?: string
  latency_ms?: number
  error_message?: string
  // Badcase fields
  root_cause?: string
  is_false_positive?: boolean
  reviewer_notes?: string
  fix_suggestion?: string
  reviewed_by?: string
  reviewed_at?: string
  // case relation (joined by backend)
  question?: string
  category?: string
  created_at: string
}

export async function listEvalResults(taskId: number, params?: { category?: string }): Promise<EvalResultItem[]> {
  const { data } = await api.get(`/eval/tasks/${taskId}/results`, { params })
  return data
}

export async function writeEvalResult(taskId: number, payload: Record<string, any>): Promise<EvalResultItem> {
  const { data } = await api.post(`/eval/tasks/${taskId}/results`, payload)
  return data
}

export async function batchWriteEvalResults(taskId: number, results: Record<string, any>[]): Promise<{ written: number; errors: any[] }> {
  const { data } = await api.post(`/eval/tasks/${taskId}/results/batch`, { results })
  return data
}

export async function getEvalProgress(taskId: number): Promise<{
  task_id: number; status: string; progress: number; total_cases: number; completed_cases: number; failed_cases: number
}> {
  const { data } = await api.get(`/eval/tasks/${taskId}/progress`)
  return data
}

// --- 评测报告 ---

export interface EvalReportData {
  id: number
  task_id: number
  task_name?: string
  metrics: Record<string, number | null>
  avg_latency_ms?: number
  total_cases: number
  success_cases: number
  failed_cases: number
  score_distribution?: Record<string, Record<string, number>>
  category_scores?: Record<string, Record<string, number | null>>
  improvement_data?: any
  baseline_task_id?: number
  created_at?: string
}

export async function getEvalReport(taskId: number): Promise<EvalReportData> {
  const { data } = await api.get(`/eval/reports/${taskId}`)
  return data
}

export async function compareEvalReports(taskIds: number[]): Promise<Record<string, any>> {
  const { data } = await api.post('/eval/reports/compare', { task_ids: taskIds })
  return data
}

export async function getEvalTrend(params: { project_id: number; metric?: string }): Promise<{
  project_id: number; project_name: string; metric?: string; trend: any[]
}> {
  const { data } = await api.get('/eval/reports/trend', { params })
  return data
}

export async function regenerateEvalReport(taskId: number): Promise<EvalReportData> {
  const { data } = await api.post(`/eval/reports/${taskId}/regenerate`)
  return data
}

// --- Badcase 分析 ---

export interface BadcaseDetail {
  id: number
  task_id: number
  case_id: number
  question?: string
  ground_truth?: string
  expected_chunks?: string[]
  category?: string
  scores: Record<string, number | null>
  avg_score: number
  metrics_below_threshold: number
  retrieved_chunks?: string[]
  generated_answer?: string
  latency_ms?: number
  error_message?: string
  root_cause?: string
  is_false_positive: boolean
  reviewer_notes?: string
  fix_suggestion?: string
  reviewed_by?: string
  reviewed_at?: string
  created_at?: string
}

export interface BadcaseStats {
  total_badcases: number
  reviewed_count: number
  unreviewed_count: number
  review_progress: number
  false_positive_count: number
  root_cause_distribution: Record<string, number>
  threshold: number
  root_cause_options: { value: string; label: string }[]
}

export async function listBadcases(
  taskId: number,
  params?: { threshold?: number; min_metrics?: number; root_cause?: string; reviewed?: boolean }
): Promise<BadcaseDetail[]> {
  const { data } = await api.get(`/eval/tasks/${taskId}/badcases`, { params })
  return data
}

export async function getBadcaseStats(taskId: number, threshold?: number): Promise<BadcaseStats> {
  const { data } = await api.get(`/eval/tasks/${taskId}/badcases/stats`, { params: { threshold } })
  return data
}

export async function reviewBadcase(
  resultId: number,
  payload: { root_cause?: string; is_false_positive?: boolean; reviewer_notes?: string; fix_suggestion?: string }
): Promise<BadcaseDetail> {
  const { data } = await api.post(`/eval/results/${resultId}/review`, payload)
  return data
}

export async function batchReviewBadcases(payload: { result_ids: number[]; root_cause?: string }): Promise<{ updated: number }> {
  const { data } = await api.post('/eval/results/batch-review', payload)
  return data
}

export async function promoteBadcases(payload: { result_ids: number[]; target_version_id: number }): Promise<{ promoted: number; errors: any[] }> {
  const { data } = await api.post('/eval/results/promote', payload)
  return data
}
