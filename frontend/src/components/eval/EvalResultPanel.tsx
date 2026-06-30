import { useState, useEffect, useCallback } from 'react'
import { ChevronDown, ChevronRight, AlertTriangle } from 'lucide-react'
import { cn } from '../../utils'
import { useToast } from '../../contexts/ToastContext'
import api from '../../api'

interface TaskBrief { id: number; task_name: string; status: string }

interface EvalResult {
  id: number; task_id: number; case_id: number;
  faithfulness?: number; answer_relevancy?: number; context_relevancy?: number;
  context_precision?: number; answer_correctness?: number; answer_similarity?: number;
  retrieved_chunks?: string[]; generated_answer?: string; latency_ms?: number;
  error_message?: string; created_at: string;
  // 关联的用例信息（前端拼接）
  question?: string; category?: string;
}

const METRIC_LABELS: Record<string, string> = {
  faithfulness: '忠实度', answer_relevancy: '答案相关性', context_relevancy: '上下文相关性',
  context_precision: '上下文精确度', answer_correctness: '答案正确性', answer_similarity: '答案相似度',
}
const METRIC_KEYS = Object.keys(METRIC_LABELS)

function scoreColor(v?: number | null) {
  if (v == null) return 'text-gray-600'
  if (v < 0.4) return 'text-red-400'
  if (v < 0.7) return 'text-yellow-400'
  return 'text-green-400'
}

function scoreBg(v?: number | null) {
  if (v == null) return 'bg-gray-600/20'
  if (v < 0.4) return 'bg-red-500/20'
  if (v < 0.7) return 'bg-yellow-500/20'
  return 'bg-green-500/20'
}

