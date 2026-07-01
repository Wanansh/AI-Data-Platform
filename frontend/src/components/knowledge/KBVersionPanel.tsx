import { useState, useEffect, useCallback } from 'react'
import {
  Database, Plus, Archive, RefreshCw, Clock, CheckCircle2, Rocket, Star,
  RotateCcw, Trash2, XCircle, History, AlertTriangle, X, ChevronRight,
} from 'lucide-react'
import { cn } from '../../utils'
import { useToast } from '../../contexts/ToastContext'
import { useAuth } from '../../contexts/AuthContext'
import api, {
  type PromoteHistoryItem,
  createKBVersion, archiveKBVersion, promoteKBVersion,
  rollbackKBVersion, deleteKBVersion, retryKBVersion,
  cancelKBVersion, getPromoteHistory, cleanupKBVersions,
} from '../../api'

interface KBVersion {
  id: number; version_name: string; description?: string; snapshot_type: string;
  chunk_count: number; build_config?: any; status: string; is_production: boolean;
  error_message?: string;
  qdrant_collection?: string;
  created_by?: string; created_at: string; ready_at?: string;
}

const STATUS_CONFIG: Record<string, { label: string; color: string; icon: any }> = {
  building: { label: '构建中', color: 'bg-yellow-500/20 text-yellow-400', icon: Clock },
  ready: { label: '就绪', color: 'bg-green-500/20 text-green-400', icon: CheckCircle2 },
  archived: { label: '已归档', color: 'bg-gray-500/20 text-gray-400', icon: Archive },
  failed: { label: '失败', color: 'bg-red-500/20 text-red-400', icon: XCircle },
}

const ACTION_LABELS: Record<string, string> = {
  promote: '发布上线',
  rollback: '回滚',
}

