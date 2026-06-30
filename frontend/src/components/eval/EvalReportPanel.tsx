import { useState, useEffect, useCallback } from 'react'
import { BarChart3, Check } from 'lucide-react'
import { cn } from '../../utils'
import { useToast } from '../../contexts/ToastContext'
import api from '../../api'

interface TaskBrief { id: number; task_name: string; status: string; project_id?: number }
interface ProjectBrief { id: number; code: string; name: string }

interface ReportData {
  id: number; task_id: number; task_name: string;
  metrics: Record<string, number | null>;
  avg_latency_ms?: number;
  total_cases: number; success_cases: number; failed_cases: number;
  score_distribution?: Record<string, Record<string, number>>;
  category_scores?: Record<string, Record<string, number | null>>;
  improvement_data?: any; baseline_task_id?: number;
  created_at?: string;
}

interface CompareData {
  tasks: { id: number; task_name: string; metrics: Record<string, number | null>; score_distribution?: any; category_scores?: any }[];
  diff: Record<string, { delta: number; pct_change: number }>;
  category_comparison: Record<string, Record<string, Record<string, number | null>>>;
}

interface TrendPoint { task_id: number; task_name: string; completed_at?: string; [metric: string]: any }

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

type TabType = 'single' | 'compare' | 'trend'

