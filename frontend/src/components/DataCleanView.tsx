import { useState, useEffect, useCallback } from 'react'
import { Upload, MessageSquare, ChevronLeft, ChevronRight, RefreshCw, Loader2, Tag, Sparkles, Edit3, Trash2, Search, Database } from 'lucide-react'
import { cn } from '../utils'
import axios from 'axios'
import { useToast } from '../contexts/ToastContext'
import ConfirmDialog from './ConfirmDialog'
import { triggerETLImport, getChatSessions, getChatHistory, getAdminStats, type ChatSession, type RawMessage } from '../api'

// ==================== 类型定义 ====================

interface LabeledItem {
  id: number
  conversation_text: string
  session_id: string
  auto_category: string
  auto_quality_score: number
  human_category: string | null
  human_quality: string | null
  human_notes: string | null
  status: string
  created_at: string
  labeled_at: string | null
}

interface LabelStats {
  raw_messages: number
  labeled_total: number
  by_status: { pending: number; approved: number; rejected: number }
  by_category: Record<string, number>
}

const CATEGORIES = [
  { id: 'sales', name: '业务沟通', color: 'bg-yellow-500' },
  { id: 'course', name: '业务咨询', color: 'bg-blue-500' },
  { id: 'objection', name: '问题处理', color: 'bg-red-500' },
  { id: 'closing', name: '转化闭环', color: 'bg-green-500' },
  { id: 'followup', name: '客户服务', color: 'bg-purple-500' },
  { id: 'qa', name: '问答', color: 'bg-cyan-500' },
  { id: 'junk', name: '垃圾数据', color: 'bg-gray-500' },
]

const STATUS_LABELS: Record<string, { name: string; color: string }> = {
  pending: { name: '待审核', color: 'text-yellow-400' },
  approved: { name: '已通过', color: 'text-green-400' },
  rejected: { name: '已拒绝', color: 'text-red-400' },
  modified: { name: '已修改', color: 'text-blue-400' },
}

type CleanTab = 'import' | 'review'

// ==================== 主组件 ====================

export default function DataCleanView() {
  const { showSuccess, showError } = useToast()
  const [tab, setTab] = useState<CleanTab>('import')

  return (
    <div className="flex-1 flex flex-col h-full overflow-hidden bg-dark-950">
      {/* Header */}
      <div className="flex-shrink-0 px-6 py-3 border-b border-dark-700 flex items-center gap-3">
        <div className="w-9 h-9 rounded-lg bg-gradient-to-br from-orange-500 to-pink-600 flex items-center justify-center">
          <Upload size={18} className="text-white" />
        </div>
        <div>
          <h1 className="text-lg font-bold text-white">数据清洗</h1>
          <p className="text-[10px] text-gray-500">ETL 导入 · 会话浏览 · 审核标注</p>
        </div>
        <div className="ml-auto flex items-center gap-1">
          {([
            { key: 'import' as const, label: '数据导入', icon: Upload },
            { key: 'review' as const, label: '数据审核', icon: Tag },
          ]).map(t => (
            <button
              key={t.key}
              onClick={() => setTab(t.key)}
              className={cn(
                'px-3 py-1.5 text-xs rounded-lg flex items-center gap-1.5 transition-colors',
                tab === t.key
                  ? 'bg-accent-primary/15 text-accent-primary'
                  : 'text-gray-400 hover:text-white hover:bg-dark-800'
              )}
            >
              <t.icon size={12} /> {t.label}
            </button>
          ))}
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-hidden">
        {tab === 'import' ? <ImportTab /> : <ReviewTab />}
      </div>
    </div>
  )
}

// ==================== Tab 1: 数据导入 ====================

