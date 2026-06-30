import { useState, useEffect, useCallback } from 'react'
import { AlertTriangle, ChevronDown, ChevronRight, CheckCircle2, ArrowRightLeft, Send, RefreshCw } from 'lucide-react'
import { cn } from '../../utils'
import { useToast } from '../../contexts/ToastContext'
import api, {
  BadcaseDetail, BadcaseStats, EvalTaskDetail, listEvalTasks, listBadcases,
  getBadcaseStats, reviewBadcase, batchReviewBadcases, promoteBadcases,
} from '../../api'

const METRIC_LABELS: Record<string, string> = {
  faithfulness: '忠实度', answer_relevancy: '答案相关性', context_relevancy: '上下文相关性',
  context_precision: '上下文精确度', answer_correctness: '答案正确性', answer_similarity: '答案相似度',
}
const METRIC_KEYS = Object.keys(METRIC_LABELS)

const ROOT_CAUSE_LABELS: Record<string, string> = {
  prompt_issue: '提示词问题',
  chunking_issue: '切片策略问题',
  retrieval_issue: '检索策略问题',
  indexing_issue: '向量化/索引问题',
  kb_missing_answer: '知识库缺失答案',
  false_positive: '误判',
}

function scoreColor(v?: number | null) {
  if (v == null) return 'text-gray-600'
  if (v < 0.4) return 'text-red-400'
  if (v < 0.7) return 'text-yellow-400'
  return 'text-green-400'
}

interface VersionOption { id: number; version: string; title?: string; project_name?: string }