export default function KBVersionPanel() {
  const { showSuccess, showError } = useToast()
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'

  const [versions, setVersions] = useState<KBVersion[]>([])
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [stats, setStats] = useState<any>(null)
  const [_loading, setLoading] = useState(false)
  const [showForm, setShowForm] = useState(false)
  const [filterStatus, setFilterStatus] = useState('')
  const [showHistory, setShowHistory] = useState(false)
  const [history, setHistory] = useState<PromoteHistoryItem[]>([])

  const [form, setForm] = useState({
    version_name: '', description: '',
    time_start: '', time_end: '',
    min_quality_score: 0.4,
    categories: [] as string[],
  })

  const loadVersions = useCallback(async () => {
    setLoading(true)
    try {
      const params: any = {}
      if (filterStatus) params.status = filterStatus
      const { data } = await api.get('/eval/kb-versions', { params })
      setVersions(data)
      if (data.length > 0 && !selectedId) setSelectedId(data[0].id)
    } catch { showError('加载知识库版本失败') }
    finally { setLoading(false) }
  }, [filterStatus, selectedId, showError])

  const loadStats = useCallback(async () => {
    if (!selectedId) return
    try {
      const { data } = await api.get(`/eval/kb-versions/${selectedId}/stats`)
      setStats(data)
    } catch { /* ignore */ }
  }, [selectedId])

  const loadHistory = useCallback(async () => {
    try {
      const items = await getPromoteHistory()
      setHistory(items)
    } catch { /* ignore */ }
  }, [])

  useEffect(() => { loadVersions() }, [loadVersions])
  useEffect(() => { loadStats() }, [loadStats])
  useEffect(() => { if (showHistory) loadHistory() }, [showHistory, loadHistory])

  // 自动刷新 building 状态
  useEffect(() => {
    const hasBuilding = versions.some(v => v.status === 'building')
    if (!hasBuilding) return
    const timer = setInterval(loadVersions, 5000)
    return () => clearInterval(timer)
  }, [versions, loadVersions])

  const handleCreate = async () => {
    try {
      const build_config: any = {}
      if (form.time_start || form.time_end) {
        build_config.time_range = { start: form.time_start || undefined, end: form.time_end || undefined }
      }
      if (form.min_quality_score) build_config.min_quality_score = form.min_quality_score
      if (form.categories.length > 0) build_config.categories = form.categories

      await createKBVersion({
        version_name: form.version_name, description: form.description, build_config,
      })
      showSuccess('知识库版本创建成功，开始后台构建')
      setShowForm(false)
      setForm({ version_name: '', description: '', time_start: '', time_end: '', min_quality_score: 0.4, categories: [] })
      loadVersions()
    } catch (e: any) { showError(e.response?.data?.detail || '创建失败') }
  }

  const handleArchive = async (id: number) => {
    try {
      await archiveKBVersion(id)
      showSuccess('已归档'); loadVersions()
    } catch (e: any) { showError(e.response?.data?.detail || '归档失败') }
  }

  const handlePromote = async (id: number) => {
    if (!confirm('确定将此版本发布到线上生产环境吗？线上客服项目将立即使用此知识库版本。')) return
    try {
      await promoteKBVersion(id)
      showSuccess('已发布到线上！'); loadVersions(); loadHistory()
    } catch (e: any) { showError(e.response?.data?.detail || '发布失败') }
  }

  const handleRollback = async (id: number) => {
    const v = versions.find(x => x.id === id)
    if (!confirm(`确定回滚到版本「${v?.version_name || id}」吗？线上客服项目将立即切换到此版本。`)) return
    try {
      await rollbackKBVersion(id)
      showSuccess('已回滚！'); loadVersions(); loadHistory()
    } catch (e: any) { showError(e.response?.data?.detail || '回滚失败') }
  }

  const handleDelete = async (id: number) => {
    const v = versions.find(x => x.id === id)
    if (!confirm(`确定删除版本「${v?.version_name || id}」吗？此操作不可撤销，对应的 Qdrant 集合也将被删除。`)) return
    try {
      await deleteKBVersion(id)
      showSuccess('已删除'); setSelectedId(null); loadVersions()
    } catch (e: any) { showError(e.response?.data?.detail || '删除失败') }
  }

  const handleRetry = async (id: number) => {
    try {
      await retryKBVersion(id)
      showSuccess('已开始重试构建'); loadVersions()
    } catch (e: any) { showError(e.response?.data?.detail || '重试失败') }
  }

  const handleCancel = async (id: number) => {
    if (!confirm('确定取消此构建吗？')) return
    try {
      await cancelKBVersion(id)
      showSuccess('已取消'); loadVersions()
    } catch (e: any) { showError(e.response?.data?.detail || '取消失败') }
  }

  const handleCleanup = async () => {
    if (!confirm('确定清理旧版本吗？这将删除过期归档和失败版本的 Qdrant 集合及数据库记录。\n\n默认保留最近 3 个非生产版本和 30 天内的归档版本。')) return
    try {
      const result = await cleanupKBVersions(30, 3)
      showSuccess(`清理完成：删除 ${result.deleted_collections} 个集合, ${result.deleted_records} 条记录`)
      loadVersions()
    } catch (e: any) { showError(e.response?.data?.detail || '清理失败') }
  }

  const selected = versions.find(v => v.id === selectedId)

  return (
    <div className="flex-1 flex h-full overflow-hidden">
      {/* Left: Version list */}
      <div className="w-72 flex-shrink-0 border-r border-dark-700 flex flex-col">
        <div className="p-3 border-b border-dark-700 flex items-center justify-between">
          <div>
            <select value={filterStatus} onChange={e => setFilterStatus(e.target.value)}
              className="bg-dark-800 border border-dark-600 rounded px-2 py-1 text-xs text-gray-300">
              <option value="">全部状态</option>
              <option value="building">构建中</option>
              <option value="ready">就绪</option>
              <option value="archived">已归档</option>
              <option value="failed">失败</option>
            </select>
          </div>
          <div className="flex items-center gap-1">
            {isAdmin && (
              <button onClick={() => setShowForm(true)}
                className="p-1.5 text-accent-primary hover:bg-accent-primary/10 rounded"
                title="创建知识库版本"
              ><Plus size={16} /></button>
            )}
            <button onClick={() => setShowHistory(!showHistory)}
              className={cn('p-1.5 rounded hover:bg-dark-700', showHistory ? 'text-accent-primary' : 'text-gray-400 hover:text-white')}
              title="上线历史"
            ><History size={14} /></button>
            {isAdmin && (
              <button onClick={handleCleanup}
                className="p-1.5 text-gray-400 hover:text-amber-400 rounded hover:bg-dark-700"
                title="清理旧版本"
              ><AlertTriangle size={14} /></button>
            )}
            <button onClick={loadVersions} className="p-1.5 text-gray-400 hover:text-white rounded hover:bg-dark-700"><RefreshCw size={14} /></button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-2 py-2 space-y-1">
          {versions.map(v => {
            const sc = STATUS_CONFIG[v.status] || STATUS_CONFIG.building
            return (
              <button key={v.id} onClick={() => setSelectedId(v.id)}
                className={cn('w-full text-left px-3 py-2.5 rounded-lg transition-colors',
                  selectedId === v.id ? 'bg-accent-primary/15 border border-accent-primary/30' : 'hover:bg-dark-800 border border-transparent')}>
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-1.5">
                    <span className="font-mono font-bold text-white text-sm">{v.version_name}</span>
                    {v.is_production && (
                      <span className="px-1.5 py-0.5 rounded text-[10px] bg-amber-500/20 text-amber-400 flex items-center gap-0.5">
                        <Star size={10} /> 线上
                      </span>
                    )}
                  </div>
                  <span className={cn('px-2 py-0.5 rounded text-xs flex items-center gap-1', sc.color)}>
                    {v.status === 'building' && <RefreshCw size={10} className="animate-spin" />}
                    {sc.label}
                  </span>
                </div>
                <div className="text-xs text-gray-500 mt-1">{v.chunk_count} 条知识块 · {v.qdrant_collection}</div>
              </button>
            )
          })}
          {versions.length === 0 && <p className="text-xs text-gray-600 text-center py-4">暂无知识库版本</p>}
        </div>
      </div>

      {/* Right: Detail */}
      <div className="flex-1 overflow-y-auto p-6">
        {selected ? (
          <div className="max-w-2xl space-y-6">
            <div>
              <div className="flex items-center gap-3">
                <h2 className="text-xl font-bold text-white font-mono">{selected.version_name}</h2>
                {selected.is_production && (
                  <span className="px-2 py-1 rounded-lg text-sm bg-amber-500/20 text-amber-400 border border-amber-500/30 flex items-center gap-1">
                    <Rocket size={14} /> 线上生产版本
                  </span>
                )}
                {selected.status === 'failed' && selected.error_message && (
                  <span className="px-2 py-1 rounded-lg text-xs bg-red-500/10 text-red-400 border border-red-500/20 max-w-xs truncate" title={selected.error_message}>
                    错误: {selected.error_message.slice(0, 60)}
                  </span>
                )}
              </div>
              {selected.description && <p className="text-sm text-gray-400 mt-1">{selected.description}</p>}
            </div>

            <div className="grid grid-cols-3 gap-4">
              <StatCard label="状态" value={STATUS_CONFIG[selected.status]?.label || selected.status} />
              <StatCard label="知识块" value={selected.chunk_count} />
              <StatCard label="Qdrant" value={selected.qdrant_collection || '-'} />
            </div>

            {stats && stats.qdrant_points !== undefined && (
              <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
                <h3 className="text-sm font-medium text-white mb-3">Qdrant 实时状态</h3>
                <div className="grid grid-cols-2 gap-3 text-sm">
                  <div><span className="text-gray-500">Points:</span> <span className="text-white">{stats.qdrant_points}</span></div>
                  <div><span className="text-gray-500">Status:</span> <span className="text-white">{stats.qdrant_status}</span></div>
                </div>
              </div>
            )}

            {selected.build_config && Object.keys(selected.build_config).length > 0 && (
              <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
                <h3 className="text-sm font-medium text-white mb-3">构建配置</h3>
                <pre className="text-xs text-gray-400 overflow-auto">{JSON.stringify(selected.build_config, null, 2)}</pre>
              </div>
            )}

            <div className="text-xs text-gray-600">
              创建者: {selected.created_by} · 创建时间: {new Date(selected.created_at).toLocaleString()}
              {selected.ready_at && ` · 就绪时间: ${new Date(selected.ready_at).toLocaleString()}`}
            </div>

            {/* Action buttons */}
            {isAdmin && (
              <div className="flex items-center gap-3 flex-wrap">
                {selected.status === 'ready' && !selected.is_production && (
                  <>
                    <ActionBtn onClick={() => handlePromote(selected.id)} color="amber" icon={<Rocket size={14} />}>
                      发布上线
                    </ActionBtn>
                    <ActionBtn onClick={() => handleArchive(selected.id)} color="gray" icon={<Archive size={14} />}>
                      归档此版本
                    </ActionBtn>
                    <ActionBtn onClick={() => handleDelete(selected.id)} color="red" icon={<Trash2 size={14} />}>
                      删除
                    </ActionBtn>
                  </>
                )}
                {selected.status === 'failed' && (
                  <>
                    <ActionBtn onClick={() => handleRetry(selected.id)} color="green" icon={<RefreshCw size={14} />}>
                      重试构建
                    </ActionBtn>
                    <ActionBtn onClick={() => handleDelete(selected.id)} color="red" icon={<Trash2 size={14} />}>
                      删除
                    </ActionBtn>
                  </>
                )}
                {selected.status === 'building' && (
                  <ActionBtn onClick={() => handleCancel(selected.id)} color="red" icon={<XCircle size={14} />}>
                    取消构建
                  </ActionBtn>
                )}
                {selected.status === 'archived' && !selected.is_production && (
                  <>
                    <ActionBtn onClick={() => handleRollback(selected.id)} color="amber" icon={<RotateCcw size={14} />}>
                      回滚到此版本
                    </ActionBtn>
                    <ActionBtn onClick={() => handleDelete(selected.id)} color="red" icon={<Trash2 size={14} />}>
                      删除
                    </ActionBtn>
                  </>
                )}
                {selected.is_production && selected.status === 'ready' && (
                  <span className="text-xs text-gray-500 italic">上线版本不可归档或删除</span>
                )}
              </div>
            )}

            {/* Promote History */}
            {showHistory && (
              <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
                <div className="flex items-center justify-between mb-3">
                  <h3 className="text-sm font-medium text-white flex items-center gap-2">
                    <History size={14} /> 上线历史
                  </h3>
                  <button onClick={() => setShowHistory(false)} className="text-gray-500 hover:text-white">
                    <X size={14} />
                  </button>
                </div>
                {history.length === 0 ? (
                  <p className="text-xs text-gray-500 py-2">暂无上线记录</p>
                ) : (
                  <div className="space-y-2 max-h-64 overflow-y-auto">
                    {history
                      .filter(h => !selectedId || h.version_id === selectedId)
                      .map(h => (
                        <div key={h.id} className="flex items-center gap-2 text-xs text-gray-400 bg-dark-900/50 rounded-lg px-3 py-2">
                          <span className={cn(
                            'px-1.5 py-0.5 rounded text-[10px]',
                            h.action_type === 'promote' ? 'bg-amber-500/20 text-amber-400' : 'bg-blue-500/20 text-blue-400'
                          )}>
                            {ACTION_LABELS[h.action_type] || h.action_type}
                          </span>
                          <span className="font-mono text-white">{h.version_name}</span>
                          {h.previous_version_id && (
                            <>
                              <ChevronRight size={10} className="text-gray-600" />
                              <span className="text-gray-600">← 来自上一版本</span>
                            </>
                          )}
                          <span className="ml-auto text-gray-600">{h.performed_by}</span>
                          <span className="text-gray-600">{h.performed_at ? new Date(h.performed_at).toLocaleString() : ''}</span>
                        </div>
                      ))}
                  </div>
                )}
              </div>
            )}
          </div>
        ) : (
          <div className="flex-1 flex items-center justify-center text-gray-600">
            <div className="text-center">
              <Database size={48} className="mx-auto mb-3 opacity-30" />
              <p>选择或创建知识库版本</p>
            </div>
          </div>
        )}
      </div>

      {/* Create Form Modal */}
      {showForm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
          <div className="bg-dark-800 border border-dark-600 rounded-2xl w-full max-w-lg p-5 shadow-2xl">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-bold text-white">创建知识库版本</h3>
              <button onClick={() => setShowForm(false)} className="text-gray-500 hover:text-white">✕</button>
            </div>
            <div className="space-y-3">
              <Field label="版本名称"><input value={form.version_name} onChange={e => setForm({ ...form, version_name: e.target.value })} className="input-field font-mono" placeholder="V2025.01" /></Field>
              <Field label="描述"><textarea value={form.description} onChange={e => setForm({ ...form, description: e.target.value })} className="input-field h-16" placeholder="2025年1月知识库快照" /></Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="数据起始日期"><input type="date" value={form.time_start} onChange={e => setForm({ ...form, time_start: e.target.value })} className="input-field" /></Field>
                <Field label="数据截止日期"><input type="date" value={form.time_end} onChange={e => setForm({ ...form, time_end: e.target.value })} className="input-field" /></Field>
              </div>
              <Field label="最低质量分">
                <input type="number" step="0.1" min="0" max="1" value={form.min_quality_score}
                  onChange={e => setForm({ ...form, min_quality_score: parseFloat(e.target.value) || 0 })} className="input-field" />
              </Field>
              <button onClick={handleCreate} className="btn-primary w-full mt-2 flex items-center justify-center gap-1">
                <Database size={14} /> 创建并开始构建
              </button>
            </div>
          </div>
        </div>
      )}

      <style>{`
        .input-field { width: 100%; background: #1e1e2e; border: 1px solid #3b3b4f; border-radius: 0.5rem; padding: 0.5rem 0.75rem; font-size: 0.875rem; color: white; outline: none; }
        .input-field:focus { border-color: rgba(99,102,241,0.5); }
        .btn-primary { padding: 0.5rem 1rem; background: #6366f1; color: white; border-radius: 0.5rem; font-size: 0.875rem; font-weight: 500; }
        .btn-primary:hover { background: #5558e6; }
      `}</style>
    </div>
  )
}

function StatCard({ label, value }: { label: string; value: any }) {
  return (
    <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-3 text-center">
      <div className="text-xs text-gray-500 mb-1">{label}</div>
      <div className="text-lg font-bold text-white">{value}</div>
    </div>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <div><label className="text-xs text-gray-500 mb-1 block">{label}</label>{children}</div>
}

function ActionBtn({ onClick, color, icon, children }: {
  onClick: () => void; color: 'amber' | 'green' | 'gray' | 'red'; icon: React.ReactNode; children: React.ReactNode
}) {
  const colorMap = {
    amber: 'bg-amber-500/20 text-amber-400 hover:bg-amber-500/30 border-amber-500/30',
    green: 'bg-green-500/20 text-green-400 hover:bg-green-500/30 border-green-500/30',
    gray: 'bg-gray-600/20 text-gray-400 hover:bg-gray-600/30 border-gray-600/30',
    red: 'bg-red-500/20 text-red-400 hover:bg-red-500/30 border-red-500/30',
  }
  return (
    <button onClick={onClick}
      className={cn('px-4 py-2 text-sm rounded-lg flex items-center gap-2 border', colorMap[color])}>
      {icon} {children}
    </button>
  )
}