export default function EvalReportPanel() {
  const { showError } = useToast()

  const [tab, setTab] = useState<TabType>('single')
  const [tasks, setTasks] = useState<TaskBrief[]>([])
  const [projects, setProjects] = useState<ProjectBrief[]>([])

  // Single report
  const [singleTaskId, setSingleTaskId] = useState<number | null>(null)
  const [report, setReport] = useState<ReportData | null>(null)

  // Compare
  const [compareIds, setCompareIds] = useState<number[]>([])
  const [compareData, setCompareData] = useState<CompareData | null>(null)

  // Trend
  const [trendProjectId, setTrendProjectId] = useState<number | null>(null)
  const [trendMetric, setTrendMetric] = useState('faithfulness')
  const [trendData, setTrendData] = useState<TrendPoint[]>([])

  const loadTasks = useCallback(async () => {
    try {
      const { data } = await api.get('/eval/tasks', { params: { status: 'completed' } })
      setTasks(data)
      if (data.length > 0 && !singleTaskId) setSingleTaskId(data[0].id)
    } catch { /* ignore */ }
  }, [singleTaskId])

  const loadProjects = useCallback(async () => {
    try {
      const { data } = await api.get('/eval/projects')
      setProjects(data)
    } catch { /* ignore */ }
  }, [])

  useEffect(() => { loadTasks(); loadProjects() }, [loadTasks, loadProjects])

  // Load single report
  useEffect(() => {
    if (!singleTaskId) return
    api.get(`/eval/reports/${singleTaskId}`).then(({ data }) => setReport(data)).catch(() => setReport(null))
  }, [singleTaskId])

  const handleCompare = async () => {
    if (compareIds.length < 2) { showError('至少选择 2 个任务'); return }
    try {
      const { data } = await api.post('/eval/reports/compare', { task_ids: compareIds })
      setCompareData(data)
    } catch (e: any) { showError(e.response?.data?.detail || '对比失败') }
  }

  const handleTrend = async () => {
    if (!trendProjectId) return
    try {
      const { data } = await api.get('/eval/reports/trend', { params: { project_id: trendProjectId, metric: trendMetric } })
      setTrendData(data.trend || [])
    } catch (e: any) { showError(e.response?.data?.detail || '获取趋势失败') }
  }

  useEffect(() => { if (trendProjectId) handleTrend() }, [trendProjectId, trendMetric])

  const toggleCompareId = (id: number) => {
    setCompareIds(prev => prev.includes(id) ? prev.filter(x => x !== id) : [...prev, id].slice(0, 10))
  }

  return (
    <div className="flex-1 flex flex-col h-full overflow-hidden">
      {/* Tab bar */}
      <div className="flex-shrink-0 px-4 py-2 border-b border-dark-700 flex items-center gap-1">
        {([['single', '单任务报告'], ['compare', '多任务对比'], ['trend', '趋势分析']] as [TabType, string][]).map(([key, label]) => (
          <button key={key} onClick={() => setTab(key)}
            className={cn('px-4 py-1.5 text-sm rounded-lg transition-colors',
              tab === key ? 'bg-accent-primary/20 text-accent-primary' : 'text-gray-400 hover:text-white hover:bg-dark-800')}>
            {label}
          </button>
        ))}
      </div>

      {/* Content */}
      <div className="flex-1 overflow-y-auto p-6">
        {/* === Single Report === */}
        {tab === 'single' && (
          <div className="space-y-6">
            <div className="flex items-center gap-3">
              <select value={singleTaskId ?? ''} onChange={e => setSingleTaskId(Number(e.target.value))}
                className="bg-dark-800 border border-dark-600 rounded-lg px-3 py-2 text-sm text-white">
                {tasks.map(t => <option key={t.id} value={t.id}>{t.task_name}</option>)}
              </select>
            </div>

            {report ? (
              <>
                <div className="grid grid-cols-3 gap-4">
                  <StatCard label="总用例" value={report.total_cases} />
                  <StatCard label="成功" value={report.success_cases} />
                  <StatCard label="失败" value={report.failed_cases} />
                </div>

                {/* Metrics */}
                <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
                  <h3 className="text-sm font-medium text-white mb-4">核心指标</h3>
                  <div className="grid grid-cols-2 gap-3">
                    {METRIC_KEYS.map(k => {
                      const v = report.metrics[k]
                      return (
                        <div key={k} className="flex items-center justify-between bg-dark-800 rounded-lg px-3 py-2">
                          <span className="text-sm text-gray-400">{METRIC_LABELS[k]}</span>
                          <span className={cn('text-lg font-bold font-mono', scoreColor(v))}>{v != null ? v.toFixed(4) : '-'}</span>
                        </div>
                      )
                    })}
                  </div>
                  {report.avg_latency_ms != null && (
                    <div className="flex items-center justify-between mt-3 bg-dark-800 rounded-lg px-3 py-2">
                      <span className="text-sm text-gray-400">平均延迟</span>
                      <span className="text-lg font-bold font-mono text-blue-400">{report.avg_latency_ms}ms</span>
                    </div>
                  )}
                </div>

                {/* Score Distribution */}
                {report.score_distribution && (
                  <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
                    <h3 className="text-sm font-medium text-white mb-4">分数分布</h3>
                    {METRIC_KEYS.map(k => {
                      const dist = report.score_distribution![k]
                      if (!dist) return null
                      const maxVal = Math.max(...Object.values(dist), 1)
                      return (
                        <div key={k} className="mb-4">
                          <div className="text-xs text-gray-500 mb-1">{METRIC_LABELS[k]}</div>
                          <div className="flex items-end gap-1 h-12">
                            {['0-0.2', '0.2-0.4', '0.4-0.6', '0.6-0.8', '0.8-1.0'].map(bin => {
                              const count = dist[bin] || 0
                              const height = maxVal > 0 ? (count / maxVal) * 100 : 0
                              return (
                                <div key={bin} className="flex-1 flex flex-col items-center">
                                  <div className="w-full bg-accent-primary/40 rounded-t" style={{ height: `${Math.max(height, 2)}%` }} />
                                  <span className="text-[8px] text-gray-600 mt-0.5">{count}</span>
                                </div>
                              )
                            })}
                          </div>
                          <div className="flex gap-1">
                            {['0-0.2', '0.2-0.4', '0.4-0.6', '0.6-0.8', '0.8-1.0'].map(bin => (
                              <div key={bin} className="flex-1 text-center text-[7px] text-gray-600">{bin}</div>
                            ))}
                          </div>
                        </div>
                      )
                    })}
                  </div>
                )}

                {/* Category Scores */}
                {report.category_scores && Object.keys(report.category_scores).length > 0 && (
                  <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
                    <h3 className="text-sm font-medium text-white mb-4">分类指标</h3>
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs">
                        <thead>
                          <tr className="border-b border-dark-700">
                            <th className="text-left py-2 text-gray-500">分类</th>
                            {METRIC_KEYS.map(k => <th key={k} className="text-right py-2 text-gray-500">{METRIC_LABELS[k]}</th>)}
                          </tr>
                        </thead>
                        <tbody>
                          {Object.entries(report.category_scores).map(([cat, scores]) => (
                            <tr key={cat} className="border-b border-dark-700/50">
                              <td className="py-2 text-gray-300">{cat}</td>
                              {METRIC_KEYS.map(k => {
                                const v = scores[k]
                                return <td key={k} className={cn('text-right py-2 font-mono', scoreColor(v))}>{v != null ? v.toFixed(3) : '-'}</td>
                              })}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </>
            ) : (
              <p className="text-gray-500 text-center py-8">该任务暂无报告，请确保任务已完成且结果已回写</p>
            )}
          </div>
        )}

        {/* === Compare === */}
        {tab === 'compare' && (
          <div className="space-y-6">
            <div className="space-y-2">
              <p className="text-sm text-gray-400">选择要对比的任务（2-10 个）：</p>
              <div className="flex flex-wrap gap-2">
                {tasks.map(t => (
                  <button key={t.id} onClick={() => toggleCompareId(t.id)}
                    className={cn('px-3 py-1.5 text-xs rounded-lg border transition-colors',
                      compareIds.includes(t.id) ? 'bg-accent-primary/20 border-accent-primary/40 text-accent-primary' : 'bg-dark-800 border-dark-600 text-gray-400 hover:text-white')}>
                    {compareIds.includes(t.id) && <Check size={10} className="inline mr-1" />}
                    {t.task_name}
                  </button>
                ))}
              </div>
              <button onClick={handleCompare} disabled={compareIds.length < 2}
                className="px-4 py-2 text-sm bg-accent-primary text-white rounded-lg hover:bg-accent-primary/90 disabled:opacity-40 flex items-center gap-1">
                <BarChart3 size={14} /> 对比
              </button>
            </div>

            {compareData && (
              <>
                {/* Metrics comparison table */}
                <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
                  <h3 className="text-sm font-medium text-white mb-4">指标对比</h3>
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="border-b border-dark-700">
                          <th className="text-left py-2 text-gray-500">指标</th>
                          {compareData.tasks.map(t => <th key={t.id} className="text-right py-2 text-gray-400 max-w-[150px] truncate">{t.task_name}</th>)}
                          <th className="text-right py-2 text-gray-500">差异</th>
                        </tr>
                      </thead>
                      <tbody>
                        {METRIC_KEYS.map(k => (
                          <tr key={k} className="border-b border-dark-700/50">
                            <td className="py-2 text-gray-300">{METRIC_LABELS[k]}</td>
                            {compareData.tasks.map(t => {
                              const v = t.metrics[k]
                              return <td key={t.id} className={cn('text-right py-2 font-mono', scoreColor(v))}>{v != null ? v.toFixed(4) : '-'}</td>
                            })}
                            <td className="text-right py-2">
                              {compareData.diff[k] ? (
                                <span className={cn('font-mono text-xs', compareData.diff[k].delta >= 0 ? 'text-green-400' : 'text-red-400')}>
                                  {compareData.diff[k].delta >= 0 ? '+' : ''}{compareData.diff[k].delta.toFixed(4)} ({compareData.diff[k].pct_change}%)
                                </span>
                              ) : '-'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                {/* Distribution comparison bars */}
                <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
                  <h3 className="text-sm font-medium text-white mb-4">分数分布对比</h3>
                  {METRIC_KEYS.map(k => {
                    const allDists = compareData.tasks.map(t => t.score_distribution?.[k]).filter(Boolean)
                    if (allDists.length === 0) return null
                    const bins = ['0-0.2', '0.2-0.4', '0.4-0.6', '0.6-0.8', '0.8-1.0']
                    const maxVal = Math.max(...allDists.flatMap(d => Object.values(d as Record<string, number>)), 1)
                    const colors = ['bg-accent-primary/60', 'bg-green-500/60', 'bg-yellow-500/60', 'bg-red-500/60', 'bg-blue-500/60']
                    return (
                      <div key={k} className="mb-4">
                        <div className="text-xs text-gray-500 mb-1">{METRIC_LABELS[k]}</div>
                        <div className="space-y-1">
                          {compareData.tasks.map((t, ti) => {
                            const dist = t.score_distribution?.[k]
                            if (!dist) return null
                            return (
                              <div key={t.id} className="flex items-center gap-2">
                                <span className="text-[9px] text-gray-600 w-24 truncate">{t.task_name}</span>
                                <div className="flex-1 flex items-end gap-0.5 h-4">
                                  {bins.map(bin => {
                                    const count = dist[bin] || 0
                                    const height = maxVal > 0 ? (count / maxVal) * 100 : 0
                                    return <div key={bin} className={cn('flex-1 rounded-t', colors[ti % colors.length])} style={{ height: `${Math.max(height, 2)}%` }} />
                                  })}
                                </div>
                              </div>
                            )
                          })}
                        </div>
                      </div>
                    )
                  })}
                </div>
              </>
            )}
          </div>
        )}

        {/* === Trend === */}
        {tab === 'trend' && (
          <div className="space-y-6">
            <div className="flex items-center gap-3">
              <select value={trendProjectId ?? ''} onChange={e => setTrendProjectId(e.target.value ? Number(e.target.value) : null)}
                className="bg-dark-800 border border-dark-600 rounded-lg px-3 py-2 text-sm text-white">
                <option value="">选择项目</option>
                {projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
              <select value={trendMetric} onChange={e => setTrendMetric(e.target.value)}
                className="bg-dark-800 border border-dark-600 rounded-lg px-3 py-2 text-sm text-white">
                {METRIC_KEYS.map(k => <option key={k} value={k}>{METRIC_LABELS[k]}</option>)}
              </select>
            </div>

            {trendData.length > 0 ? (
              <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
                <h3 className="text-sm font-medium text-white mb-4">{METRIC_LABELS[trendMetric]} 趋势</h3>
                {/* Simple ASCII-style trend chart */}
                <div className="relative h-48 border-b border-l border-dark-600">
                  {/* Y axis labels */}
                  <div className="absolute -left-8 top-0 bottom-0 flex flex-col justify-between text-[9px] text-gray-600">
                    <span>1.0</span><span>0.5</span><span>0.0</span>
                  </div>
                  {/* Grid lines */}
                  <div className="absolute top-0 left-0 right-0 h-px bg-dark-600/50" style={{ top: '0%' }} />
                  <div className="absolute top-0 left-0 right-0 h-px bg-dark-600/50" style={{ top: '50%' }} />
                  <div className="absolute top-0 left-0 right-0 h-px bg-dark-600/50" style={{ top: '100%' }} />

                  {/* Data points and lines */}
                  <svg className="absolute inset-0 w-full h-full" preserveAspectRatio="none">
                    {trendData.length > 1 && (() => {
                      const w = 100 / (trendData.length - 1)
                      const points = trendData.map((p, i) => {
                        const v = p[trendMetric]
                        const x = i * w
                        const y = v != null ? 100 - v * 100 : 50
                        return `${x}%,${y}%`
                      })
                      return <polyline points={points.map(p => p.replace(/%/g, '')).join(' ')} fill="none" stroke="#6366f1" strokeWidth="2" vectorEffect="non-scaling-stroke" />
                    })()}
                    {trendData.map((p, i) => {
                      const v = p[trendMetric]
                      const left = trendData.length > 1 ? (i / (trendData.length - 1)) * 100 : 50
                      const bottom = v != null ? v * 100 : 50
                      return (
                        <g key={i}>
                          <circle cx={`${left}%`} cy={`${100 - bottom}%`} r="4" fill="#6366f1" />
                          <text x={`${left}%`} y={`${100 - bottom - 3}%`} textAnchor="middle" fill="#9ca3af" fontSize="9">{v != null ? v.toFixed(3) : '?'}</text>
                        </g>
                      )
                    })}
                  </svg>
                </div>

                {/* X axis labels */}
                <div className="flex justify-between mt-1">
                  {trendData.map((p, i) => (
                    <span key={i} className="text-[8px] text-gray-600 max-w-[80px] truncate">{p.task_name}</span>
                  ))}
                </div>

                {/* Data table */}
                <div className="mt-6 overflow-x-auto">
                  <table className="w-full text-xs">
                    <thead>
                      <tr className="border-b border-dark-700">
                        <th className="text-left py-2 text-gray-500">任务</th>
                        <th className="text-right py-2 text-gray-500">{METRIC_LABELS[trendMetric]}</th>
                        <th className="text-right py-2 text-gray-500">完成时间</th>
                      </tr>
                    </thead>
                    <tbody>
                      {trendData.map(p => (
                        <tr key={p.task_id} className="border-b border-dark-700/50">
                          <td className="py-2 text-gray-300">{p.task_name}</td>
                          <td className={cn('text-right py-2 font-mono', scoreColor(p[trendMetric]))}>{p[trendMetric] != null ? p[trendMetric].toFixed(4) : '-'}</td>
                          <td className="text-right py-2 text-gray-500">{p.completed_at ? new Date(p.completed_at).toLocaleDateString() : '-'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : trendProjectId ? (
              <p className="text-gray-500 text-center py-8">该项目暂无已完成的评测任务</p>
            ) : (
              <p className="text-gray-500 text-center py-8">请选择项目查看趋势</p>
            )}
          </div>
        )}
      </div>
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