export default function BadcasePanel() {
  const { showSuccess, showError } = useToast()

  // Task selection
  const [tasks, setTasks] = useState<EvalTaskDetail[]>([])
  const [selectedTaskId, setSelectedTaskId] = useState<number | null>(null)

  // Filters
  const [threshold, setThreshold] = useState(0.6)
  const [minMetrics, setMinMetrics] = useState(3)
  const [filterRootCause, setFilterRootCause] = useState('')
  const [filterReviewed, setFilterReviewed] = useState<string>('')

  // Data
  const [badcases, setBadcases] = useState<BadcaseDetail[]>([])
  const [stats, setStats] = useState<BadcaseStats | null>(null)
  const [loading, setLoading] = useState(false)

  // UI
  const [expandedId, setExpandedId] = useState<number | null>(null)
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set())
  const [showPromoteModal, setShowPromoteModal] = useState(false)
  const [versions, setVersions] = useState<VersionOption[]>([])
  const [targetVersionId, setTargetVersionId] = useState<number | null>(null)

  // Inline editing
  const [editingId, setEditingId] = useState<number | null>(null)
  const [editRootCause, setEditRootCause] = useState('')
  const [editFalsePositive, setEditFalsePositive] = useState(false)
  const [editNotes, setEditNotes] = useState('')
  const [editFix, setEditFix] = useState('')

  // Load completed/running tasks
  const loadTasks = useCallback(async () => {
    try {
      const all = await listEvalTasks({})
      const filtered = all.filter(t => t.status === 'completed' || t.status === 'running')
      setTasks(filtered)
      if (filtered.length > 0 && !selectedTaskId) setSelectedTaskId(filtered[0].id)
    } catch { showError('加载任务列表失败') }
  }, [selectedTaskId, showError])

  // Load badcases for selected task
  const loadBadcases = useCallback(async () => {
    if (!selectedTaskId) return
    setLoading(true)
    try {
      const params: any = { threshold, min_metrics: minMetrics }
      if (filterRootCause) params.root_cause = filterRootCause
      if (filterReviewed === 'reviewed') params.reviewed = true
      if (filterReviewed === 'unreviewed') params.reviewed = false
      const [data, s] = await Promise.all([
        listBadcases(selectedTaskId, params),
        getBadcaseStats(selectedTaskId, threshold),
      ])
      setBadcases(data)
      setStats(s)
    } catch { showError('加载 Badcase 失败') }
    finally { setLoading(false) }
  }, [selectedTaskId, threshold, minMetrics, filterRootCause, filterReviewed, showError])

  useEffect(() => { loadTasks() }, [loadTasks])
  useEffect(() => { loadBadcases() }, [loadBadcases])

  const handleReview = async (id: number) => {
    try {
      await reviewBadcase(id, {
        root_cause: editRootCause || undefined,
        is_false_positive: editFalsePositive,
        reviewer_notes: editNotes || undefined,
        fix_suggestion: editFix || undefined,
      })
      showSuccess('已保存')
      setEditingId(null)
      loadBadcases()
    } catch { showError('保存失败') }
  }

  const handleBatchReview = async (root_cause: string) => {
    if (selectedIds.size === 0) return
    try {
      await batchReviewBadcases({ result_ids: Array.from(selectedIds), root_cause })
      showSuccess(`已批量标记 ${selectedIds.size} 条`)
      setSelectedIds(new Set())
      loadBadcases()
    } catch { showError('批量操作失败') }
  }

  const handlePromote = async () => {
    if (!targetVersionId || selectedIds.size === 0) return
    try {
      const result = await promoteBadcases({
        result_ids: Array.from(selectedIds),
        target_version_id: targetVersionId,
      })
      showSuccess(`已回流 ${result.promoted} 条用例`)
      if (result.errors.length > 0) showError(`${result.errors.length} 条失败`)
      setShowPromoteModal(false)
      setSelectedIds(new Set())
      loadBadcases()
    } catch { showError('回流失败') }
  }

  const openPromoteModal = async () => {
    // Load versions for the task's project
    const task = tasks.find(t => t.id === selectedTaskId)
    if (!task) return
    try {
      const { data } = await api.get(`/eval/projects/${task.project_id}/versions`)
      setVersions(data)
      setTargetVersionId(null)
      setShowPromoteModal(true)
    } catch { showError('加载版本列表失败') }
  }

  const toggleSelect = (id: number) => {
    setSelectedIds(prev => {
      const next = new Set(prev)
      next.has(id) ? next.delete(id) : next.add(id)
      return next
    })
  }

  const startInlineEdit = (b: BadcaseDetail) => {
    setEditingId(b.id)
    setEditRootCause(b.root_cause || '')
    setEditFalsePositive(b.is_false_positive || false)
    setEditNotes(b.reviewer_notes || '')
    setEditFix(b.fix_suggestion || '')
  }

  return (
    <div className="flex-1 flex h-full overflow-hidden">
      {/* Left: Task selector + stats */}
      <div className="w-72 flex-shrink-0 border-r border-dark-700 flex flex-col">
        {/* Task selector */}
        <div className="p-3 border-b border-dark-700">
          <span className="text-xs text-gray-500 block mb-1">选择评测任务</span>
          <select value={selectedTaskId ?? ''} onChange={e => setSelectedTaskId(e.target.value ? Number(e.target.value) : null)}
            className="w-full bg-dark-800 border border-dark-600 rounded px-2 py-1.5 text-xs text-gray-300">
            {tasks.map(t => (
              <option key={t.id} value={t.id}>{t.task_name} ({t.status})</option>
            ))}
          </select>
        </div>

        {/* Filters */}
        <div className="p-3 border-b border-dark-700 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs text-gray-500">阈值: {threshold}</span>
            <input type="range" min="0" max="1" step="0.05" value={threshold}
              onChange={e => setThreshold(parseFloat(e.target.value))}
              className="w-24 h-1 accent-accent-primary" />
          </div>
          <div>
            <span className="text-xs text-gray-500">最低指标数</span>
            <select value={minMetrics} onChange={e => setMinMetrics(Number(e.target.value))}
              className="w-full mt-1 bg-dark-800 border border-dark-600 rounded px-2 py-1 text-xs text-gray-300">
              {[1, 2, 3, 4, 5, 6].map(n => <option key={n} value={n}>≥ {n} 个指标低于阈值</option>)}
            </select>
          </div>
          <div>
            <span className="text-xs text-gray-500">根因筛选</span>
            <select value={filterRootCause} onChange={e => setFilterRootCause(e.target.value)}
              className="w-full mt-1 bg-dark-800 border border-dark-600 rounded px-2 py-1 text-xs text-gray-300">
              <option value="">全部</option>
              {Object.entries(ROOT_CAUSE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </div>
          <div>
            <span className="text-xs text-gray-500">审核状态</span>
            <select value={filterReviewed} onChange={e => setFilterReviewed(e.target.value)}
              className="w-full mt-1 bg-dark-800 border border-dark-600 rounded px-2 py-1 text-xs text-gray-300">
              <option value="">全部</option>
              <option value="reviewed">已审核</option>
              <option value="unreviewed">未审核</option>
            </select>
          </div>
          <button onClick={loadBadcases} className="w-full py-1.5 text-xs bg-dark-800 text-gray-400 hover:text-white rounded flex items-center justify-center gap-1">
            <RefreshCw size={12} /> 刷新
          </button>
        </div>

        {/* Stats */}
        {stats && (
          <div className="p-3 border-b border-dark-700 space-y-1 text-xs">
            <div className="flex justify-between"><span className="text-gray-500">Badcase 总数</span><span className="text-white">{stats.total_badcases}</span></div>
            <div className="flex justify-between"><span className="text-gray-500">已审核</span><span className="text-green-400">{stats.reviewed_count}</span></div>
            <div className="flex justify-between"><span className="text-gray-500">未审核</span><span className="text-yellow-400">{stats.unreviewed_count}</span></div>
            <div className="flex justify-between"><span className="text-gray-500">误判</span><span className="text-blue-400">{stats.false_positive_count}</span></div>
            <div className="mt-2 pt-2 border-t border-dark-700">
              <span className="text-gray-500 block mb-1">根因分布</span>
              {Object.entries(stats.root_cause_distribution).length === 0
                ? <span className="text-gray-600">暂无标注</span>
                : Object.entries(stats.root_cause_distribution).map(([key, count]) => (
                  <div key={key} className="flex justify-between">
                    <span className="text-gray-400">{ROOT_CAUSE_LABELS[key] || key}</span>
                    <span className="text-white">{count as number}</span>
                  </div>
                ))
              }
            </div>
            {/* Simple bar chart */}
            {Object.keys(stats.root_cause_distribution).length > 0 && (
              <div className="flex h-3 rounded-full overflow-hidden mt-1 bg-dark-600">
                {Object.entries(stats.root_cause_distribution).map(([key, count]) => {
                  const pct = ((count as number) / stats.total_badcases) * 100
                  const colors: Record<string, string> = {
                    prompt_issue: 'bg-purple-500', chunking_issue: 'bg-blue-500',
                    retrieval_issue: 'bg-cyan-500', indexing_issue: 'bg-teal-500',
                    kb_missing_answer: 'bg-orange-500', false_positive: 'bg-gray-500',
                  }
                  return <div key={key} style={{ width: `${pct}%` }} className={cn('h-full', colors[key] || 'bg-gray-500')} title={`${ROOT_CAUSE_LABELS[key]}: ${count}`} />
                })}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Right: Badcase list */}
      <div className="flex-1 flex flex-col overflow-hidden">
        {/* Toolbar */}
        {selectedIds.size > 0 && (
          <div className="px-4 py-2 border-b border-dark-700 bg-accent-primary/10 flex items-center justify-between">
            <span className="text-xs text-accent-primary">已选 {selectedIds.size} 条</span>
            <div className="flex items-center gap-2">
              {Object.entries(ROOT_CAUSE_LABELS).map(([k, v]) => (
                <button key={k} onClick={() => handleBatchReview(k)}
                  className="text-xs px-2 py-1 rounded bg-dark-700 text-gray-300 hover:bg-dark-600 hover:text-white">
                  {v}
                </button>
              ))}
              <button onClick={openPromoteModal}
                className="text-xs px-2 py-1 rounded bg-accent-primary/30 text-accent-primary hover:bg-accent-primary/40 flex items-center gap-1">
                <Send size={12} /> 升级为用例
              </button>
            </div>
          </div>
        )}

        {/* Content */}
        <div className="flex-1 overflow-y-auto p-4 space-y-2">
          {loading ? <p className="text-gray-500 text-center py-8">加载中...</p>
            : badcases.length === 0 ? (
              <div className="text-center py-12">
                <AlertTriangle size={40} className="mx-auto mb-3 text-gray-700" />
                <p className="text-gray-600">暂无 Badcase</p>
                <p className="text-xs text-gray-700 mt-1">降低阈值或调整筛选条件</p>
              </div>
            )
            : badcases.map(b => {
              const isExpanded = expandedId === b.id
              const isEditing = editingId === b.id
              const hasReview = !!b.reviewed_at
              return (
                <div key={b.id} className={cn(
                  'border rounded-xl overflow-hidden',
                  hasReview ? 'border-blue-800/30 bg-blue-900/10' : 'border-dark-700 bg-dark-800/30',
                )}>
                  {/* Summary row */}
                  <div className="px-4 py-3 flex items-center gap-3">
                    <input type="checkbox" checked={selectedIds.has(b.id)} onChange={() => toggleSelect(b.id)}
                      className="w-3.5 h-3.5 rounded accent-accent-primary" />
                    <button onClick={() => setExpandedId(isExpanded ? null : b.id)} className="text-gray-500">
                      {isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                    </button>

                    {/* Question preview */}
                    <div className="flex-1 min-w-0">
                      <span className="text-sm text-white truncate block">{b.question || `Case #${b.case_id}`}</span>
                      <span className="text-xs text-gray-600">{b.category}</span>
                    </div>

                    {/* Score heat strips */}
                    <div className="flex items-center gap-1">
                      {METRIC_KEYS.map(k => {
                        const v = b.scores?.[k]
                        return (
                          <div key={k} className="w-8 h-6 flex flex-col items-center justify-center rounded"
                            title={`${METRIC_LABELS[k]}: ${v != null ? v.toFixed(3) : '-'}`}>
                            <span className={cn('text-[10px] font-mono', scoreColor(v))}>
                              {v != null ? v.toFixed(2) : '-'}
                            </span>
                          </div>
                        )
                      })}
                    </div>

                    {/* Root cause badge */}
                    <div className="flex items-center gap-2">
                      {b.root_cause && (
                        <span className={cn('text-xs px-1.5 py-0.5 rounded',
                          b.root_cause === 'false_positive' ? 'bg-gray-500/20 text-gray-400' : 'bg-accent-primary/20 text-accent-primary')}>
                          {ROOT_CAUSE_LABELS[b.root_cause] || b.root_cause}
                        </span>
                      )}
                      {b.is_false_positive && <span title="误判"><CheckCircle2 size={14} className="text-blue-400" /></span>}
                      {hasReview && <span title="已审核"><CheckCircle2 size={14} className="text-green-400" /></span>}
                      <span className="text-[10px] text-gray-600">avg {b.avg_score.toFixed(3)}</span>
                    </div>

                    {/* Edit button */}
                    <button onClick={() => startInlineEdit(b)}
                      className="text-xs text-gray-500 hover:text-accent-primary px-2 py-1 rounded hover:bg-dark-700">
                      {isEditing ? '取消' : '标注'}
                    </button>
                  </div>

                  {/* Inline edit */}
                  {isEditing && (
                    <div className="px-4 pb-4 border-t border-dark-700/50 pt-3 space-y-2">
                      <div className="flex items-center gap-4">
                        <div className="flex-1">
                          <span className="text-xs text-gray-500">根因分类</span>
                          <select value={editRootCause} onChange={e => setEditRootCause(e.target.value)}
                            className="w-full mt-1 bg-dark-800 border border-dark-600 rounded px-2 py-1 text-xs text-gray-300">
                            <option value="">选择根因</option>
                            {Object.entries(ROOT_CAUSE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                          </select>
                        </div>
                        <label className="flex items-center gap-1 text-xs text-gray-400 pt-4">
                          <input type="checkbox" checked={editFalsePositive} onChange={e => setEditFalsePositive(e.target.checked)}
                            className="w-3 h-3 rounded accent-accent-primary" /> 误判
                        </label>
                      </div>
                      <div>
                        <span className="text-xs text-gray-500">审核备注</span>
                        <textarea value={editNotes} onChange={e => setEditNotes(e.target.value)}
                          className="w-full mt-1 bg-dark-800 border border-dark-600 rounded px-2 py-1 text-xs text-gray-300 h-14 resize-none"
                          placeholder="补充说明..." />
                      </div>
                      <div>
                        <span className="text-xs text-gray-500">修复建议</span>
                        <textarea value={editFix} onChange={e => setEditFix(e.target.value)}
                          className="w-full mt-1 bg-dark-800 border border-dark-600 rounded px-2 py-1 text-xs text-gray-300 h-14 resize-none"
                          placeholder="如何修正这个答案？" />
                      </div>
                      <button onClick={() => handleReview(b.id)}
                        className="px-3 py-1 text-xs bg-accent-primary text-white rounded hover:bg-accent-primary/80">
                        保存标注
                      </button>
                    </div>
                  )}

                  {/* Expanded detail */}
                  {isExpanded && (
                    <div className="px-4 pb-4 border-t border-dark-700/50">
                      <div className="grid grid-cols-3 gap-2 mt-3">
                        {METRIC_KEYS.map(k => {
                          const v = b.scores?.[k]
                          return (
                            <div key={k} className="flex items-center justify-between text-xs">
                              <span className={cn('text-gray-500', v != null && v < threshold && 'text-red-400')}>
                                {METRIC_LABELS[k]}
                              </span>
                              <span className={cn('font-mono', scoreColor(v))}>
                                {v != null ? v.toFixed(4) : '-'}
                              </span>
                            </div>
                          )
                        })}
                      </div>

                      {b.ground_truth && (
                        <div className="mt-3">
                          <span className="text-xs text-gray-500">标准答案</span>
                          <p className="text-xs text-gray-300 mt-1 bg-dark-800/50 rounded p-2">{b.ground_truth}</p>
                        </div>
                      )}

                      {b.generated_answer && b.generated_answer !== b.ground_truth && (
                        <div className="mt-3">
                          <span className="text-xs text-gray-500">生成答案</span>
                          <p className="text-xs text-gray-300 mt-1 bg-dark-800/50 rounded p-2">{b.generated_answer}</p>
                        </div>
                      )}

                      {b.retrieved_chunks && b.retrieved_chunks.length > 0 && (
                        <div className="mt-3">
                          <span className="text-xs text-gray-500">检索片段 ({b.retrieved_chunks.length})</span>
                          {b.retrieved_chunks.slice(0, 5).map((chunk, i) => (
                            <p key={i} className="text-xs text-gray-400 mt-1 bg-dark-800/50 rounded p-2 line-clamp-2">{chunk}</p>
                          ))}
                        </div>
                      )}

                      {b.error_message && (
                        <div className="mt-3">
                          <span className="text-xs text-red-400">错误</span>
                          <p className="text-xs text-red-300 mt-1 bg-red-900/20 rounded p-2">{b.error_message}</p>
                        </div>
                      )}

                      {b.reviewer_notes && (
                        <div className="mt-3">
                          <span className="text-xs text-gray-500">审核备注</span>
                          <p className="text-xs text-gray-300 mt-1 bg-dark-800/50 rounded p-2">{b.reviewer_notes}</p>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )
            })
          }
        </div>
      </div>

      {/* Promote Modal */}
      {showPromoteModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
          <div className="bg-dark-800 border border-dark-600 rounded-2xl w-full max-w-md p-5 shadow-2xl">
            <h3 className="text-lg font-bold text-white mb-4 flex items-center gap-2">
              <ArrowRightLeft size={18} className="text-accent-primary" /> 回流 Badcase 为测试用例
            </h3>
            <p className="text-sm text-gray-400 mb-3">
              将选中的 {selectedIds.size} 条 Badcase 复制为目标版本的测试用例，来源标记为「Badcase 回流」。
            </p>
            <div className="space-y-3">
              <div>
                <label className="text-xs text-gray-500 mb-1 block">目标版本</label>
                <select value={targetVersionId ?? ''} onChange={e => setTargetVersionId(e.target.value ? Number(e.target.value) : null)}
                  className="w-full bg-dark-700 border border-dark-600 rounded-lg px-3 py-2 text-sm text-gray-200">
                  <option value="">选择版本</option>
                  {versions.map(v => <option key={v.id} value={v.id}>{v.version} — {v.title || v.project_name}</option>)}
                </select>
              </div>
              <button onClick={handlePromote} disabled={!targetVersionId || selectedIds.size === 0}
                className="w-full py-2 text-sm bg-accent-primary text-white rounded-lg disabled:opacity-30 flex items-center justify-center gap-1">
                <Send size={14} /> 确认回流
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
