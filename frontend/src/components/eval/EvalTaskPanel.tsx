import { useState, useEffect, useCallback } from 'react'
import { Play, XCircle, Trash2, Download, Plus, RefreshCw, Loader2 } from 'lucide-react'
import { cn } from '../../utils'
import { useToast } from '../../contexts/ToastContext'
import { useAuth } from '../../contexts/AuthContext'
import api from '../../api'

interface EvalProject { id: number; code: string; name: string }
interface EvalVersion { id: number; version: string; title?: string; case_count: number }
interface KBVersion { id: number; version_name: string; chunk_count: number; status: string; qdrant_collection?: string }

interface TaskDetail {
  id: number; task_name: string; project_id: number; project_name?: string; project_code?: string;
  dataset_version_id: number; dataset_version?: string; dataset_title?: string;
  knowledge_version_id: number; knowledge_version_name?: string; knowledge_qdrant_collection?: string;
  eval_config?: any; sample_size?: number; status: string; progress: number;
  total_cases: number; completed_cases: number;
  started_at?: string; completed_at?: string; error_message?: string;
  created_by?: string; created_at: string;
}

const STATUS_CONFIG: Record<string, { label: string; color: string }> = {
  created: { label: '已创建', color: 'bg-blue-500/20 text-blue-400' },
  running: { label: '运行中', color: 'bg-yellow-500/20 text-yellow-400' },
  completed: { label: '已完成', color: 'bg-green-500/20 text-green-400' },
  failed: { label: '失败/取消', color: 'bg-red-500/20 text-red-400' },
}