function ImportTab() {
  const { showSuccess, showError } = useToast()
  const [etlLoading, setEtlLoading] = useState(false)
  const [clearExisting, setClearExisting] = useState(false)
  const [etlResult, setEtlResult] = useState<any>(null)

  // 会话列表
  const [sessions, setSessions] = useState<ChatSession[]>([])
  const [sessionsLoading, setSessionsLoading] = useState(false)
  const [sessionsPage, setSessionsPage] = useState(1)
  const [sessionsTotal, setSessionsTotal] = useState(0)
  const [sessionSearch, setSessionSearch] = useState('')
  const [searchInput, setSearchInput] = useState('')
  const PAGE_SIZE = 15

  // 消息预览
  const [selectedSession, setSelectedSession] = useState<ChatSession | null>(null)
  const [messages, setMessages] = useState<RawMessage[]>([])
  const [messagesLoading, setMessagesLoading] = useState(false)
  const [msgPage, setMsgPage] = useState(1)
  const [msgTotal, setMsgTotal] = useState(0)

  // 清洗
  const [cleaning, setCleaning] = useState(false)
  const [cleanResult, setCleanResult] = useState<{ created: number; errors: string[] } | null>(null)

  // 统计
  const [adminStats, setAdminStats] = useState<any>(null)

  const [confirmDialog, setConfirmDialog] = useState<{
    isOpen: boolean; title: string; message: string; onConfirm: () => void
  }>({ isOpen: false, title: '', message: '', onConfirm: () => {} })

  // 加载统计
  const loadStats = useCallback(async () => {
    try {
      const s = await getAdminStats()
      setAdminStats(s)
    } catch { /* ignore */ }
  }, [])

  // 加载会话列表
  const loadSessions = useCallback(async () => {
    setSessionsLoading(true)
    try {
      const res = await getChatSessions({ page: sessionsPage, page_size: PAGE_SIZE, search: sessionSearch })
      setSessions(res.items)
      setSessionsTotal(res.total)
    } catch (e: any) {
      showError('加载会话失败: ' + (e.response?.data?.detail || e.message))
    } finally {
      setSessionsLoading(false)
    }
  }, [sessionsPage, sessionSearch, showError])

  // 加载消息
  const loadMessages = useCallback(async (sessionId: string, page: number) => {
    setMessagesLoading(true)
    try {
      const res = await getChatHistory(sessionId, { page, page_size: 30 })
      setMessages(res.messages)
      setMsgTotal(res.total)
    } catch (e: any) {
      showError('加载消息失败: ' + (e.response?.data?.detail || e.message))
    } finally {
      setMessagesLoading(false)
    }
  }, [showError])

  useEffect(() => { loadStats() }, [loadStats])
  useEffect(() => { loadSessions() }, [loadSessions])

  // 选择会话
  const handleSelectSession = (s: ChatSession) => {
    setSelectedSession(s)
    setMsgPage(1)
    loadMessages(s.session_id, 1)
    setCleanResult(null)
  }

  // ETL 导入
  const handleETL = async () => {
    setEtlLoading(true)
    setEtlResult(null)
    try {
      const res = await triggerETLImport(clearExisting)
      setEtlResult(res.stats)
      showSuccess(res.message || 'ETL 导入完成')
      loadStats()
      loadSessions()
    } catch (e: any) {
      showError('ETL 导入失败: ' + (e.response?.data?.detail || e.message))
    } finally {
      setEtlLoading(false)
    }
  }

  // 触发清洗
  const handleClean = async (sessionIds?: string[]) => {
    setCleaning(true)
    setCleanResult(null)
    try {
      const payload: any = { time_window_seconds: 300, max_turns: 20, min_quality: 'low', limit: 500 }
      if (sessionIds && sessionIds.length > 0) {
        payload.session_ids = sessionIds
      }
      const res = await axios.post('/api/labeling/clean', payload)
      setCleanResult({ created: res.data.created, errors: res.data.errors || [] })
      showSuccess(`清洗完成！新增 ${res.data.created} 条待标注数据`)
    } catch (e: any) {
      showError('清洗失败: ' + (e.response?.data?.detail || e.message))
    } finally {
      setCleaning(false)
    }
  }

  const formatTime = (ts: number | null) => {
    if (!ts) return '-'
    return new Date(ts * 1000).toLocaleString('zh-CN', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
  }

  const msgTypeLabel = (t: number) => {
    const map: Record<number, string> = { 1: '文本', 3: '图片', 34: '语音', 43: '视频', 47: '表情', 49: '链接' }
    return map[t] || `类型${t}`
  }

  return (
    <div className="flex h-full flex-col overflow-hidden">
      {/* 统计卡片 + 操作区 */}
      <div className="flex-shrink-0 px-6 py-4 border-b border-dark-700 space-y-3">
        {/* 统计行 */}
        {adminStats && (
          <div className="grid grid-cols-6 gap-3">
            <StatCard label="总消息数" value={adminStats.raw_chats?.total || 0} color="text-blue-400" />
            <StatCard label="总会话数" value={adminStats.sessions?.total || 0} color="text-cyan-400" />
            <StatCard label="已处理" value={adminStats.sessions?.processed || 0} color="text-green-400" />
            <StatCard label="未处理" value={adminStats.sessions?.unprocessed || 0} color="text-yellow-400" />
            <StatCard label="Staging总数" value={adminStats.staging_conversations?.total || 0} color="text-purple-400" />
            <StatCard label="待审核" value={adminStats.staging_conversations?.pending || 0} color="text-orange-400" />
          </div>
        )}

        {/* 操作按钮行 */}
        <div className="flex items-center gap-3">
          <button
            onClick={() => setConfirmDialog({
              isOpen: true,
              title: '触发 ETL 导入',
              message: clearExisting
                ? '将清除现有数据后重新导入，此操作不可恢复，确定继续？'
                : '将从微信 SQLite 数据库导入聊天记录，确定继续？',
              onConfirm: () => { handleETL(); setConfirmDialog(c => ({ ...c, isOpen: false })) }
            })}
            disabled={etlLoading}
            className="px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm flex items-center gap-2 disabled:opacity-50 transition-colors"
          >
            {etlLoading ? <Loader2 size={14} className="animate-spin" /> : <Database size={14} />}
            {etlLoading ? '导入中...' : 'ETL 导入'}
          </button>

          <label className="flex items-center gap-1.5 text-xs text-gray-400 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={clearExisting}
              onChange={e => setClearExisting(e.target.checked)}
              className="w-3.5 h-3.5 rounded border-dark-500"
            />
            清除旧数据
          </label>

          <div className="w-px h-5 bg-dark-600 mx-1" />

          <button
            onClick={() => handleClean(selectedSession ? [selectedSession.session_id] : undefined)}
            disabled={cleaning}
            className="px-4 py-2 bg-orange-500 hover:bg-orange-600 text-white rounded-lg text-sm flex items-center gap-2 disabled:opacity-50 transition-colors"
          >
            {cleaning ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}
            {cleaning ? '清洗中...' : selectedSession ? '清洗当前会话' : '清洗全部未处理'}
          </button>

          {cleanResult && (
            <span className="text-xs text-green-400">
              ✓ 新增 {cleanResult.created} 条待标注数据
              {cleanResult.errors?.length > 0 && <span className="text-red-400 ml-1">（{cleanResult.errors.length} 个错误）</span>}
            </span>
          )}
        </div>

        {/* ETL 结果 */}
        {etlResult && (
          <div className="p-3 bg-dark-800 rounded-lg border border-dark-600 text-xs text-gray-300 space-y-1">
            <span className="text-green-400 font-medium">✓ ETL 导入完成</span>
            {Object.entries(etlResult).map(([k, v]) => (
              <span key={k} className="ml-4 text-gray-500">{k}: {String(v)}</span>
            ))}
          </div>
        )}
      </div>

      {/* 会话浏览区 */}
      <div className="flex-1 flex overflow-hidden">
        {/* 左侧：会话列表 */}
        <div className="w-80 border-r border-dark-700 flex flex-col">
          {/* 搜索框 */}
          <div className="p-3 border-b border-dark-700">
            <div className="relative">
              <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500" />
              <input
                type="text"
                value={searchInput}
                onChange={e => setSearchInput(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter') { setSessionSearch(searchInput); setSessionsPage(1) } }}
                placeholder="搜索会话..."
                className="w-full pl-9 pr-3 py-2 bg-dark-800 border border-dark-600 rounded-lg text-sm text-white placeholder-gray-500 focus:outline-none focus:border-accent-primary"
              />
            </div>
          </div>

          {/* 列表 */}
          <div className="flex-1 overflow-y-auto">
            {sessionsLoading ? (
              <div className="flex items-center justify-center py-12">
                <Loader2 className="animate-spin text-accent-primary" size={24} />
              </div>
            ) : sessions.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-12 text-gray-500 px-4 text-center">
                <MessageSquare size={40} className="mb-3 opacity-30" />
                <p className="text-sm">暂无聊天数据</p>
                <p className="text-xs mt-1">请先点击「ETL 导入」从微信数据库导入聊天记录</p>
              </div>
            ) : (
              sessions.map(s => (
                <div
                  key={s.id}
                  onClick={() => handleSelectSession(s)}
                  className={cn(
                    'p-3 border-b border-dark-700/50 cursor-pointer hover:bg-dark-800 transition-colors',
                    selectedSession?.id === s.id && 'bg-dark-800 border-l-2 border-l-accent-primary'
                  )}
                >
                  <div className="flex items-center justify-between">
                    <p className="text-sm text-white truncate flex-1">
                      {s.display_name || s.session_id}
                    </p>
                    {s.is_chatroom && (
                      <span className="text-[10px] px-1.5 py-0.5 bg-dark-600 rounded text-gray-400 ml-2 flex-shrink-0">群聊</span>
                    )}
                  </div>
                  <div className="flex items-center justify-between mt-1">
                    <span className="text-xs text-gray-500">{s.message_count} 条消息</span>
                    <span className="text-[10px] text-gray-600">{formatTime(s.last_time)}</span>
                  </div>
                </div>
              ))
            )}
          </div>

          {/* 分页 */}
          <div className="p-3 border-t border-dark-700 flex items-center justify-between text-xs">
            <span className="text-gray-500">共 {sessionsTotal} 个会话</span>
            <div className="flex items-center gap-2">
              <button
                onClick={() => setSessionsPage(p => Math.max(1, p - 1))}
                disabled={sessionsPage === 1}
                className="p-1 hover:bg-dark-700 rounded disabled:opacity-30"
              >
                <ChevronLeft size={14} />
              </button>
              <span className="text-gray-400">{sessionsPage}</span>
              <button
                onClick={() => setSessionsPage(p => p + 1)}
                disabled={sessions.length < PAGE_SIZE}
                className="p-1 hover:bg-dark-700 rounded disabled:opacity-30"
              >
                <ChevronRight size={14} />
              </button>
            </div>
          </div>
        </div>

        {/* 右侧：消息预览 */}
        <div className="flex-1 flex flex-col overflow-hidden bg-dark-900">
          {!selectedSession ? (
            <div className="flex-1 flex items-center justify-center text-gray-500">
              <div className="text-center">
                <MessageSquare size={48} className="mx-auto mb-4 opacity-30" />
                <p>← 选择左侧会话查看消息详情</p>
              </div>
            </div>
          ) : (
            <>
              {/* 会话信息 */}
              <div className="flex-shrink-0 px-6 py-3 border-b border-dark-700 flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-medium text-white">
                    {selectedSession.display_name || selectedSession.session_id}
                  </h3>
                  <p className="text-xs text-gray-500">
                    {selectedSession.message_count} 条消息 · {formatTime(selectedSession.last_time)}
                  </p>
                </div>
                <button
                  onClick={() => handleClean([selectedSession.session_id])}
                  disabled={cleaning}
                  className="px-3 py-1.5 bg-orange-500/20 text-orange-400 hover:bg-orange-500/30 rounded-lg text-xs flex items-center gap-1.5 disabled:opacity-50"
                >
                  {cleaning ? <Loader2 size={12} className="animate-spin" /> : <RefreshCw size={12} />}
                  清洗此会话
                </button>
              </div>

              {/* 消息列表 */}
              <div className="flex-1 overflow-y-auto px-6 py-4">
                {messagesLoading ? (
                  <div className="flex items-center justify-center py-12">
                    <Loader2 className="animate-spin text-accent-primary" size={24} />
                  </div>
                ) : messages.length === 0 ? (
                  <div className="text-center py-12 text-gray-500">暂无消息</div>
                ) : (
                  <div className="space-y-2 max-w-2xl mx-auto">
                    {messages.map(msg => (
                      <div
                        key={msg.id}
                        className={cn(
                          'flex',
                          msg.is_sender ? 'justify-end' : 'justify-start'
                        )}
                      >
                        <div className={cn(
                          'max-w-[75%] px-4 py-2 rounded-2xl text-sm',
                          msg.is_sender
                            ? 'bg-accent-primary text-white rounded-br-md'
                            : 'bg-dark-700 text-gray-200 rounded-bl-md'
                        )}>
                          {!msg.is_sender && msg.sender_name && (
                            <p className="text-[10px] text-gray-400 mb-0.5">{msg.sender_name}</p>
                          )}
                          <p className="whitespace-pre-wrap break-words">{msg.content || msg.clean_content || '(空)'}</p>
                          <div className="flex items-center gap-2 mt-1">
                            <span className="text-[10px] opacity-60">
                              {formatTime(msg.timestamp)}
                            </span>
                            <span className="text-[9px] opacity-40">{msgTypeLabel(msg.msg_type)}</span>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* 消息分页 */}
              <div className="flex-shrink-0 px-6 py-2 border-t border-dark-700 flex items-center justify-between text-xs">
                <span className="text-gray-500">共 {msgTotal} 条消息</span>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => { const p = Math.max(1, msgPage - 1); setMsgPage(p); loadMessages(selectedSession.session_id, p) }}
                    disabled={msgPage === 1}
                    className="p-1 hover:bg-dark-700 rounded disabled:opacity-30"
                  >
                    <ChevronLeft size={14} />
                  </button>
                  <span className="text-gray-400">{msgPage}</span>
                  <button
                    onClick={() => { const p = msgPage + 1; setMsgPage(p); loadMessages(selectedSession.session_id, p) }}
                    disabled={messages.length < 30}
                    className="p-1 hover:bg-dark-700 rounded disabled:opacity-30"
                  >
                    <ChevronRight size={14} />
                  </button>
                </div>
              </div>
            </>
          )}
        </div>
      </div>

      <ConfirmDialog
        isOpen={confirmDialog.isOpen}
        title={confirmDialog.title}
        message={confirmDialog.message}
        variant="danger"
        onConfirm={confirmDialog.onConfirm}
        onCancel={() => setConfirmDialog(c => ({ ...c, isOpen: false }))}
      />
    </div>
  )
}

// ==================== 小工具 ====================

function StatCard({ label, value, color }: { label: string; value: number; color: string }) {
  return (
    <div className="bg-dark-800 rounded-lg p-3 border border-dark-700 text-center">
      <p className={cn('text-lg font-bold', color)}>{value.toLocaleString()}</p>
      <p className="text-[10px] text-gray-500">{label}</p>
    </div>
  )
}

// ==================== Tab 2: 数据审核 ====================

function ReviewTab() {
  const { showSuccess, showError } = useToast()
  const [stats, setStats] = useState<LabelStats | null>(null)
  const [items, setItems] = useState<LabeledItem[]>([])
  const [loading, setLoading] = useState(false)
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set())
  const [currentItem, setCurrentItem] = useState<LabeledItem | null>(null)
  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(0)
  const [statusFilter, setStatusFilter] = useState('pending')
  const [editingText, setEditingText] = useState('')
  const [isEditing, setIsEditing] = useState(false)
  const [confirmDialog, setConfirmDialog] = useState<{
    isOpen: boolean; title: string; message: string; onConfirm: () => void
  }>({ isOpen: false, title: '', message: '', onConfirm: () => {} })

  const loadStats = useCallback(async () => {
    try {
      const res = await axios.get('/api/labeling/stats')
      setStats(res.data)
    } catch { /* ignore */ }
  }, [])

  const loadItems = useCallback(async () => {
    setLoading(true)
    try {
      const res = await axios.get('/api/labeling/list', {
        params: { status: statusFilter, page, page_size: 20 }
      })
      setItems(res.data.items)
      setTotal(res.data.total)
    } catch { /* ignore */ }
    finally { setLoading(false) }
  }, [statusFilter, page])

  useEffect(() => { loadStats(); loadItems() }, [loadStats, loadItems])

  useEffect(() => {
    if (currentItem) setEditingText(currentItem.conversation_text)
  }, [currentItem])

  const handleLabel = async (id: number, category: string) => {
    try {
      await axios.post(`/api/labeling/item/${id}/label`, {
        category, quality: 'medium',
        modified_text: isEditing ? editingText : null
      })
      showSuccess('标注成功')
      loadItems(); loadStats()
      const idx = items.findIndex(i => i.id === id)
      if (idx < items.length - 1) {
        setCurrentItem(items[idx + 1])
        setEditingText(items[idx + 1].conversation_text)
      } else {
        setCurrentItem(null)
      }
      setIsEditing(false)
    } catch (e: any) {
      showError('标注失败: ' + (e.response?.data?.detail || e.message))
    }
  }

  const handleReject = async (id: number) => {
    try {
      await axios.post(`/api/labeling/item/${id}/reject`)
      showSuccess('已拒绝')
      loadItems(); loadStats()
      const idx = items.findIndex(i => i.id === id)
      if (idx < items.length - 1) setCurrentItem(items[idx + 1])
      else setCurrentItem(null)
    } catch (e: any) {
      showError('操作失败: ' + (e.response?.data?.detail || e.message))
    }
  }

  const handleBatch = async (action: string, category?: string) => {
    if (selectedIds.size === 0) return
    try {
      await axios.post('/api/labeling/batch', {
        ids: Array.from(selectedIds), action, category
      })
      showSuccess('批量操作完成')
      setSelectedIds(new Set())
      loadItems(); loadStats()
    } catch (e: any) {
      showError('批量操作失败: ' + (e.response?.data?.detail || e.message))
    }
  }

  return (
    <div className="flex h-full overflow-hidden bg-dark-800">
      {/* 左侧面板 */}
      <div className="w-96 border-r border-dark-600 flex flex-col">
        {/* 统计卡片 */}
        {stats && (
          <div className="p-4 border-b border-dark-600">
            <div className="grid grid-cols-3 gap-2 text-center">
              <div className="bg-dark-700 rounded-lg p-2">
                <p className="text-lg font-bold text-white">{stats.by_status.pending}</p>
                <p className="text-xs text-yellow-400">待审核</p>
              </div>
              <div className="bg-dark-700 rounded-lg p-2">
                <p className="text-lg font-bold text-white">{stats.by_status.approved}</p>
                <p className="text-xs text-green-400">已通过</p>
              </div>
              <div className="bg-dark-700 rounded-lg p-2">
                <p className="text-lg font-bold text-white">{stats.by_status.rejected}</p>
                <p className="text-xs text-red-400">已拒绝</p>
              </div>
            </div>
            <div className="mt-2 text-xs text-gray-500 text-center">
              原始 {stats.raw_messages} 条消息 · 已清洗成 {stats.labeled_total} 条标注数据
            </div>
          </div>
        )}

        {/* 筛选标签 */}
        <div className="p-3 border-b border-dark-600 flex gap-2">
          {['pending', 'approved', 'rejected'].map(s => (
            <button
              key={s}
              onClick={() => { setStatusFilter(s); setPage(1) }}
              className={cn(
                'px-3 py-1 rounded-full text-xs transition-colors',
                statusFilter === s
                  ? 'bg-accent-primary text-white'
                  : 'bg-dark-700 text-gray-400 hover:text-white'
              )}
            >
              {STATUS_LABELS[s]?.name || s}
            </button>
          ))}
        </div>

        {/* 批量操作 */}
        {selectedIds.size > 0 && (
          <div className="p-2 bg-dark-700 flex items-center gap-2 text-sm">
            <span className="text-gray-400">已选 {selectedIds.size} 项</span>
            <button onClick={() => handleBatch('approve')} className="px-2 py-1 bg-green-600 text-white rounded text-xs">批量通过</button>
            <button onClick={() => handleBatch('reject')} className="px-2 py-1 bg-red-600 text-white rounded text-xs">批量拒绝</button>
          </div>
        )}

        {/* 列表 */}
        <div className="flex-1 overflow-y-auto">
          {loading ? (
            <div className="flex items-center justify-center py-12">
              <Loader2 className="animate-spin text-accent-primary" size={24} />
            </div>
          ) : items.length === 0 ? (
            <div className="flex flex-col items-center justify-center py-12 text-gray-500 px-4 text-center">
              <Tag size={40} className="mb-3 opacity-30" />
              <p className="text-sm">暂无{STATUS_LABELS[statusFilter]?.name || ''}数据</p>
              <p className="text-xs mt-1">
                {statusFilter === 'pending' ? '请先在「数据导入」中清洗聊天数据' : '暂无此状态的数据'}
              </p>
            </div>
          ) : (
            items.map(item => (
              <div
                key={item.id}
                onClick={() => setCurrentItem(item)}
                className={cn(
                  'p-3 border-b border-dark-700 cursor-pointer hover:bg-dark-700/50 transition-colors',
                  currentItem?.id === item.id && 'bg-dark-700'
                )}
              >
                <div className="flex items-start gap-2">
                  <input
                    type="checkbox"
                    checked={selectedIds.has(item.id)}
                    onChange={e => {
                      e.stopPropagation()
                      const ns = new Set(selectedIds)
                      e.target.checked ? ns.add(item.id) : ns.delete(item.id)
                      setSelectedIds(ns)
                    }}
                    className="mt-1"
                  />
                  <div className="flex-1 min-w-0">
                    <p className="text-sm text-gray-300 line-clamp-2">{item.conversation_text}</p>
                    <div className="flex items-center gap-2 mt-1">
                      <span className={cn('text-xs', STATUS_LABELS[item.status]?.color)}>
                        {STATUS_LABELS[item.status]?.name}
                      </span>
                      {item.auto_category && (
                        <span className="text-xs text-gray-500">
                          AI: {CATEGORIES.find(c => c.id === item.auto_category)?.name}
                        </span>
                      )}
                      {item.auto_quality_score != null && (
                        <span className="text-xs text-gray-600">{item.auto_quality_score.toFixed(1)}分</span>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            ))
          )}
        </div>

        {/* 分页 */}
        <div className="p-3 border-t border-dark-600 flex items-center justify-between text-xs">
          <span className="text-gray-500">共 {total} 条</span>
          <div className="flex items-center gap-2">
            <button
              onClick={() => setPage(p => Math.max(1, p - 1))}
              disabled={page === 1}
              className="p-1 hover:bg-dark-700 rounded disabled:opacity-30"
            >
              <ChevronLeft size={14} />
            </button>
            <span className="text-gray-400">{page}</span>
            <button
              onClick={() => setPage(p => p + 1)}
              disabled={items.length < 20}
              className="p-1 hover:bg-dark-700 rounded disabled:opacity-30"
            >
              <ChevronRight size={14} />
            </button>
          </div>
        </div>
      </div>

      {/* 右侧详情 */}
      <div className="flex-1 flex flex-col overflow-hidden">
        {currentItem ? (
          <>
            {/* 对话内容 */}
            <div className="flex-1 overflow-y-auto p-6">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-lg font-medium text-white">对话内容</h3>
                <button
                  onClick={() => setIsEditing(!isEditing)}
                  className={cn(
                    'px-3 py-1 rounded-lg text-sm flex items-center gap-1 transition-colors',
                    isEditing ? 'bg-blue-600 text-white' : 'bg-dark-600 text-gray-400 hover:text-white'
                  )}
                >
                  <Edit3 size={14} />
                  {isEditing ? '编辑中' : '编辑'}
                </button>
              </div>

              {isEditing ? (
                <textarea
                  value={editingText}
                  onChange={e => setEditingText(e.target.value)}
                  className="w-full h-64 p-4 bg-dark-700 border border-dark-500 rounded-xl text-gray-200 text-sm resize-none focus:outline-none focus:border-accent-primary"
                  placeholder="编辑对话内容..."
                />
              ) : (
                <div className="bg-dark-700 rounded-xl p-4 space-y-3">
                  {currentItem.conversation_text.split('\n').map((line, i) => {
                    const isCustomer = line.startsWith('客户:') || line.startsWith('客户：')
                    return (
                      <div key={i} className={cn('flex', isCustomer ? '' : 'justify-end')}>
                        <div className={cn(
                          'max-w-[80%] px-4 py-2 rounded-2xl text-sm',
                          isCustomer
                            ? 'bg-dark-600 text-gray-200 rounded-bl-md'
                            : 'bg-accent-primary text-white rounded-br-md'
                        )}>
                          {line.replace(/^(客户|销售)[：:]\s*/, '')}
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}

              {/* AI 建议 */}
              {currentItem.auto_category && (
                <div className="mt-4 p-3 bg-dark-700/50 rounded-lg">
                  <div className="flex items-center gap-2 text-sm">
                    <Sparkles size={14} className="text-yellow-400" />
                    <span className="text-gray-400">AI 建议分类：</span>
                    <span className="text-white">
                      {CATEGORIES.find(c => c.id === currentItem.auto_category)?.name}
                    </span>
                    {currentItem.auto_quality_score != null && (
                      <span className="text-gray-500">（质量分：{currentItem.auto_quality_score.toFixed(1)}）</span>
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* 标注操作 */}
            <div className="p-4 border-t border-dark-600 bg-dark-800">
              <p className="text-sm text-gray-400 mb-3">选择分类：</p>
              <div className="flex flex-wrap gap-2">
                {CATEGORIES.map(cat => (
                  <button
                    key={cat.id}
                    onClick={() => handleLabel(currentItem.id, cat.id)}
                    className={cn(
                      'px-4 py-2 rounded-lg text-sm font-medium transition-colors',
                      cat.id === 'junk'
                        ? 'bg-gray-700 text-gray-300 hover:bg-gray-600'
                        : 'bg-dark-600 text-white hover:bg-dark-500'
                    )}
                  >
                    {cat.name}
                  </button>
                ))}
              </div>
              <div className="flex gap-3 mt-4">
                <button
                  onClick={() => handleReject(currentItem.id)}
                  className="flex-1 py-2 bg-red-600/20 text-red-400 rounded-lg hover:bg-red-600/30 flex items-center justify-center gap-2"
                >
                  <Trash2 size={16} /> 拒绝/删除
                </button>
              </div>
            </div>
          </>
        ) : (
          <div className="flex-1 flex items-center justify-center text-gray-500">
            <div className="text-center">
              <Tag size={48} className="mx-auto mb-4 opacity-30" />
              <p>← 选择左侧数据进行审核标注</p>
            </div>
          </div>
        )}
      </div>

      <ConfirmDialog
        isOpen={confirmDialog.isOpen}
        title={confirmDialog.title}
        message={confirmDialog.message}
        variant="danger"
        onConfirm={confirmDialog.onConfirm}
        onCancel={() => setConfirmDialog(c => ({ ...c, isOpen: false }))}
      />
    </div>
  )
}
