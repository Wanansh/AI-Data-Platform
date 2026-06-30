import { useState, useEffect, useCallback } from 'react'
import { Layers, RefreshCw, Upload, PlayCircle, CheckCircle2 } from 'lucide-react'
import { cn } from '../../utils'
import { useToast } from '../../contexts/ToastContext'
import api from '../../api'

interface PipelineStatus {
  pipeline_stages: Record<string, number>
  in_review: number
  approved: number
  total_documents: number
}

interface MonitoringData {
  watcher_enabled: boolean
  scheduler_enabled: boolean
  scan_interval_minutes: number
  watch_dir: string
  recently_changed: any[]
  processing_docs: any[]
  recent_done: any[]
}

const STAGE_LABELS: Record<string, string> = {
  uploaded: '已入库', parsing: '解析中', cleaning: '清洗中',
  splitting: '切片中', embedding: '向量化', done: '已完成', failed: '失败',
}

const STAGE_ORDER = ['uploaded', 'parsing', 'cleaning', 'splitting', 'embedding', 'done']

export default function PipelinePanel() {
  const { showError } = useToast()
  const [pipeline, setPipeline] = useState<PipelineStatus | null>(null)
  const [monitoring, setMonitoring] = useState<MonitoringData | null>(null)
  const [activeTab, setActiveTab] = useState<'pipeline' | 'monitor'>('pipeline')

  const loadPipeline = useCallback(async () => {
    try {
      const { data } = await api.get('/ingest/pipeline-status')
      setPipeline(data)
    } catch (e: any) {
      showError('加载管道数据失败: ' + (e.response?.data?.detail || e.message || '未知错误'))
    }
  }, [showError])

  const loadMonitoring = useCallback(async () => {
    try {
      const { data } = await api.get('/ingest/monitoring')
      setMonitoring(data)
    } catch { showError('加载监控数据失败') }
  }, [showError])

  useEffect(() => { loadPipeline(); loadMonitoring() }, [loadPipeline, loadMonitoring])

  return (
    <div className="flex-1 overflow-y-auto p-6 space-y-6">
      {/* Tabs */}
      <div className="flex items-center gap-2 border-b border-dark-700 pb-3">
        {[
          { key: 'pipeline' as const, label: '管道概览', icon: Layers },
          { key: 'monitor' as const, label: '监控面板', icon: PlayCircle },
        ].map(tab => (
          <button key={tab.key} onClick={() => setActiveTab(tab.key)}
            className={cn('px-4 py-2 text-sm rounded-lg flex items-center gap-2 transition-colors',
              activeTab === tab.key ? 'bg-accent-primary/15 text-accent-primary' : 'text-gray-400 hover:text-white hover:bg-dark-800')}>
            <tab.icon size={14} /> {tab.label}
          </button>
        ))}
      </div>

      {activeTab === 'pipeline' && (pipeline ? (
        <div className="space-y-6">
          {/* Pipeline stepper */}
          <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-6">
            <h3 className="text-sm font-medium text-white mb-4">知识库管道</h3>
            <div className="flex items-center gap-2">
              {STAGE_ORDER.map((stage, i) => {
                const count = pipeline.pipeline_stages[stage] ?? 0
                const isLast = i === STAGE_ORDER.length - 1
                return (
                  <div key={stage} className="flex-1 flex items-center">
                    <div className={cn(
                      'flex-1 flex flex-col items-center py-3 px-2 rounded-xl border',
                      count > 0 ? 'bg-accent-primary/10 border-accent-primary/30' : 'bg-dark-800 border-dark-700',
                      stage === 'done' && count > 0 && 'bg-green-500/10 border-green-500/30',
                    )}>
                      <span className={cn('text-2xl font-bold', count > 0 ? 'text-accent-primary' : 'text-gray-600')}>
                        {count}
                      </span>
                      <span className="text-xs text-gray-500 mt-1">{STAGE_LABELS[stage]}</span>
                    </div>
                    {!isLast && <div className="w-4 h-px bg-dark-600 mx-1 flex-shrink-0" />}
                  </div>
                )
              })}
            </div>
            {/* Review gate */}
            <div className="mt-4 flex items-center gap-4 text-sm border-t border-dark-700 pt-4">
              <div className="flex items-center gap-2">
                <Upload size={14} className="text-yellow-400" />
                <span className="text-gray-400">待审核: <span className="text-white">{pipeline.in_review}</span></span>
              </div>
              <div className="flex items-center gap-2">
                <CheckCircle2 size={14} className="text-green-400" />
                <span className="text-gray-400">已审批: <span className="text-white">{pipeline.approved}</span></span>
              </div>
            </div>
          </div>

          {/* Summary cards */}
          <div className="grid grid-cols-3 gap-4">
            <StatCard label="文档总数" value={pipeline.total_documents} />
            <StatCard label="处理中" value={(pipeline.pipeline_stages['parsing'] ?? 0) + (pipeline.pipeline_stages['cleaning'] ?? 0) + (pipeline.pipeline_stages['splitting'] ?? 0) + (pipeline.pipeline_stages['embedding'] ?? 0)} />
            <StatCard label="已完成" value={pipeline.pipeline_stages['done'] ?? 0} />
          </div>
        </div>
      ) : (
        <div className="text-center py-12 text-gray-600">
          <Layers size={48} className="mx-auto mb-3 opacity-30" />
          <p>管道数据加载失败</p>
          <p className="text-xs mt-1">请确认后端服务正常运行且数据库已迁移</p>
          <button onClick={loadPipeline} className="mt-3 px-3 py-1.5 text-xs bg-dark-700 text-gray-300 rounded hover:bg-dark-600 transition-colors">
            <RefreshCw size={12} className="inline mr-1" />重新加载
          </button>
        </div>
      ))}

      {activeTab === 'monitor' && monitoring && (
        <div className="space-y-6">
          {/* Status banner */}
          <div className={cn('rounded-xl p-4 flex items-center gap-3',
            monitoring.watcher_enabled || monitoring.scheduler_enabled
              ? 'bg-green-500/10 border border-green-500/30' : 'bg-yellow-500/10 border border-yellow-500/30')}>
            <div className={cn('w-3 h-3 rounded-full',
              monitoring.watcher_enabled || monitoring.scheduler_enabled ? 'bg-green-400' : 'bg-yellow-400')} />
            <div>
              <span className="text-sm font-medium text-white">
                {monitoring.watcher_enabled || monitoring.scheduler_enabled ? '监控运行中' : '监控未启用'}
              </span>
              <p className="text-xs text-gray-500">
                文件监控: {monitoring.watcher_enabled ? '已启用' : '已禁用'} ·
                定时扫描: {monitoring.scheduler_enabled ? '已启用' : '已禁用'} ·
                扫描间隔: {monitoring.scan_interval_minutes} 分钟
              </p>
            </div>
            <span className="text-xs text-gray-600 ml-auto">{monitoring.watch_dir}</span>
          </div>

          {/* Processing docs */}
          {monitoring.processing_docs.length > 0 && (
            <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
              <h3 className="text-sm font-medium text-white mb-3 flex items-center gap-2">
                <RefreshCw size={14} className="animate-spin text-yellow-400" /> 处理中
              </h3>
              <div className="space-y-2">
                {monitoring.processing_docs.map((d: any) => (
                  <div key={d.id} className="flex items-center justify-between text-xs bg-dark-800 rounded-lg px-3 py-2">
                    <span className="text-gray-300 truncate flex-1">{d.filename}</span>
                    <span className="text-gray-500 ml-2">{STAGE_LABELS[d.pipeline_stage] || d.pipeline_stage}</span>
                    <div className="w-24 h-1.5 bg-dark-600 rounded-full ml-2 overflow-hidden">
                      <div className="h-full bg-accent-primary rounded-full" style={{ width: `${d.pipeline_progress || 0}%` }} />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Recently changed */}
          {monitoring.recently_changed.length > 0 && (
            <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
              <h3 className="text-sm font-medium text-white mb-3">最近变更检测</h3>
              <div className="space-y-2">
                {monitoring.recently_changed.map((d: any) => (
                  <div key={d.id} className="flex items-center justify-between text-xs bg-dark-800 rounded-lg px-3 py-2">
                    <span className="text-gray-300 truncate flex-1">{d.filename}</span>
                    <span className="text-gray-500 ml-2">变更: {d.change_detected_at ? new Date(d.change_detected_at).toLocaleString() : '-'}</span>
                    <span className={cn('ml-2 px-2 py-0.5 rounded-full', d.status === 'done' ? 'bg-green-500/20 text-green-400' : 'bg-yellow-500/20 text-yellow-400')}>{d.status}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Recent done */}
          {monitoring.recent_done.length > 0 && (
            <div className="bg-dark-800/50 border border-dark-700 rounded-xl p-4">
              <h3 className="text-sm font-medium text-white mb-3">最近完成</h3>
              <div className="space-y-2">
                {monitoring.recent_done.map((d: any) => (
                  <div key={d.id} className="flex items-center justify-between text-xs bg-dark-800 rounded-lg px-3 py-2">
                    <span className="text-gray-300 truncate flex-1">{d.filename}</span>
                    <span className="text-green-400 ml-2">{d.chunk_count} chunks</span>
                    <span className="text-gray-500 ml-2">{d.updated_at ? new Date(d.updated_at).toLocaleString() : '-'}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {monitoring.processing_docs.length === 0 && monitoring.recently_changed.length === 0 && (
            <div className="text-center py-12 text-gray-600">
              <Layers size={48} className="mx-auto mb-3 opacity-30" />
              <p>暂无监控数据</p>
              <p className="text-xs mt-1">上传文档或触发扫描后开始监控</p>
            </div>
          )}
        </div>
      )}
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
