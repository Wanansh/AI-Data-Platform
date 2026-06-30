import { useState, useEffect, useCallback } from 'react'
import { Database, Plus, Archive, RefreshCw, Clock, CheckCircle2, Rocket, Star } from 'lucide-react'
import { cn } from '../../utils'
import { useToast } from '../../contexts/ToastContext'
import api from '../../api'

interface KBVersion {
  id: number; version_name: string; description?: string; snapshot_type: string;
  chunk_count: number; build_config?: any; status: string; is_production: boolean;
  qdrant_collection?: string;
  created_by?: string; created_at: string; ready_at?: string;
}

const STATUS_CONFIG: Record<string, { label: string; color: string; icon: any }> = {
  building: { label: '构建中', color: 'bg-yellow-500/20 text-yellow-400', icon: Clock },
  ready: { label: '就绪', color: 'bg-green-500/20 text-green-400', icon: CheckCircle2 },
  archived: { label: '已归档', color: 'bg-gray-500/20 text-gray-400', icon: Archive },
}

export default function KBVersionPanel() {
  const { showSuccess, showError } = useToast()

  const [versions, setVersions] = useState<KBVersion[]>([])
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [stats, setStats] = useState<any>(null)
  const [_loading, setLoading] = useState(false)
  const [showForm, setShowForm] = useState(false)
  const [filterStatus, setFilterStatus] = useState('')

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

  useEffect(() => { loadVersions() }, [loadVersions])
  useEffect(() => { loadStats() }, [loadStats])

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

      await api.post('/eval/kb-versions', {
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
      await api.post(`/eval/kb-versions/${id}/archive`)
      showSuccess('已归档'); loadVersions()
    } catch (e: any) { showError(e.response?.data?.detail || '归档失败') }
  }

  const handlePromote = async (id: number) => {
    if (!confirm('确定将此版本发布到线上生产环境吗？线上客服项目将立即使用此知识库版本。')) return
    try {
      await api.post(`/eval/kb-versions/${id}/promote`)
      showSuccess('已发布到线上！'); loadVersions()
    } catch (e: any) { showError(e.response?.data?.detail || '发布失败') }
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
            </select>
          </div>
          <div className="flex items-center gap-1">
            <button onClick={() => setShowForm(true)}
              className="p-1.5 text-accent-primary hover:bg-accent-primary/10 rounded"
              title="创建知识库版本"
            ><Plus size={16} /></button>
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

            <div className="flex items-center gap-3">
              {selected.status === 'ready' && (
                <button onClick={() => handlePromote(selected.id)}
                  className="px-4 py-2 text-sm bg-amber-500/20 text-amber-400 hover:bg-amber-500/30 border border-amber-500/30 rounded-lg flex items-center gap-2">
                  <Rocket size={14} /> 发布上线
                </button>
              )}
              {selected.status === 'ready' && (
                <button onClick={() => handleArchive(selected.id)}
                  className="px-4 py-2 text-sm bg-gray-600/20 text-gray-400 hover:bg-gray-600/30 rounded-lg flex items-center gap-2">
                  <Archive size={14} /> 归档此版本
                </button>
              )}
            </div>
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
