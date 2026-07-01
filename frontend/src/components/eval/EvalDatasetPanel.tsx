import { useState, useEffect, useCallback } from 'react'
import {
  Plus, Send, CheckCircle2, XCircle, GitBranch, Upload, ClipboardCheck,
} from 'lucide-react'
import { cn } from '../../utils'
import { useToast } from '../../contexts/ToastContext'
import { useAuth } from '../../contexts/AuthContext'
import api from '../../api'

interface EvalProject {
  id: number; code: string; name: string; description?: string; is_active: boolean; created_by?: string; created_at: string
}
interface EvalVersion {
  id: number; project_id: number; version: string; title?: string; description?: string; changelog?: string;
  status: string; parent_version_id?: number; case_count: number; created_by?: string; published_by?: string;
  published_at?: string; created_at: string
}
interface EvalCase {
  id: number; version_id: number; question: string; ground_truth: string; expected_chunks: string[];
  category: string; source: string; status: string; created_by?: string; reviewed_by?: string;
  review_notes?: string; reviewed_at?: string; created_at: string
}

const CATEGORIES = [
  { id: 'spec_inquiry', name: '规格咨询' },
  { id: 'process_inquiry', name: '工艺咨询' },
  { id: 'price_inquiry', name: '价格咨询' },
  { id: 'delivery_inquiry', name: '交期咨询' },
  { id: 'quality_issue', name: '质量异议' },
  { id: 'out_of_scope', name: '超范围' },
]
const SOURCES = [
  { id: 'manual', name: '人工录入' },
  { id: 'bad_case_reflux', name: 'Bad Case 回流' },
]
const STATUS_LABEL: Record<string, string> = {
  draft: '草稿', pending_review: '待审批', approved: '已通过', rejected: '已驳回', published: '已发布',
}

