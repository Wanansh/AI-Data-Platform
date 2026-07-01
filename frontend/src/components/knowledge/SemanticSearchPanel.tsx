import { useState } from 'react'
import { Search, Loader2, Sparkles, FileText, MessageSquare, File } from 'lucide-react'
import { cn } from '../../utils'
import { semanticSearch, type SemanticSearchResult } from '../../api'
import { useToast } from '../../contexts/ToastContext'

const CHUNK_TYPE_LABELS: Record<string, { name: string; color: string }> = {
  chat: { name: '会话', color: 'text-blue-400 bg-blue-500/10' },
  labeled: { name: '已标注', color: 'text-green-400 bg-green-500/10' },
  document: { name: '文档', color: 'text-purple-400 bg-purple-500/10' },
}

const CHUNK_TYPE_ICONS: Record<string, typeof FileText> = {
  chat: MessageSquare,
  labeled: Sparkles,
  document: File,
}

export default function SemanticSearchPanel() {
  const { showError } = useToast()
  const [query, setQuery] = useState('')
  const [loading, setLoading] = useState(false)
  const [results, setResults] = useState<SemanticSearchResult[]>([])
  const [searched, setSearched] = useState(false)
  const [chunkTypeFilter, setChunkTypeFilter] = useState<string>('')

  const handleSearch = async () => {
    if (!query.trim()) return
    setLoading(true)
    setSearched(true)
    try {
      const res = await semanticSearch(query.trim(), {
        limit: 15,
        chunk_type: chunkTypeFilter || undefined,
      })
      setResults(res.results)
    } catch (e: any) {
      showError('搜索失败: ' + (e.response?.data?.detail || e.message))
      setResults([])
    } finally {
      setLoading(false)
    }
  }

  const formatTime = (ts?: number) => {
    if (!ts) return ''
    return new Date(ts * 1000).toLocaleDateString('zh-CN', { month: 'short', day: 'numeric' })
  }

  return (
    <div className="flex flex-col h-full overflow-hidden">
      {/* Search bar */}
      <div className="flex-shrink-0 px-6 py-4 border-b border-dark-700">
        <div className="flex items-center gap-3 max-w-2xl">
          <div className="relative flex-1">
            <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500" />
            <input
              type="text"
              value={query}
              onChange={e => setQuery(e.target.value)}
              onKeyDown={e => { if (e.key === 'Enter') handleSearch() }}
              placeholder="输入查询文本，搜索相关知识库内容..."
              className="w-full pl-10 pr-4 py-2.5 bg-dark-800 border border-dark-600 rounded-xl text-sm text-white placeholder-gray-500 focus:outline-none focus:border-accent-primary transition-colors"
            />
          </div>
          <select
            value={chunkTypeFilter}
            onChange={e => setChunkTypeFilter(e.target.value)}
            className="px-3 py-2.5 bg-dark-800 border border-dark-600 rounded-xl text-sm text-gray-300 focus:outline-none focus:border-accent-primary"
          >
            <option value="">所有类型</option>
            <option value="chat">会话</option>
            <option value="labeled">已标注</option>
            <option value="document">文档</option>
          </select>
          <button
            onClick={handleSearch}
            disabled={loading || !query.trim()}
            className="px-5 py-2.5 bg-accent-primary hover:bg-accent-primary/90 text-white rounded-xl text-sm font-medium flex items-center gap-2 disabled:opacity-50 transition-colors"
          >
            {loading ? <Loader2 size={16} className="animate-spin" /> : <Search size={16} />}
            搜索
          </button>
        </div>
      </div>

      {/* Results */}
      <div className="flex-1 overflow-y-auto px-6 py-4">
        {loading ? (
          <div className="flex items-center justify-center py-20">
            <Loader2 className="animate-spin text-accent-primary" size={32} />
          </div>
        ) : !searched ? (
          <div className="flex flex-col items-center justify-center py-20 text-gray-500">
            <Search size={48} className="mb-4 opacity-30" />
            <p className="text-sm">输入查询文本，搜索知识库</p>
            <p className="text-xs mt-1 text-gray-600">基于 Qdrant 向量检索，labeled 数据自动加权</p>
          </div>
        ) : results.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-20 text-gray-500">
            <Sparkles size={48} className="mb-4 opacity-30" />
            <p className="text-sm">未找到相关结果</p>
            <p className="text-xs mt-1 text-gray-600">尝试更换查询词或筛选条件</p>
          </div>
        ) : (
          <div className="max-w-3xl space-y-3">
            <p className="text-xs text-gray-500 mb-3">
              找到 {results.length} 条结果
              {chunkTypeFilter && <span className="ml-1">（类型: {CHUNK_TYPE_LABELS[chunkTypeFilter]?.name}）</span>}
            </p>
            {results.map((r, i) => {
              const typeInfo = CHUNK_TYPE_LABELS[r.chunk_type] || { name: r.chunk_type, color: 'text-gray-400 bg-gray-500/10' }
              const Icon = CHUNK_TYPE_ICONS[r.chunk_type] || FileText
              return (
                <div key={i} className="bg-dark-800 rounded-xl border border-dark-700 p-4 hover:border-dark-600 transition-colors">
                  <div className="flex items-start justify-between mb-2">
                    <div className="flex items-center gap-2">
                      <span className={cn('px-2 py-0.5 rounded text-[10px] font-medium', typeInfo.color)}>
                        <Icon size={10} className="inline mr-1" />
                        {typeInfo.name}
                      </span>
                      <span className="text-xs text-gray-500">
                        相似度: {(r.similarity * 100).toFixed(1)}%
                      </span>
                    </div>
                    {r.start_time && (
                      <span className="text-[10px] text-gray-600">{formatTime(r.start_time)}</span>
                    )}
                  </div>

                  {r.topic_summary && (
                    <p className="text-sm font-medium text-white mb-1.5">{r.topic_summary}</p>
                  )}

                  <p className="text-sm text-gray-300 whitespace-pre-wrap line-clamp-5">
                    {r.content_block}
                  </p>

                  {r.keywords && r.keywords.length > 0 && (
                    <div className="flex flex-wrap gap-1 mt-2">
                      {r.keywords.slice(0, 8).map((kw, j) => (
                        <span key={j} className="px-1.5 py-0.5 bg-dark-700 rounded text-[10px] text-gray-400">
                          {kw}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
