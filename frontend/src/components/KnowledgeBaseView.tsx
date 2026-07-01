import { useState } from 'react'
import { Database, Layers, Search } from 'lucide-react'
import { cn } from '../utils'
import KBVersionPanel from './knowledge/KBVersionPanel'
import PipelinePanel from './knowledge/PipelinePanel'
import SemanticSearchPanel from './knowledge/SemanticSearchPanel'

const TABS: { key: SubTab; label: string; icon: typeof Database }[] = [
  { key: 'versions', label: '版本管理', icon: Database },
  { key: 'pipeline', label: '管道概览', icon: Layers },
  { key: 'search', label: '语义搜索', icon: Search },
]

type SubTab = 'versions' | 'pipeline' | 'search'

export default function KnowledgeBaseView() {
  const [tab, setTab] = useState<SubTab>('versions')

  return (
    <div className="flex-1 flex flex-col h-full overflow-hidden bg-dark-950">
      {/* Header */}
      <div className="flex-shrink-0 px-6 py-3 border-b border-dark-700 flex items-center gap-3">
        <Database className="text-accent-primary" size={22} />
        <div>
          <h1 className="text-lg font-bold text-white">知识库管理</h1>
          <p className="text-[10px] text-gray-500">版本快照 · 管道可视化 · 语义搜索</p>
        </div>
        <div className="ml-auto flex items-center gap-1">
          {TABS.map(t => (
            <button key={t.key} onClick={() => setTab(t.key)}
              className={cn('px-3 py-1.5 text-xs rounded-lg flex items-center gap-1.5 transition-colors',
                tab === t.key ? 'bg-accent-primary/15 text-accent-primary' : 'text-gray-400 hover:text-white hover:bg-dark-800')}>
              <t.icon size={12} /> {t.label}
            </button>
          ))}
        </div>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-hidden">
        {tab === 'versions' ? <KBVersionPanel /> : tab === 'pipeline' ? <PipelinePanel /> : <SemanticSearchPanel />}
      </div>
    </div>
  )
}