export default function EvalDatasetPanel() {
  const { showSuccess, showError } = useToast()
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'

  const [projects, setProjects] = useState<EvalProject[]>([])
  const [selectedProjectId, setSelectedProjectId] = useState<number | null>(null)
  const [versions, setVersions] = useState<EvalVersion[]>([])
  const [selectedVersionId, setSelectedVersionId] = useState<number | null>(null)
  const [cases, setCases] = useState<EvalCase[]>([])
  const [pendingCases, setPendingCases] = useState<EvalCase[]>([])
  const [loading, setLoading] = useState(false)
  const [showCaseForm, setShowCaseForm] = useState(false)
  const [showVersionForm, setShowVersionForm] = useState(false)
  const [showProjectForm, setShowProjectForm] = useState(false)
  const [filterStatus, setFilterStatus] = useState('')

  const [projectForm, setProjectForm] = useState({ code: '', name: '', description: '' })
  const [versionForm, setVersionForm] = useState({ version: '', title: '', changelog: '', parent_version_id: null as number | null })
  const [caseForm, setCaseForm] = useState({
    question: '', ground_truth: '', expected_chunks: '', category: 'spec_inquiry', source: 'manual', auto_submit: true,
  })

  const selectedVersion = versions.find(v => v.id === selectedVersionId)

  // --- 数据加载 ---

  const loadProjects = useCallback(async () => {
    try {
      const { data } = await api.get('/eval/projects')
      setProjects(data)
      // 始终保证有选中的项目
      if (data.length > 0) {
        setSelectedProjectId(prev => (prev && data.some((p: EvalProject) => p.id === prev)) ? prev : data[0].id)
      }
    } catch { showError('加载项目失败') }
  }, [showError])

  const loadVersions = useCallback(async (projectId: number) => {
    try {
      const { data } = await api.get(`/eval/projects/${projectId}/versions`)
      setVersions(data)
      if (data.length > 0) {
        setSelectedVersionId(prev => (prev && data.some((v: EvalVersion) => v.id === prev)) ? prev : data[0].id)
      } else { setSelectedVersionId(null); setCases([]) }
    } catch { showError('加载版本失败') }
  }, [showError])

  const loadCases = useCallback(async (versionId: number) => {
    setLoading(true)
    try {
      const params: Record<string, string> = {}
      if (filterStatus) params.status = filterStatus
      const { data } = await api.get(`/eval/versions/${versionId}/cases`, { params })
      setCases(data)
    } catch { showError('加载用例失败') }
    finally { setLoading(false) }
  }, [filterStatus, showError])

  const loadPending = useCallback(async () => {
    if (!isAdmin) return
    try {
      const params = selectedProjectId ? { project_id: selectedProjectId } : {}
      const { data } = await api.get('/eval/reviews/pending', { params })
      setPendingCases(data)
    } catch { /* ignore */ }
  }, [isAdmin, selectedProjectId])

  useEffect(() => { loadProjects() }, [loadProjects])
  useEffect(() => { if (selectedProjectId) loadVersions(selectedProjectId) }, [selectedProjectId, loadVersions])
  useEffect(() => { if (selectedVersionId) loadCases(selectedVersionId) }, [selectedVersionId, loadCases])
  useEffect(() => { loadPending() }, [loadPending])

  // --- 创建操作 ---

  const handleCreateProject = async () => {
    try {
      const { data: newProject } = await api.post('/eval/projects', projectForm)
      showSuccess('项目创建成功')
      setShowProjectForm(false)
      setProjectForm({ code: '', name: '', description: '' })
      await loadProjects()
      // 自动选中新创建的项目
      setSelectedProjectId(newProject.id)
    } catch (e: any) { showError(e.response?.data?.detail || '创建失败') }
  }

  const handleCreateVersion = async () => {
    if (!selectedProjectId) return
    try {
      const { data: newVersion } = await api.post(`/eval/projects/${selectedProjectId}/versions`, {
        ...versionForm, copy_parent_cases: !!versionForm.parent_version_id,
      })
      showSuccess('版本创建成功')
      setShowVersionForm(false)
      setVersionForm({ version: '', title: '', changelog: '', parent_version_id: null })
      await loadVersions(selectedProjectId)
      // 自动选中新创建的版本
      setSelectedVersionId(newVersion.id)
    } catch (e: any) { showError(e.response?.data?.detail || '创建失败') }
  }

  const handleCreateCase = async () => {
    if (!selectedVersionId) return
    try {
      const chunks = caseForm.expected_chunks.split('\n').map(s => s.trim()).filter(Boolean)
      await api.post(`/eval/versions/${selectedVersionId}/cases`, {
        question: caseForm.question, ground_truth: caseForm.ground_truth, expected_chunks: chunks,
        category: caseForm.category, source: caseForm.source, auto_submit: caseForm.auto_submit,
      })
      showSuccess(caseForm.auto_submit ? '用例已提交审批' : '用例已保存为草稿')
      setShowCaseForm(false)
      setCaseForm({ question: '', ground_truth: '', expected_chunks: '', category: 'spec_inquiry', source: 'manual', auto_submit: true })
      loadCases(selectedVersionId); loadPending()
    } catch (e: any) { showError(e.response?.data?.detail || '创建失败') }
  }

  const handleSubmitCase = async (caseId: number) => {
    try {
      await api.post(`/eval/cases/${caseId}/submit`)
      showSuccess('已提交审批')
      if (selectedVersionId) loadCases(selectedVersionId); loadPending()
    } catch (e: any) { showError(e.response?.data?.detail || '提交失败') }
  }

  const handleReview = async (caseId: number, action: 'approve' | 'reject') => {
    try {
      await api.post(`/eval/cases/${caseId}/review`, { action })
      showSuccess(action === 'approve' ? '已通过' : '已驳回'); loadPending()
      if (selectedVersionId) loadCases(selectedVersionId)
    } catch (e: any) { showError(e.response?.data?.detail || '审批失败') }
  }

  const handlePublish = async () => {
    if (!selectedVersionId) return
    try {
      await api.post(`/eval/versions/${selectedVersionId}/publish`)
      showSuccess('版本已发布')
      if (selectedProjectId) loadVersions(selectedProjectId)
    } catch (e: any) { showError(e.response?.data?.detail || '发布失败') }
  }

  const statusBadge = (status: string) => {
    const colors: Record<string, string> = {
      draft: 'bg-gray-500/20 text-gray-400', pending_review: 'bg-yellow-500/20 text-yellow-400',
      approved: 'bg-green-500/20 text-green-400', rejected: 'bg-red-500/20 text-red-400', published: 'bg-blue-500/20 text-blue-400',
    }
    return <span className={cn('px-2 py-0.5 rounded text-xs', colors[status] || colors.draft)}>{STATUS_LABEL[status] || status}</span>
  }

  const categoryName = (id: string) => CATEGORIES.find(c => c.id === id)?.name || id

  return (
    <div className="flex-1 flex h-full overflow-hidden">
      {/* Left: Project + Version */}
      <div className="w-64 flex-shrink-0 border-r border-dark-700 flex flex-col">
        <div className="p-3 border-b border-dark-700">
          <div className="flex items-center justify-between mb-1">
            <label className="text-xs text-gray-500">产品线 / 项目</label>
            <button onClick={() => setShowProjectForm(true)} className="text-xs text-accent-primary hover:underline">+ 新建</button>
          </div>
          {projects.length > 0 ? (
            <select value={selectedProjectId ?? ''} onChange={e => setSelectedProjectId(Number(e.target.value))}
              className="w-full bg-dark-800 border border-dark-600 rounded-lg px-3 py-2 text-sm text-white">
              {projects.map(p => <option key={p.id} value={p.id}>{p.name} ({p.code})</option>)}
            </select>
          ) : (
            <button onClick={() => setShowProjectForm(true)}
              className="w-full bg-dark-800 border border-dark-600 border-dashed rounded-lg px-3 py-2 text-sm text-gray-500 hover:text-accent-primary hover:border-accent-primary/50 transition-colors">
              + 创建第一个项目
            </button>
          )}
        </div>

        <div className="p-3 flex items-center justify-between">
          <span className="text-xs text-gray-500 font-medium">版本列表</span>
          <button onClick={() => setShowVersionForm(true)}
            className={cn('p-1 rounded transition-colors', selectedProjectId ? 'text-accent-primary hover:bg-accent-primary/10' : 'text-gray-600 cursor-not-allowed')}
            disabled={!selectedProjectId}>
            <Plus size={16} />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-2 pb-2 space-y-1">
          {versions.map(v => (
            <button key={v.id} onClick={() => setSelectedVersionId(v.id)}
              className={cn('w-full text-left px-3 py-2.5 rounded-lg transition-colors',
                selectedVersionId === v.id ? 'bg-accent-primary/15 border border-accent-primary/30' : 'hover:bg-dark-800 border border-transparent')}>
              <div className="flex items-center justify-between">
                <span className="font-mono font-bold text-white text-sm">{v.version}</span>
                {statusBadge(v.status)}
              </div>
              <div className="text-xs text-gray-500 mt-1">
                {v.case_count} 条用例{v.changelog && <span className="ml-1 truncate">· {v.changelog}</span>}
              </div>
            </button>
          ))}
          {selectedProjectId && versions.length === 0 && (
            <button onClick={() => setShowVersionForm(true)}
              className="w-full text-center px-3 py-4 rounded-lg border border-dashed border-dark-600 text-xs text-gray-500 hover:text-accent-primary hover:border-accent-primary/50 transition-colors">
              + 创建第一个版本
            </button>
          )}
        </div>
      </div>

      {/* Center: Cases */}
      <div className="flex-1 flex flex-col overflow-hidden">
        {selectedVersion ? (
          <>
            <div className="px-4 py-3 border-b border-dark-700 flex items-center justify-between">
              <div>
                <span className="font-mono text-lg font-bold text-white">{selectedVersion.version}</span>
                <span className="ml-2 text-sm text-gray-500">{selectedVersion.title}</span>
                {selectedVersion.changelog && <p className="text-xs text-gray-600 mt-0.5">{selectedVersion.changelog}</p>}
              </div>
              <div className="flex items-center gap-2">
                <select value={filterStatus} onChange={e => setFilterStatus(e.target.value)}
                  className="bg-dark-800 border border-dark-600 rounded px-2 py-1 text-xs text-gray-300">
                  <option value="">全部状态</option>
                  <option value="draft">草稿</option>
                  <option value="pending_review">待审批</option>
                  <option value="approved">已通过</option>
                  <option value="rejected">已驳回</option>
                </select>
                {selectedVersion.status === 'draft' && (
                  <>
                    <button onClick={() => setShowCaseForm(true)}
                      className="px-3 py-1.5 text-sm bg-accent-primary/20 text-accent-primary hover:bg-accent-primary/30 rounded-lg flex items-center gap-1">
                      <Plus size={14} /> 新增用例
                    </button>
                    {isAdmin && (
                      <button onClick={handlePublish}
                        className="px-3 py-1.5 text-sm bg-green-600/20 text-green-400 hover:bg-green-600/30 rounded-lg flex items-center gap-1">
                        <Upload size={14} /> 发布版本
                      </button>
                    )}
                  </>
                )}
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-3">
              {loading ? <p className="text-gray-500 text-center py-8">加载中...</p>
                : cases.length === 0 ? (
                  <div className="text-center py-12">
                    <ClipboardCheck size={36} className="mx-auto mb-3 text-gray-700" />
                    <p className="text-gray-500 mb-2">暂无用例</p>
                    {selectedVersion.status === 'draft' && (
                      <button onClick={() => setShowCaseForm(true)}
                        className="px-4 py-2 text-sm bg-accent-primary/20 text-accent-primary hover:bg-accent-primary/30 rounded-lg">
                        <Plus size={14} className="inline mr-1" />新增第一条用例
                      </button>
                    )}
                  </div>
                )
                : cases.map(c => (
                  <div key={c.id} className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex-1 min-w-0">
                        <div className="flex items-center gap-2 mb-2">
                          {statusBadge(c.status)}
                          <span className="text-xs text-gray-500">{categoryName(c.category)}</span>
                          <span className="text-xs text-gray-600">· {SOURCES.find(s => s.id === c.source)?.name || c.source}</span>
                        </div>
                        <p className="text-sm text-white font-medium mb-1">Q: {c.question}</p>
                        <p className="text-sm text-gray-400 mb-2">A: {c.ground_truth}</p>
                        {c.expected_chunks?.length > 0 && (
                          <div className="text-xs text-gray-600">
                            <span className="text-gray-500">期望片段:</span>
                            {c.expected_chunks.map((chunk, i) => <p key={i} className="ml-2 truncate">· {chunk}</p>)}
                          </div>
                        )}
                        <div className="text-xs text-gray-600 mt-2">
                          {c.created_by} · {new Date(c.created_at).toLocaleDateString()}
                          {c.review_notes && <span className="text-red-400 ml-2">驳回: {c.review_notes}</span>}
                        </div>
                      </div>
                      <div className="flex flex-col gap-1">
                        {(c.status === 'draft' || c.status === 'rejected') && (
                          <button onClick={() => handleSubmitCase(c.id)} className="p-1.5 text-yellow-400 hover:bg-yellow-400/10 rounded" title="提交审批">
                            <Send size={14} />
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                ))
              }
            </div>
          </>
        ) : selectedProjectId ? (
          <div className="flex-1 flex items-center justify-center text-gray-600">
            <div className="text-center">
              <p className="mb-2">请选择或创建一个版本</p>
              <button onClick={() => setShowVersionForm(true)}
                className="px-4 py-2 text-sm bg-accent-primary/20 text-accent-primary hover:bg-accent-primary/30 rounded-lg">
                <Plus size={14} className="inline mr-1" />创建版本
              </button>
            </div>
          </div>
        ) : (
          <div className="flex-1 flex items-center justify-center text-gray-600">
            <div className="text-center">
              <ClipboardCheck size={48} className="mx-auto mb-3 opacity-30" />
              <p className="mb-3">请先创建项目开始使用</p>
              <button onClick={() => setShowProjectForm(true)}
                className="px-4 py-2 text-sm bg-accent-primary text-white rounded-lg hover:bg-accent-primary/90">
                <Plus size={14} className="inline mr-1" />创建项目
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Right: Pending Reviews */}
      {isAdmin && (
        <div className="w-72 flex-shrink-0 border-l border-dark-700 flex flex-col">
          <div className="px-4 py-3 border-b border-dark-700">
            <h3 className="text-sm font-medium text-white">待审批 ({pendingCases.length})</h3>
          </div>
          <div className="flex-1 overflow-y-auto p-3 space-y-2">
            {pendingCases.length === 0 ? <p className="text-xs text-gray-600 text-center py-4">暂无待审批</p>
              : pendingCases.map(c => (
                <div key={c.id} className="bg-dark-800 border border-dark-700 rounded-lg p-3">
                  <p className="text-xs text-white mb-1 line-clamp-2">{c.question}</p>
                  <p className="text-xs text-gray-500 mb-2 line-clamp-1">{c.ground_truth}</p>
                  <div className="flex items-center gap-1">
                    <button onClick={() => handleReview(c.id, 'approve')}
                      className="flex-1 py-1 text-xs bg-green-600/20 text-green-400 hover:bg-green-600/30 rounded flex items-center justify-center gap-1">
                      <CheckCircle2 size={12} /> 通过
                    </button>
                    <button onClick={() => handleReview(c.id, 'reject')}
                      className="flex-1 py-1 text-xs bg-red-600/20 text-red-400 hover:bg-red-600/30 rounded flex items-center justify-center gap-1">
                      <XCircle size={12} /> 驳回
                    </button>
                  </div>
                </div>
              ))
            }
          </div>
        </div>
      )}

      {/* Modals */}
      {showProjectForm && (
        <Modal title="新建项目" onClose={() => setShowProjectForm(false)}>
          <Field label="Code（英文标识，如 hot_rolling）"><input value={projectForm.code} onChange={e => setProjectForm({ ...projectForm, code: e.target.value })} className="input-field" placeholder="hot_rolling" /></Field>
          <Field label="名称"><input value={projectForm.name} onChange={e => setProjectForm({ ...projectForm, name: e.target.value })} className="input-field" placeholder="热轧" /></Field>
          <Field label="描述"><textarea value={projectForm.description} onChange={e => setProjectForm({ ...projectForm, description: e.target.value })} className="input-field h-20" placeholder="热轧钢卷业务知识库评测" /></Field>
          <button onClick={handleCreateProject} className="btn-primary w-full mt-2">创建</button>
        </Modal>
      )}

      {showVersionForm && (
        <Modal title="新建版本" onClose={() => setShowVersionForm(false)}>
          <Field label="版本号"><input value={versionForm.version} onChange={e => setVersionForm({ ...versionForm, version: e.target.value })} className="input-field font-mono" placeholder="V1.0" /></Field>
          <Field label="标题"><input value={versionForm.title} onChange={e => setVersionForm({ ...versionForm, title: e.target.value })} className="input-field" placeholder="V1.0 热轧钢卷基础评测" /></Field>
          <Field label="变更说明"><textarea value={versionForm.changelog} onChange={e => setVersionForm({ ...versionForm, changelog: e.target.value })} className="input-field h-16" placeholder="初始版本，包含 15 条钢卷销售评测用例" /></Field>
          <Field label="基于版本（可选，自动复制已通过用例）">
            <select value={versionForm.parent_version_id ?? ''} onChange={e => setVersionForm({ ...versionForm, parent_version_id: e.target.value ? Number(e.target.value) : null })} className="input-field">
              <option value="">不继承</option>
              {versions.map(v => <option key={v.id} value={v.id}>{v.version} ({v.case_count} 条)</option>)}
            </select>
          </Field>
          <button onClick={handleCreateVersion} className="btn-primary w-full mt-2 flex items-center justify-center gap-1"><GitBranch size={14} /> 创建版本</button>
        </Modal>
      )}

      {showCaseForm && (
        <Modal title="新增评测用例" onClose={() => setShowCaseForm(false)}>
          <Field label="用户问题 (question)"><textarea value={caseForm.question} onChange={e => setCaseForm({ ...caseForm, question: e.target.value })} className="input-field h-16" placeholder="DC01 厚度范围是多少？" /></Field>
          <Field label="标准答案 (ground_truth)"><textarea value={caseForm.ground_truth} onChange={e => setCaseForm({ ...caseForm, ground_truth: e.target.value })} className="input-field h-16" placeholder="0.3-3.0mm，宽度 800-1850mm" /></Field>
          <Field label="期望命中片段 (每行一条)"><textarea value={caseForm.expected_chunks} onChange={e => setCaseForm({ ...caseForm, expected_chunks: e.target.value })} className="input-field h-20 font-mono text-xs" placeholder="冷轧钢卷 DC01：厚度 0.3-3.0mm，宽度 800-1850mm..." /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="类别"><select value={caseForm.category} onChange={e => setCaseForm({ ...caseForm, category: e.target.value })} className="input-field">{CATEGORIES.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
            <Field label="来源"><select value={caseForm.source} onChange={e => setCaseForm({ ...caseForm, source: e.target.value })} className="input-field">{SOURCES.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
          </div>
          <label className="flex items-center gap-2 text-sm text-gray-400 mt-2">
            <input type="checkbox" checked={caseForm.auto_submit} onChange={e => setCaseForm({ ...caseForm, auto_submit: e.target.checked })} />
            创建后直接提交审批
          </label>
          <button onClick={handleCreateCase} className="btn-primary w-full mt-3">保存</button>
        </Modal>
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

function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
      <div className="bg-dark-800 border border-dark-600 rounded-2xl w-full max-w-md p-5 shadow-2xl">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-lg font-bold text-white">{title}</h3>
          <button onClick={onClose} className="text-gray-500 hover:text-white">✕</button>
        </div>
        <div className="space-y-3">{children}</div>
      </div>
    </div>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <div><label className="text-xs text-gray-500 mb-1 block">{label}</label>{children}</div>
}
