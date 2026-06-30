import { useState, useEffect, useCallback } from 'react'
import { MessageSquare, Plus, Archive, CheckCircle2, FileEdit, GitCompare, X } from 'lucide-react'
import { cn } from '../utils'
import { useToast } from '../contexts/ToastContext'
import { listPrompts, createPrompt, updatePrompt, activatePrompt, archivePrompt, comparePrompts, getPromptCategories, PromptVersion } from '../api'

const STATUS_CONFIG: Record<string, { label: string; color: string }> = {
  draft: { label: '草稿', color: 'bg-gray-500/20 text-gray-400' },
  active: { label: '活跃', color: 'bg-green-500/20 text-green-400' },
  archived: { label: '归档', color: 'bg-gray-500/20 text-gray-500' },
}

export default function PromptView() {
  const { showSuccess, showError } = useToast()

  const [prompts, setPrompts] = useState<PromptVersion[]>([])
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [categories, setCategories] = useState<string[]>([])
  const [filterCategory, setFilterCategory] = useState('')

  // Forms
  const [showCreate, setShowCreate] = useState(false)
  const [showCompare, setShowCompare] = useState(false)
  const [compareId2, setCompareId2] = useState<number | null>(null)
  const [compareResult, setCompareResult] = useState<any>(null)
  const [editingId, setEditingId] = useState<number | null>(null)

  const [form, setForm] = useState({
    version_name: '', category: 'default', prompt_content: '',
    description: '', changelog: '', auto_activate: true,
  })
  const [editContent, setEditContent] = useState('')

  const loadPrompts = useCallback(async () => {
    try {
      const params: any = {}
      if (filterCategory) params.category = filterCategory
      const data = await listPrompts(params)
      setPrompts(data)
      if (data.length > 0 && !selectedId) setSelectedId(data[0].id)
    } catch { showError('加载提示词失败') }
  }, [filterCategory, selectedId, showError])

  const loadCategories = useCallback(async () => {
    try { const cats = await getPromptCategories(); setCategories(cats) }
    catch { /* ignore */ }
  }, [])

  useEffect(() => { loadPrompts() }, [loadPrompts])
  useEffect(() => { loadCategories() }, [loadCategories])

  const handleCreate = async () => {
    try {
      await createPrompt(form)
      showSuccess('创建成功')
      setShowCreate(false)
      setForm({ version_name: '', category: 'default', prompt_content: '', description: '', changelog: '', auto_activate: true })
      loadPrompts()
    } catch (e: any) { showError(e.response?.data?.detail || '创建失败') }
  }

  const handleActivate = async (id: number) => {
    try { await activatePrompt(id); showSuccess('已激活'); loadPrompts() }
    catch (e: any) { showError(e.response?.data?.detail || '激活失败') }
  }

  const handleArchive = async (id: number) => {
    try { await archivePrompt(id); showSuccess('已归档'); loadPrompts() }
    catch (e: any) { showError(e.response?.data?.detail || '归档失败') }
  }

  const handleUpdate = async () => {
    if (!editingId) return
    try {
      await updatePrompt(editingId, { prompt_content: editContent })
      showSuccess('已更新')
      setEditingId(null)
      loadPrompts()
    } catch (e: any) { showError(e.response?.data?.detail || '更新失败') }
  }

  const handleCompare = async () => {
    if (!selectedId || !compareId2) return
    try {
      const result = await comparePrompts(selectedId, compareId2)
      setCompareResult(result)
    } catch (e: any) { showError(e.response?.data?.detail || '对比失败') }
  }

  const selected = prompts.find(p => p.id === selectedId)

  // Group prompts by category
  const grouped = prompts.reduce<Record<string, PromptVersion[]>>((acc, p) => {
    (acc[p.category] ||= []).push(p)
    return acc
  }, {})

  return (
    <div className="flex-1 flex flex-col h-full overflow-hidden bg-dark-950">
      {/* Header */}
      <div className="flex-shrink-0 px-6 py-3 border-b border-dark-700 flex items-center gap-3">
        <MessageSquare className="text-accent-primary" size={22} />
        <div>
          <h1 className="text-lg font-bold text-white">提示词管理</h1>
          <p className="text-[10px] text-gray-500">版本化提示词 · 支持对比和评测联动</p>
        </div>
      </div>

      <div className="flex-1 flex overflow-hidden">
        {/* Left panel */}
        <div className="w-72 flex-shrink-0 border-r border-dark-700 flex flex-col">
          <div className="p-3 border-b border-dark-700 space-y-2">
            <select value={filterCategory} onChange={e => setFilterCategory(e.target.value)}
              className="w-full bg-dark-800 border border-dark-600 rounded px-2 py-1 text-xs text-gray-300">
              <option value="">全部分类</option>
              {categories.map(c => <option key={c} value={c}>{c}</option>)}
            </select>
            <button onClick={() => setShowCreate(true)}
              className="w-full py-1.5 text-xs bg-accent-primary/20 text-accent-primary hover:bg-accent-primary/30 rounded flex items-center justify-center gap-1"
              title="创建提示词版本"
            >
              <Plus size={14} /> 新建版本
            </button>
          </div>

          <div className="flex-1 overflow-y-auto px-2 py-2 space-y-4">
            {Object.keys(grouped).length === 0 ? (
              <p className="text-xs text-gray-600 text-center py-4">暂无提示词版本</p>
            ) : Object.entries(grouped).map(([cat, items]) => (
              <div key={cat}>
                <span className="text-[10px] text-gray-500 uppercase px-2 tracking-wider">{cat}</span>
                <div className="mt-1 space-y-1">
                  {items.map(p => (
                    <button key={p.id} onClick={() => setSelectedId(p.id)}
                      className={cn('w-full text-left px-3 py-2 rounded-lg transition-colors',
                        selectedId === p.id ? 'bg-accent-primary/15 border border-accent-primary/30' : 'hover:bg-dark-800 border border-transparent')}>
                      <div className="flex items-center justify-between">
                        <span className="text-sm font-mono text-white">{p.version_name}</span>
                        <span className={cn('px-1.5 py-0.5 rounded text-[10px]', STATUS_CONFIG[p.status]?.color)}>
                          {STATUS_CONFIG[p.status]?.label || p.status}
                        </span>
                      </div>
                      <div className="text-[10px] text-gray-600 mt-0.5 truncate">{p.description || p.created_by}</div>
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Right: detail */}
        <div className="flex-1 overflow-y-auto p-6">
          {selected ? (
            <div className="max-w-3xl space-y-6">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-xl font-bold text-white font-mono">{selected.version_name}</h2>
                  <p className="text-sm text-gray-400">
                    {selected.category} · {STATUS_CONFIG[selected.status]?.label || selected.status}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {selected.status !== 'archived' && (
                    <button onClick={() => { setEditingId(selected.id); setEditContent(selected.prompt_content) }}
                      className="px-3 py-1.5 text-xs bg-blue-600/20 text-blue-400 hover:bg-blue-600/30 rounded flex items-center gap-1">
                      <FileEdit size={12} /> 编辑
                    </button>
                  )}
                  {selected.status !== 'active' && (
                    <button onClick={() => handleActivate(selected.id)}
                      className="px-3 py-1.5 text-xs bg-green-600/20 text-green-400 hover:bg-green-600/30 rounded flex items-center gap-1">
                      <CheckCircle2 size={12} /> 激活
                    </button>
                  )}
                  {selected.status !== 'archived' && (
                    <button onClick={() => handleArchive(selected.id)}
                      className="px-3 py-1.5 text-xs bg-gray-600/20 text-gray-400 hover:bg-gray-600/30 rounded flex items-center gap-1">
                      <Archive size={12} /> 归档
                    </button>
                  )}
                  <button onClick={() => setShowCompare(true)}
                    className="px-3 py-1.5 text-xs bg-accent-primary/20 text-accent-primary hover:bg-accent-primary/30 rounded flex items-center gap-1">
                    <GitCompare size={12} /> 对比
                  </button>
                </div>
              </div>

              {selected.description && (
                <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
                  <p className="text-sm text-gray-300">{selected.description}</p>
                </div>
              )}

              {/* Prompt content */}
              <div className="bg-dark-800/50 border border-dark-700 rounded-xl overflow-hidden">
                <div className="px-4 py-2 border-b border-dark-700 flex items-center justify-between">
                  <span className="text-xs text-gray-500 font-mono">Prompt Content</span>
                  <span className="text-[10px] text-gray-600">{selected.prompt_content.length} 字符</span>
                </div>
                {editingId === selected.id ? (
                  <div className="p-4 space-y-3">
                    <textarea value={editContent} onChange={e => setEditContent(e.target.value)}
                      className="w-full bg-dark-900 border border-dark-600 rounded-lg p-3 text-sm text-gray-200 font-mono h-72 resize-none" />
                    <div className="flex items-center gap-2">
                      <button onClick={handleUpdate} className="px-3 py-1.5 text-xs bg-accent-primary text-white rounded">保存</button>
                      <button onClick={() => setEditingId(null)} className="px-3 py-1.5 text-xs text-gray-400 hover:text-white rounded">取消</button>
                    </div>
                  </div>
                ) : (
                  <pre className="p-4 text-xs text-gray-300 overflow-auto max-h-80 whitespace-pre-wrap font-mono">{selected.prompt_content}</pre>
                )}
              </div>

              {selected.changelog && (
                <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
                  <h3 className="text-sm font-medium text-white mb-2">变更日志</h3>
                  <pre className="text-xs text-gray-400 whitespace-pre-wrap">{selected.changelog}</pre>
                </div>
              )}

              <div className="text-xs text-gray-600">
                创建者: {selected.created_by} · {new Date(selected.created_at).toLocaleString()}
                {selected.updated_at && ` · 更新: ${new Date(selected.updated_at).toLocaleString()}`}
              </div>
            </div>
          ) : (
            <div className="flex-1 flex items-center justify-center text-gray-600">
              <div className="text-center">
                <MessageSquare size={48} className="mx-auto mb-3 opacity-30" />
                <p>选择或创建提示词版本</p>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Create Modal */}
      {showCreate && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
          <div className="bg-dark-800 border border-dark-600 rounded-2xl w-full max-w-lg p-5 shadow-2xl">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-bold text-white">新建提示词版本</h3>
              <button onClick={() => setShowCreate(false)}><X size={18} className="text-gray-500 hover:text-white" /></button>
            </div>
            <div className="space-y-3">
              <Field label="版本名称"><input value={form.version_name} onChange={e => setForm({ ...form, version_name: e.target.value })} className="inp" placeholder="V1.0" /></Field>
              <Field label="分类"><input value={form.category} onChange={e => setForm({ ...form, category: e.target.value })} className="inp" placeholder="default" /></Field>
              <Field label="描述"><input value={form.description} onChange={e => setForm({ ...form, description: e.target.value })} className="inp" placeholder="版本描述" /></Field>
              <Field label="变更日志"><textarea value={form.changelog} onChange={e => setForm({ ...form, changelog: e.target.value })} className="inp h-16" placeholder="做了什么修改" /></Field>
              <Field label="提示词内容">
                <textarea value={form.prompt_content} onChange={e => setForm({ ...form, prompt_content: e.target.value })}
                  className="inp h-48 font-mono text-xs" placeholder="系统提示词..." />
              </Field>
              <label className="flex items-center gap-2 text-xs text-gray-400">
                <input type="checkbox" checked={form.auto_activate} onChange={e => setForm({ ...form, auto_activate: e.target.checked })}
                  className="w-3 h-3 rounded accent-accent-primary" /> 创建后立即激活
              </label>
              <button onClick={handleCreate} className="btn w-full flex items-center justify-center gap-1">
                <Plus size={14} /> 创建
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Compare Modal */}
      {showCompare && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
          <div className="bg-dark-800 border border-dark-600 rounded-2xl w-full max-w-3xl p-5 shadow-2xl max-h-[80vh] overflow-y-auto">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-lg font-bold text-white flex items-center gap-2"><GitCompare size={18} /> 版本对比</h3>
              <button onClick={() => { setShowCompare(false); setCompareResult(null) }}><X size={18} className="text-gray-500 hover:text-white" /></button>
            </div>
            <div className="flex items-center gap-3 mb-4">
              <span className="text-sm text-gray-400">{selected?.version_name}</span>
              <span className="text-gray-600">vs</span>
              <select value={compareId2 ?? ''} onChange={e => setCompareId2(e.target.value ? Number(e.target.value) : null)}
                className="bg-dark-700 border border-dark-600 rounded px-2 py-1 text-sm text-gray-200">
                <option value="">选择对比版本</option>
                {prompts.filter(p => p.id !== selectedId).map(p => (
                  <option key={p.id} value={p.id}>{p.version_name} ({p.category})</option>
                ))}
              </select>
              <button onClick={handleCompare} className="px-3 py-1 text-xs bg-accent-primary/20 text-accent-primary rounded">对比</button>
            </div>
            {compareResult && (
              <div>
                {compareResult.same ? (
                  <p className="text-sm text-green-400 mb-2">两个版本内容完全相同</p>
                ) : (
                  <pre className="text-xs text-gray-300 bg-dark-900 rounded-lg p-4 overflow-auto max-h-96 whitespace-pre-wrap font-mono">{compareResult.diff}</pre>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      <style>{`
        .inp { width: 100%; background: #1e1e2e; border: 1px solid #3b3b4f; border-radius: 0.5rem; padding: 0.5rem 0.75rem; font-size: 0.875rem; color: white; outline: none; }
        .inp:focus { border-color: rgba(99,102,241,0.5); }
        .btn { padding: 0.5rem 1rem; background: #6366f1; color: white; border-radius: 0.5rem; font-size: 0.875rem; font-weight: 500; }
        .btn:hover { background: #5558e6; }
      `}</style>
    </div>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <div><label className="text-xs text-gray-500 mb-1 block">{label}</label>{children}</div>
}