export default function EvalResultPanel() {
  const { showError } = useToast()
  const [tasks, setTasks] = useState<TaskBrief[]>([])
  const [selectedTaskId, setSelectedTaskId] = useState<number | null>(null)
  const [results, setResults] = useState<EvalResult[]>([])
  const [progress, setProgress] = useState<any>(null)
  const [loading, setLoading] = useState(false)
  const [expandedId, setExpandedId] = useState<number | null>(null)
  const [categoryFilter, setCategoryFilter] = useState('')

  const loadTasks = useCallback(async () => {
    try {
      const { data } = await api.get('/eval/tasks', { params: { status: 'completed' } })
      // 也包含 running 的
      const { data: running } = await api.get('/eval/tasks', { params: { status: 'running' } })
      const all = [...data, ...running].sort((a: any, b: any) => b.id - a.id)
      setTasks(all)
      if (all.length > 0 && !selectedTaskId) setSelectedTaskId(all[0].id)
    } catch { showError('加载任务列表失败') }
  }, [selectedTaskId, showError])

  const loadResults = useCallback(async () => {
    if (!selectedTaskId) return
    setLoading(true)
    try {
      const params: any = {}
      if (categoryFilter) params.category = categoryFilter
      const { data } = await api.get(`/eval/tasks/${selectedTaskId}/results`, { params })
      setResults(data)
    } catch { showError('加载结果失败') }
    finally { setLoading(false) }
  }, [selectedTaskId, categoryFilter, showError])

  const loadProgress = useCallback(async () => {
    if (!selectedTaskId) return
    try {
      const { data } = await api.get(`/eval/tasks/${selectedTaskId}/progress`)
      setProgress(data)
    } catch { /* ignore */ }
  }, [selectedTaskId])

  useEffect(() => { loadTasks() }, [loadTasks])
  useEffect(() => { loadResults(); loadProgress() }, [selectedTaskId, loadResults, loadProgress])

  // 自动刷新 running 状态
  useEffect(() => {
    const task = tasks.find(t => t.id === selectedTaskId)
    if (!task || task.status !== 'running') return
    const timer = setInterval(() => { loadResults(); loadProgress() }, 3000)
    return () => clearInterval(timer)
  }, [tasks, selectedTaskId, loadResults, loadProgress])

  return (
    <div className="flex-1 flex h-full overflow-hidden">
      {/* Left: Task selector */}
      <div className="w-64 flex-shrink-0 border-r border-dark-700 flex flex-col">
        <div className="p-3 border-b border-dark-700 space-y-2">
          <span className="text-xs text-gray-500 block">选择任务</span>
          <select value={categoryFilter} onChange={e => setCategoryFilter(e.target.value)}
            className="w-full bg-dark-800 border border-dark-600 rounded px-2 py-1 text-xs text-gray-300">
            <option value="">全部分类</option>
            <option value="spec_inquiry">规格咨询</option>
            <option value="process_inquiry">工艺咨询</option>
            <option value="out_of_scope">超范围</option>
            <option value="price_inquiry">价格咨询</option>
            <option value="other">其他</option>
          </select>
        </div>
        <div className="flex-1 overflow-y-auto px-2 py-2 space-y-1">
          {tasks.map(t => (
            <button key={t.id} onClick={() => setSelectedTaskId(t.id)}
              className={cn('w-full text-left px-3 py-2.5 rounded-lg transition-colors',
                selectedTaskId === t.id ? 'bg-accent-primary/15 border border-accent-primary/30' : 'hover:bg-dark-800 border border-transparent')}>
              <span className="text-sm text-white">{t.task_name}</span>
              <span className={cn('ml-2 text-xs', t.status === 'running' ? 'text-yellow-400' : 'text-green-400')}>
                {t.status === 'running' ? '运行中' : '已完成'}
              </span>
            </button>
          ))}
          {tasks.length === 0 && <p className="text-xs text-gray-600 text-center py-4">暂无可查看的任务</p>}
        </div>
      </div>

      {/* Right: Results table */}
      <div className="flex-1 flex flex-col overflow-hidden">
        {selectedTaskId ? (
          <>
            {/* Progress bar */}
            {progress && progress.status === 'running' && (
              <div className="px-4 py-2 border-b border-dark-700 bg-dark-800/30">
                <div className="flex items-center justify-between mb-1">
                  <span className="text-xs text-gray-400">进度: {progress.completed_cases}/{progress.total_cases}</span>
                  <span className="text-xs text-accent-primary">{progress.progress?.toFixed?.(1)}%</span>
                </div>
                <div className="h-1.5 bg-dark-600 rounded-full overflow-hidden">
                  <div className="h-full bg-accent-primary rounded-full transition-all" style={{ width: `${progress.progress || 0}%` }} />
                </div>
              </div>
            )}

            {/* Stats summary */}
            {progress && (
              <div className="px-4 py-2 border-b border-dark-700 flex items-center gap-4 text-xs">
                <span className="text-gray-500">总用例: <span className="text-white">{progress.total_cases}</span></span>
                <span className="text-gray-500">已完成: <span className="text-green-400">{progress.completed_cases}</span></span>
                {progress.failed_cases > 0 && <span className="text-gray-500">失败: <span className="text-red-400">{progress.failed_cases}</span></span>}
              </div>
            )}

            {/* Results list */}
            <div className="flex-1 overflow-y-auto p-4 space-y-2">
              {loading ? <p className="text-gray-500 text-center py-8">加载中...</p>
                : results.length === 0 ? <p className="text-gray-600 text-center py-8">暂无结果</p>
                : results.map(r => {
                  const isExpanded = expandedId === r.id
                  const hasError = !!r.error_message
                  return (
                    <div key={r.id} className={cn('border rounded-xl overflow-hidden', hasError ? 'border-red-800/50 bg-red-900/10' : 'border-dark-700 bg-dark-800/30')}>
                      <div className="px-4 py-3 flex items-center gap-3 cursor-pointer" onClick={() => setExpandedId(isExpanded ? null : r.id)}>
                        <span className="text-gray-500">{isExpanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</span>
                        <span className="text-sm text-white flex-1 truncate">Case #{r.case_id}</span>
                        {/* Quick metrics */}
                        <div className="flex items-center gap-2">
                          {METRIC_KEYS.slice(0, 3).map(k => {
                            const v = (r as any)[k]
                            return v != null ? (
                              <span key={k} className={cn('text-xs px-1.5 py-0.5 rounded', scoreBg(v), scoreColor(v))}>
                                {v.toFixed(2)}
                              </span>
                            ) : null
                          })}
                          {r.latency_ms != null && <span className="text-xs text-gray-500">{r.latency_ms}ms</span>}
                          {hasError && <AlertTriangle size={14} className="text-red-400" />}
                        </div>
                      </div>

                      {isExpanded && (
                        <div className="px-4 pb-4 border-t border-dark-700/50">
                          {/* All metrics */}
                          <div className="grid grid-cols-3 gap-2 mt-3">
                            {METRIC_KEYS.map(k => {
                              const v = (r as any)[k]
                              return (
                                <div key={k} className="flex items-center justify-between text-xs">
                                  <span className="text-gray-500">{METRIC_LABELS[k]}</span>
                                  <span className={cn('font-mono', scoreColor(v))}>{v != null ? v.toFixed(4) : '-'}</span>
                                </div>
                              )
                            })}
                          </div>

                          {r.generated_answer && (
                            <div className="mt-3">
                              <span className="text-xs text-gray-500">生成答案</span>
                              <p className="text-xs text-gray-300 mt-1 bg-dark-800/50 rounded p-2">{r.generated_answer}</p>
                            </div>
                          )}

                          {r.retrieved_chunks && r.retrieved_chunks.length > 0 && (
                            <div className="mt-3">
                              <span className="text-xs text-gray-500">检索片段 ({r.retrieved_chunks.length})</span>
                              {r.retrieved_chunks.slice(0, 3).map((chunk, i) => (
                                <p key={i} className="text-xs text-gray-400 mt-1 bg-dark-800/50 rounded p-2 line-clamp-2">{chunk}</p>
                              ))}
                            </div>
                          )}

                          {r.error_message && (
                            <div className="mt-3">
                              <span className="text-xs text-red-400">错误信息</span>
                              <p className="text-xs text-red-300 mt-1 bg-red-900/20 rounded p-2">{r.error_message}</p>
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  )
                })
              }
            </div>
          </>
        ) : (
          <div className="flex-1 flex items-center justify-center text-gray-600">
            <p>选择一个任务查看结果</p>
          </div>
        )}
      </div>
    </div>
  )
}