export default function EvalTaskPanel() {
  const { showSuccess, showError } = useToast()
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'

  const [tasks, setTasks] = useState<TaskDetail[]>([])
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [_loading, setLoading] = useState(false)
  const [showForm, setShowForm] = useState(false)
  const [filterStatus, setFilterStatus] = useState('')

  // Form state
  const [projects, setProjects] = useState<EvalProject[]>([])
  const [versions, setVersions] = useState<EvalVersion[]>([])
  const [kbVersions, setKbVersions] = useState<KBVersion[]>([])
  const [form, setForm] = useState({
    task_name: '', project_id: null as number | null,
    dataset_version_id: null as number | null, knowledge_version_id: null as number | null,
    sample_size: '' as string, eval_config: '{\n  "metrics": ["faithfulness", "answer_relevancy"]\n}',
  })

  const loadTasks = useCallback(async () => {
    setLoading(true)
    try {
      const params: any = {}
      if (filterStatus) params.status = filterStatus
      const { data } = await api.get('/eval/tasks', { params })
      setTasks(data)
      if (data.length > 0 && !selectedId) setSelectedId(data[0].id)
    } catch { showError('加载任务失败') }
    finally { setLoading(false) }
  }, [filterStatus, selectedId, showError])

  useEffect(() => { loadTasks() }, [loadTasks])

  // 自动刷新 running 状态的任务
  useEffect(() => {
    const hasRunning = tasks.some(t => t.status === 'running')
    if (!hasRunning) return
    const timer = setInterval(loadTasks, 3000)
    return () => clearInterval(timer)
  }, [tasks, loadTasks])

  // 加载表单选项
  useEffect(() => {
    if (!showForm) return
    api.get('/eval/projects').then(({ data }) => setProjects(data)).catch(() => {})
    api.get('/eval/kb-versions', { params: { status: 'ready' } }).then(({ data }) => setKbVersions(data)).catch(() => {})
  }, [showForm])

  useEffect(() => {
    if (!form.project_id) return
    api.get(`/eval/projects/${form.project_id}/versions`).then(({ data }) => setVersions(data)).catch(() => {})
  }, [form.project_id])

  const handleCreate = async () => {
    try {
      let evalConfig = {}
      try { evalConfig = JSON.parse(form.eval_config) } catch { showError('评测配置 JSON 格式错误'); return }

      await api.post('/eval/tasks', {
        task_name: form.task_name,
        project_id: form.project_id,
        dataset_version_id: form.dataset_version_id,
        knowledge_version_id: form.knowledge_version_id,
        eval_config: evalConfig,
        sample_size: form.sample_size ? parseInt(form.sample_size) : null,
      })
      showSuccess('任务创建成功'); setShowForm(false)
      setForm({ task_name: '', project_id: null, dataset_version_id: null, knowledge_version_id: null, sample_size: '', eval_config: '{\n  "metrics": ["faithfulness", "answer_relevancy"]\n}' })
      loadTasks()
    } catch (e: any) { showError(e.response?.data?.detail || '创建失败') }
  }

  const handleCancel = async (id: number) => {
    try { await api.post(`/eval/tasks/${id}/cancel`); showSuccess('已取消'); loadTasks() }
    catch (e: any) { showError(e.response?.data?.detail || '取消失败') }
  }

  const handleDelete = async (id: number) => {
    if (!confirm('确定删除此任务？')) return
    try { await api.delete(`/eval/tasks/${id}`); showSuccess('已删除'); loadTasks() }
    catch (e: any) { showError(e.response?.data?.detail || '删除失败') }
  }

  const selected = tasks.find(t => t.id === selectedId)

  return (
    <div className="flex-1 flex h-full overflow-hidden">
      {/* Left: Task list */}
      <div className="w-80 flex-shrink-0 border-r border-dark-700 flex flex-col">
        <div className="p-3 border-b border-dark-700 flex items-center justify-between">
          <select value={filterStatus} onChange={e => setFilterStatus(e.target.value)}
            className="bg-dark-800 border border-dark-600 rounded px-2 py-1 text-xs text-gray-300">
            <option value="">全部状态</option>
            <option value="created">已创建</option>
            <option value="running">运行中</option>
            <option value="completed">已完成</option>
            <option value="failed">失败/取消</option>
          </select>
          <div className="flex items-center gap-1">
            <button onClick={() => setShowForm(true)} className="p-1.5 text-accent-primary hover:bg-accent-primary/10 rounded"><Plus size={16} /></button>
            <button onClick={loadTasks} className="p-1.5 text-gray-400 hover:text-white rounded hover:bg-dark-700"><RefreshCw size={14} /></button>
          </div>
        </div>

        <div className="flex-1 overflow-y-auto px-2 py-2 space-y-1">
          {tasks.map(t => {
            const sc = STATUS_CONFIG[t.status] || STATUS_CONFIG.created
            return (
              <button key={t.id} onClick={() => setSelectedId(t.id)}
                className={cn('w-full text-left px-3 py-2.5 rounded-lg transition-colors',
                  selectedId === t.id ? 'bg-accent-primary/15 border border-accent-primary/30' : 'hover:bg-dark-800 border border-transparent')}>
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium text-white truncate max-w-[150px]">{t.task_name}</span>
                  <span className={cn('px-2 py-0.5 rounded text-xs', sc.color)}>{sc.label}</span>
                </div>
                <div className="text-xs text-gray-500 mt-1">
                  {t.dataset_version} × {t.knowledge_version_name || '?'}
                </div>
                {t.status === 'running' && (
                  <div className="mt-2 h-1.5 bg-dark-600 rounded-full overflow-hidden">
                    <div className="h-full bg-accent-primary rounded-full transition-all" style={{ width: `${t.progress}%` }} />
                  </div>
                )}
                <div className="text-xs text-gray-600 mt-1">{t.completed_cases}/{t.total_cases} · {t.progress.toFixed(0)}%</div>
              </button>
            )
          })}
          {tasks.length === 0 && <p className="text-xs text-gray-600 text-center py-4">暂无评测任务</p>}
        </div>
      </div>

      {/* Right: Detail */}
      <div className="flex-1 overflow-y-auto p-6">
        {selected ? (
          <div className="max-w-2xl space-y-6">
            <div>
              <h2 className="text-xl font-bold text-white">{selected.task_name}</h2>
              <p className="text-sm text-gray-400 mt-1">
                {selected.project_name} · {selected.dataset_version} × {selected.knowledge_version_name}
              </p>
            </div>

            <div className="grid grid-cols-4 gap-3">
              <StatCard label="状态" value={STATUS_CONFIG[selected.status]?.label || selected.status} />
              <StatCard label="进度" value={`${selected.completed_cases}/${selected.total_cases}`} />
              <StatCard label="完成率" value={`${selected.progress.toFixed(1)}%`} />
              <StatCard label="采样量" value={selected.sample_size || '全量'} />
            </div>

            {/* Progress bar */}
            {selected.status === 'running' && (
              <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-sm text-white flex items-center gap-2">
                    <Loader2 size={14} className="animate-spin text-yellow-400" /> 运行中
                  </span>
                  <span className="text-sm text-accent-primary">{selected.progress.toFixed(1)}%</span>
                </div>
                <div className="h-2 bg-dark-600 rounded-full overflow-hidden">
                  <div className="h-full bg-accent-primary rounded-full transition-all" style={{ width: `${selected.progress}%` }} />
                </div>
              </div>
            )}

            {/* Config */}
            <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
              <h3 className="text-sm font-medium text-white mb-3">任务配置</h3>
              <div className="space-y-2 text-sm">
                <div className="flex justify-between"><span className="text-gray-500">项目</span><span className="text-white">{selected.project_name} ({selected.project_code})</span></div>
                <div className="flex justify-between"><span className="text-gray-500">测试集版本</span><span className="text-white font-mono">{selected.dataset_version} {selected.dataset_title && `- ${selected.dataset_title}`}</span></div>
                <div className="flex justify-between"><span className="text-gray-500">知识库版本</span><span className="text-white">{selected.knowledge_version_name} ({selected.knowledge_qdrant_collection})</span></div>
              </div>
              {selected.eval_config && Object.keys(selected.eval_config).length > 0 && (
                <div className="mt-3 pt-3 border-t border-dark-700">
                  <span className="text-xs text-gray-500">评测配置</span>
                  <pre className="text-xs text-gray-400 mt-1 overflow-auto">{JSON.stringify(selected.eval_config, null, 2)}</pre>
                </div>
              )}
            </div>

            {/* Actions */}
            <div className="flex items-center gap-3">
              <a href={`/api/eval/tasks/${selected.id}/data`} target="_blank" rel="noopener"
                className="px-4 py-2 text-sm bg-accent-primary/20 text-accent-primary hover:bg-accent-primary/30 rounded-lg flex items-center gap-2">
                <Download size={14} /> 拉取数据包
              </a>
              {(selected.status === 'created' || selected.status === 'running') && (
                <button onClick={() => handleCancel(selected.id)}
                  className="px-4 py-2 text-sm bg-yellow-600/20 text-yellow-400 hover:bg-yellow-600/30 rounded-lg flex items-center gap-2">
                  <XCircle size={14} /> 取消任务
                </button>
              )}
              {isAdmin && (selected.status === 'completed' || selected.status === 'failed') && (
                <button onClick={() => handleDelete(selected.id)}
                  className="px-4 py-2 text-sm bg-red-600/20 text-red-400 hover:bg-red-600/30 rounded-lg flex items-center gap-2">
                  <Trash2 size={14} /> 删除
                </button>
              )}
            </div>

            <div className="text-xs text-gray-600">
              创建者: {selected.created_by} · 创建时间: {new Date(selected.created_at).toLocaleString()}
              {selected.started_at && ` · 开始: ${new Date(selected.started_at).toLocaleString()}`}
              {selected.completed_at && ` · 完成: ${new Date(selected.completed_at).toLocaleString()}`}
              {selected.error_message && <p className="text-red-400 mt-1">错误: {selected.error_message}</p>}
            </div>
          </div>
        ) : (
          <div className="flex-1 flex items-center justify-center text-gray-600">
            <p>选择或创建评测任务</p>
          </div>
        )}
      </div>

      {/* Create Form Modal */}
      {showForm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
          <div className="bg-dark-800 border border-dark-600 rounded-2xl w-full max-w-lg p-5 shadow-2xl">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-bold text-white">创建评测任务</h3>
              <button onClick={() => setShowForm(false)} className="text-gray-500 hover:text-white">✕</button>
            </div>
            <div className="space-y-3">
              <Field label="任务名称"><input value={form.task_name} onChange={e => setForm({ ...form, task_name: e.target.value })} className="input-field" placeholder="V1.0 × KB_v01 评测" /></Field>
              <Field label="项目">
                <select value={form.project_id ?? ''} onChange={e => setForm({ ...form, project_id: e.target.value ? Number(e.target.value) : null, dataset_version_id: null })}
                  className="input-field">
                  <option value="">选择项目</option>
                  {projects.map(p => <option key={p.id} value={p.id}>{p.name} ({p.code})</option>)}
                </select>
              </Field>
              <Field label="测试集版本">
                <select value={form.dataset_version_id ?? ''} onChange={e => setForm({ ...form, dataset_version_id: e.target.value ? Number(e.target.value) : null })} className="input-field">
                  <option value="">选择版本</option>
                  {versions.map(v => <option key={v.id} value={v.id}>{v.version} ({v.case_count} 条)</option>)}
                </select>
              </Field>
              <Field label="知识库版本">
                <select value={form.knowledge_version_id ?? ''} onChange={e => setForm({ ...form, knowledge_version_id: e.target.value ? Number(e.target.value) : null })} className="input-field">
                  <option value="">选择知识库版本</option>
                  {kbVersions.map(v => <option key={v.id} value={v.id}>{v.version_name} ({v.chunk_count} 块)</option>)}
                </select>
              </Field>
              <Field label="采样数量（留空为全量）">
                <input type="number" value={form.sample_size} onChange={e => setForm({ ...form, sample_size: e.target.value })} className="input-field" placeholder="全量" />
              </Field>
              <Field label="评测配置 (JSON)">
                <textarea value={form.eval_config} onChange={e => setForm({ ...form, eval_config: e.target.value })} className="input-field h-32 font-mono text-xs" />
              </Field>
              <button onClick={handleCreate} className="btn-primary w-full mt-2 flex items-center justify-center gap-1">
                <Play size={14} /> 创建任务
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
