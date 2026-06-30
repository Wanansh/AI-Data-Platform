import { useState } from 'react'
import { ClipboardCheck, Play, BarChart3, FileText, AlertTriangle } from 'lucide-react'
import { cn } from '../utils'
import EvalDatasetPanel from './eval/EvalDatasetPanel'
import EvalTaskPanel from './eval/EvalTaskPanel'
import EvalResultPanel from './eval/EvalResultPanel'
import EvalReportPanel from './eval/EvalReportPanel'
import BadcasePanel from './eval/BadcasePanel'

type SubView = 'datasets' | 'tasks' | 'results' | 'reports' | 'badcases'

const NAV_ITEMS: { key: SubView; label: string; icon: any; desc: string }[] = [
  { key: 'datasets', label: '测试集', icon: ClipboardCheck, desc: '项目/版本/用例管理' },
  { key: 'tasks', label: '任务', icon: Play, desc: '评测任务编排' },
  { key: 'results', label: '结果', icon: FileText, desc: '结果汇聚查看' },
  { key: 'badcases', label: 'Badcase', icon: AlertTriangle, desc: '低分用例审核' },
  { key: 'reports', label: '报告', icon: BarChart3, desc: '报告与对比分析' },
]

export default function EvalView() {
  const [subView, setSubView] = useState<SubView>('datasets')

  const renderPanel = () => {
    switch (subView) {
      case 'datasets': return <EvalDatasetPanel />
      case 'tasks': return <EvalTaskPanel />
      case 'results': return <EvalResultPanel />
      case 'badcases': return <BadcasePanel />
      case 'reports': return <EvalReportPanel />
    }
  }

  return (
    <div className="flex-1 flex flex-col h-full overflow-hidden bg-dark-950">
      {/* Header */}
      <div className="flex-shrink-0 px-6 py-3 border-b border-dark-700 flex items-center gap-3">
        <ClipboardCheck className="text-accent-primary" size={22} />
        <div>
          <h1 className="text-lg font-bold text-white">评测集管理</h1>
          <p className="text-[10px] text-gray-500">为 ragas 评测提供数据 · 本身不参与评测</p>
        </div>
      </div>

      <div className="flex-1 flex overflow-hidden">
        {/* Secondary navigation */}
        <div className="w-40 flex-shrink-0 border-r border-dark-700 flex flex-col py-3 px-2 gap-1">
          {NAV_ITEMS.map(item => {
            const Icon = item.icon
            const active = subView === item.key
            return (
              <button key={item.key} onClick={() => setSubView(item.key)}
                className={cn(
                  'w-full text-left px-3 py-2.5 rounded-lg transition-colors group',
                  active ? 'bg-accent-primary/15 text-accent-primary' : 'text-gray-400 hover:text-white hover:bg-dark-800',
                )}>
                <div className="flex items-center gap-2">
                  <Icon size={16} strokeWidth={active ? 2.5 : 2} />
                  <span className="text-sm font-medium">{item.label}</span>
                </div>
                <p className={cn('text-[10px] mt-0.5 ml-6', active ? 'text-accent-primary/70' : 'text-gray-600')}>
                  {item.desc}
                </p>
              </button>
            )
          })}
        </div>

        {/* Panel content */}
        <div className="flex-1 overflow-hidden">
          {renderPanel()}
        </div>
      </div>
    </div>
  )
}
