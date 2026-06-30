import { useState, useEffect, useCallback } from 'react'
import { Upload, RefreshCw, Trash2, Play, FolderOpen, FileText, AlertCircle, CheckCircle, Loader, X, Eye, FileCode, List, Info } from 'lucide-react'
import { getIngestStats, getIngestDocuments, uploadIngestFile, triggerIngestScan, triggerIngestRebuild, deleteIngestDocument, getIngestDocumentDetail, getIngestDocumentChunks } from '../api'
import type { IngestStats, IngestedDocumentData, IngestedDocumentDetail, IngestDocumentChunk } from '../api'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

const STATUS_MAP: Record<string, { label: string; color: string; icon: typeof CheckCircle }> = {
  done: { label: '完成', color: 'text-green-400', icon: CheckCircle },
  processing: { label: '处理中', color: 'text-yellow-400', icon: Loader },
  pending: { label: '等待中', color: 'text-gray-400', icon: Loader },
  failed: { label: '失败', color: 'text-red-400', icon: AlertCircle },
}

function formatBytes(bytes: number): string {
  if (bytes === 0) return '0 B'
  const k = 1024
  const sizes = ['B', 'KB', 'MB', 'GB']
  const i = Math.floor(Math.log(bytes) / Math.log(k))
  return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i]
}

export default function IngestView() {
  const [stats, setStats] = useState<IngestStats | null>(null)
  const [documents, setDocuments] = useState<IngestedDocumentData[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [message, setMessage] = useState<{ text: string; type: 'success' | 'error' } | null>(null)

  // Detail panel state
  const [selectedDoc, setSelectedDoc] = useState<IngestedDocumentDetail | null>(null)
  const [detailTab, setDetailTab] = useState<'parsed' | 'cleaned' | 'chunks' | 'metadata'>('parsed')
  const [chunks, setChunks] = useState<IngestDocumentChunk[]>([])
  const [chunksPage, setChunksPage] = useState(1)
  const [chunksTotal, setChunksTotal] = useState(0)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [parsedExpanded, setParsedExpanded] = useState(false)
  const [cleanedExpanded, setCleanedExpanded] = useState(false)

  const loadStats = useCallback(async () => {
    try {
      const data = await getIngestStats()
      setStats(data)
    } catch (e) {
      console.error('Failed to load ingest stats', e)
    }
  }, [])

  const loadDocuments = useCallback(async () => {
    setLoading(true)
    try {
      const data = await getIngestDocuments({ page, page_size: 20 })
      setDocuments(data.items)
      setTotal(data.total)
    } catch (e) {
      console.error('Failed to load documents', e)
    } finally {
      setLoading(false)
    }
  }, [page])

  useEffect(() => { loadStats() }, [loadStats])
  useEffect(() => { loadDocuments() }, [loadDocuments])

  const showMessage = (text: string, type: 'success' | 'error') => {
    setMessage({ text, type })
    setTimeout(() => setMessage(null), 4000)
  }

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files
    if (!files?.length) return

    setUploading(true)
    try {
      for (const file of Array.from(files)) {
        await uploadIngestFile(file)
      }
      showMessage(`${files.length} 个文件已上传，后台处理中...`, 'success')
      setTimeout(() => { loadStats(); loadDocuments() }, 2000)
    } catch (err: any) {
      showMessage(err?.response?.data?.detail || '上传失败', 'error')
    } finally {
      setUploading(false)
      e.target.value = ''
    }
  }

  const handleScan = async () => {
    try {
      await triggerIngestScan(true)
      showMessage('增量扫描已触发', 'success')
      setTimeout(() => { loadStats(); loadDocuments() }, 3000)
    } catch { showMessage('触发扫描失败', 'error') }
  }

  const handleRebuild = async () => {
    if (!confirm('确定要全量重建文档知识库吗？这将删除所有文档 chunks 并重新处理。')) return
    try {
      await triggerIngestRebuild()
      showMessage('全量重建已启动', 'success')
      setTimeout(() => { loadStats(); loadDocuments() }, 5000)
    } catch { showMessage('触发重建失败', 'error') }
  }

  const handleDelete = async (docId: number, filename: string) => {
    if (!confirm(`确定删除「${filename}」及其所有 chunks？`)) return
    try {
      await deleteIngestDocument(docId)
      showMessage(`已删除: ${filename}`, 'success')
      loadStats()
      loadDocuments()
    } catch { showMessage('删除失败', 'error') }
  }

  const handleOpenDetail = async (docId: number) => {
    setLoadingDetail(true)
    setSelectedDoc(null)
    try {
      const [detail, chunksData] = await Promise.all([
        getIngestDocumentDetail(docId),
        getIngestDocumentChunks(docId, { page: 1, page_size: 100 }),
      ])
      setSelectedDoc(detail)
      setDetailTab('parsed')
      setParsedExpanded(false)
      setCleanedExpanded(false)
      setChunks(chunksData.items)
      setChunksTotal(chunksData.total)
      setChunksPage(1)
    } catch {
      showMessage('加载文档详情失败', 'error')
    } finally {
      setLoadingDetail(false)
    }
  }

  const handleCloseDetail = () => {
    setSelectedDoc(null)
  }

  const handleChunksPageChange = async (newPage: number) => {
    if (!selectedDoc) return
    try {
      const chunksData = await getIngestDocumentChunks(selectedDoc.id, { page: newPage, page_size: 100 })
      setChunks(chunksData.items)
      setChunksPage(newPage)
    } catch {
      showMessage('加载切片失败', 'error')
    }
  }

  return (
    <div className="flex-1 flex flex-col h-full overflow-hidden bg-dark-900">
      {/* Header */}
      <div className="flex items-center justify-between px-8 py-6 border-b border-dark-700">
        <div>
          <h1 className="text-2xl font-semibold text-white tracking-tight">数据采集</h1>
          <p className="text-sm text-gray-500 mt-1">上传文档自动解析、切片、向量化，支持 PDF / Word / PPT</p>
        </div>
        <div className="flex items-center gap-3">
          <label className={`flex items-center gap-2 px-4 py-2 rounded-lg cursor-pointer transition-colors ${uploading ? 'bg-dark-700 text-gray-500' : 'bg-accent-primary text-white hover:bg-accent-primary/80'}`}>
            <Upload size={16} />
            {uploading ? '上传中...' : '上传文件'}
            <input
              type="file"
              className="hidden"
              accept=".pdf,.docx,.doc,.pptx,.ppt,.txt,.md"
              multiple
              onChange={handleUpload}
              disabled={uploading}
            />
          </label>
          <button onClick={handleScan} className="flex items-center gap-2 px-4 py-2 bg-dark-700 text-gray-300 rounded-lg hover:bg-dark-600 transition-colors">
            <Play size={16} /> 增量扫描
          </button>
          <button onClick={handleRebuild} className="flex items-center gap-2 px-4 py-2 bg-dark-700 text-red-400 rounded-lg hover:bg-dark-600 transition-colors">
            <RefreshCw size={16} /> 全量重建
          </button>
        </div>
      </div>

      {/* Message */}
      {message && (
        <div className={`mx-8 mt-4 px-4 py-2 rounded-lg text-sm ${message.type === 'success' ? 'bg-green-900/30 text-green-400' : 'bg-red-900/30 text-red-400'}`}>
          {message.text}
        </div>
      )}

      {/* Stats Cards */}
      {stats && (
        <div className="grid grid-cols-4 gap-4 px-8 py-6">
          <div className="bg-dark-800 rounded-xl p-4 border border-dark-700">
            <p className="text-xs text-gray-500 uppercase tracking-wider">总文档</p>
            <p className="text-2xl font-bold text-white mt-1">{stats.total_documents}</p>
          </div>
          <div className="bg-dark-800 rounded-xl p-4 border border-dark-700">
            <p className="text-xs text-gray-500 uppercase tracking-wider">已完成</p>
            <p className="text-2xl font-bold text-green-400 mt-1">{stats.done_documents}</p>
          </div>
          <div className="bg-dark-800 rounded-xl p-4 border border-dark-700">
            <p className="text-xs text-gray-500 uppercase tracking-wider">总 Chunks</p>
            <p className="text-2xl font-bold text-accent-primary mt-1">{stats.total_chunks}</p>
          </div>
          <div className="bg-dark-800 rounded-xl p-4 border border-dark-700">
            <p className="text-xs text-gray-500 uppercase tracking-wider">监控目录</p>
            <p className="text-xs text-gray-300 mt-2 truncate" title={stats.watch_dir}>
              <FolderOpen size={12} className="inline mr-1" />
              {stats.watch_dir}
            </p>
            <p className="text-[10px] text-gray-500 mt-1">
              {stats.watcher_enabled ? '实时监控中' : '监控已禁用'}
              {stats.scheduler_enabled && ` | 每${stats.scan_interval_minutes}分钟扫描`}
            </p>
          </div>
        </div>
      )}

      {/* Document List */}
      <div className="flex-1 overflow-auto px-8 pb-6">
        <div className="bg-dark-800 rounded-xl border border-dark-700 overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-dark-700 text-gray-500 text-xs uppercase">
                <th className="text-left px-4 py-3">文件名</th>
                <th className="text-left px-4 py-3">类型</th>
                <th className="text-left px-4 py-3">大小</th>
                <th className="text-left px-4 py-3">状态</th>
                <th className="text-right px-4 py-3">Chunks</th>
                <th className="text-left px-4 py-3">时间</th>
                <th className="text-right px-4 py-3">操作</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan={7} className="text-center py-12 text-gray-500"><Loader size={20} className="inline animate-spin mr-2" />加载中...</td></tr>
              ) : documents.length === 0 ? (
                <tr><td colSpan={7} className="text-center py-12 text-gray-500">
                  <FileText size={32} className="mx-auto mb-2 opacity-50" />
                  暂无文档，上传或将文件放入监控目录即可自动采集
                </td></tr>
              ) : documents.map(doc => {
                const st = STATUS_MAP[doc.status] || STATUS_MAP.pending
                const Icon = st.icon
                return (
                  <tr key={doc.id} className="border-b border-dark-700/50 hover:bg-dark-700/30 transition-colors">
                    <td className="px-4 py-3 text-white font-medium truncate max-w-[240px] cursor-pointer hover:text-accent-primary transition-colors" title={`点击查看详情: ${doc.filename}`} onClick={() => handleOpenDetail(doc.id)}>{doc.filename}</td>
                    <td className="px-4 py-3 text-gray-400">{doc.source_type || '-'}</td>
                    <td className="px-4 py-3 text-gray-400">{formatBytes(doc.file_size)}</td>
                    <td className="px-4 py-3">
                      <span className={`flex items-center gap-1 ${st.color}`}>
                        <Icon size={14} className={doc.status === 'processing' ? 'animate-spin' : ''} />
                        {st.label}
                      </span>
                      {doc.error_message && <p className="text-[10px] text-red-400/70 mt-0.5 truncate max-w-[150px]" title={doc.error_message}>{doc.error_message}</p>}
                    </td>
                    <td className="px-4 py-3 text-right text-gray-300">{doc.chunk_count}</td>
                    <td className="px-4 py-3 text-gray-500 text-xs">{doc.created_at ? new Date(doc.created_at).toLocaleString('zh-CN') : '-'}</td>
                    <td className="px-4 py-3 text-right">
                      <button onClick={() => handleDelete(doc.id, doc.filename)} className="text-gray-500 hover:text-red-400 transition-colors" title="删除">
                        <Trash2 size={15} />
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>

          {/* Pagination */}
          {total > 20 && (
            <div className="flex items-center justify-center gap-2 py-3 border-t border-dark-700">
              <button onClick={() => setPage(p => Math.max(1, p - 1))} disabled={page === 1} className="px-3 py-1 text-xs rounded bg-dark-700 text-gray-400 hover:text-white disabled:opacity-30">上一页</button>
              <span className="text-xs text-gray-500">{page} / {Math.ceil(total / 20)}</span>
              <button onClick={() => setPage(p => p + 1)} disabled={page >= Math.ceil(total / 20)} className="px-3 py-1 text-xs rounded bg-dark-700 text-gray-400 hover:text-white disabled:opacity-30">下一页</button>
            </div>
          )}
        </div>
      </div>

      {/* Loading overlay for detail */}
      {loadingDetail && (
        <div className="flex items-center justify-center py-12">
          <Loader size={20} className="animate-spin mr-2 text-accent-primary" />
          <span className="text-gray-400">加载文档详情...</span>
        </div>
      )}

      {/* Document Detail Panel */}
      {selectedDoc && !loadingDetail && (
        <div className="border-t border-dark-700 bg-dark-900">
          <div className="px-8 py-4">
            {/* Detail Header */}
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-3">
                <FileText size={18} className="text-accent-primary" />
                <h2 className="text-lg font-semibold text-white">{selectedDoc.filename}</h2>
                <span className={`px-2 py-0.5 rounded text-xs ${STATUS_MAP[selectedDoc.status]?.color || 'text-gray-400'} bg-dark-800`}>
                  {STATUS_MAP[selectedDoc.status]?.label || selectedDoc.status}
                </span>
              </div>
              <button onClick={handleCloseDetail} className="text-gray-500 hover:text-white transition-colors" title="关闭">
                <X size={20} />
              </button>
            </div>

            {/* Tab Bar */}
            <div className="flex items-center gap-1 border-b border-dark-700 mb-4">
              {([
                ['parsed', '原文', FileCode],
                ['cleaned', '清洗后', Eye],
                ['chunks', '切片', List],
                ['metadata', '元数据', Info],
              ] as const).map(([key, label, Icon]) => (
                <button
                  key={key}
                  onClick={() => setDetailTab(key)}
                  className={`flex items-center gap-1.5 px-4 py-2 text-sm rounded-t-lg transition-colors ${
                    detailTab === key
                      ? 'text-accent-primary border-b-2 border-accent-primary bg-dark-800/50'
                      : 'text-gray-500 hover:text-gray-300'
                  }`}
                >
                  <Icon size={14} />
                  {label}
                </button>
              ))}
            </div>

            {/* Tab Content */}
            <div className="max-h-[60vh] overflow-auto">
              {/* Parsed Content Tab */}
              {detailTab === 'parsed' && (
                <div>
                  {selectedDoc.parsed_content ? (
                    <>
                      <p className="text-xs text-gray-500 mb-2">
                        原始解析 Markdown — {selectedDoc.parsed_char_count.toLocaleString()} 字符
                        {selectedDoc.parsed_char_count > 50000 && !parsedExpanded && (
                          <span className="text-yellow-400 ml-2">(仅展示前 50,000 字符)</span>
                        )}
                      </p>
                      <div className="text-sm text-gray-300 bg-dark-800 rounded-lg p-4 max-h-[50vh] overflow-auto leading-relaxed doc-markdown">
                        <ReactMarkdown remarkPlugins={[remarkGfm]}>
                          {parsedExpanded || selectedDoc.parsed_char_count <= 50000
                            ? selectedDoc.parsed_content
                            : selectedDoc.parsed_content.slice(0, 50000)}
                        </ReactMarkdown>
                      </div>
                      {selectedDoc.parsed_char_count > 50000 && (
                        <button
                          onClick={() => setParsedExpanded(!parsedExpanded)}
                          className="mt-2 text-sm text-accent-primary hover:underline"
                        >
                          {parsedExpanded ? '收起' : '展开全部'}
                        </button>
                      )}
                    </>
                  ) : (
                    <p className="text-sm text-gray-500 py-8 text-center">
                      该文档在上次更新之前处理，无原始解析数据
                    </p>
                  )}
                </div>
              )}

              {/* Cleaned Content Tab */}
              {detailTab === 'cleaned' && (
                <div>
                  {selectedDoc.cleaned_content ? (
                    <>
                      <p className="text-xs text-gray-500 mb-2">
                        清洗后文本 — {selectedDoc.cleaned_char_count.toLocaleString()} 字符
                        {selectedDoc.parsed_char_count > 0 && (
                          <span className="ml-2">
                            (去除 {selectedDoc.parsed_char_count - selectedDoc.cleaned_char_count} 字符)
                          </span>
                        )}
                        {selectedDoc.cleaned_char_count > 50000 && !cleanedExpanded && (
                          <span className="text-yellow-400 ml-2">(仅展示前 50,000 字符)</span>
                        )}
                      </p>
                      <div className="text-sm text-gray-300 bg-dark-800 rounded-lg p-4 max-h-[50vh] overflow-auto leading-relaxed doc-markdown">
                        <ReactMarkdown remarkPlugins={[remarkGfm]}>
                          {cleanedExpanded || selectedDoc.cleaned_char_count <= 50000
                            ? selectedDoc.cleaned_content
                            : selectedDoc.cleaned_content.slice(0, 50000)}
                        </ReactMarkdown>
                      </div>
                      {selectedDoc.cleaned_char_count > 50000 && (
                        <button
                          onClick={() => setCleanedExpanded(!cleanedExpanded)}
                          className="mt-2 text-sm text-accent-primary hover:underline"
                        >
                          {cleanedExpanded ? '收起' : '展开全部'}
                        </button>
                      )}
                    </>
                  ) : (
                    <p className="text-sm text-gray-500 py-8 text-center">
                      该文档在上次更新之前处理，无清洗数据
                    </p>
                  )}
                </div>
              )}

              {/* Chunks Tab */}
              {detailTab === 'chunks' && (
                <div>
                  <p className="text-xs text-gray-500 mb-3">
                    共 {chunksTotal} 个切片，当前页 {chunks.length} 个
                  </p>
                  {chunks.length === 0 ? (
                    <p className="text-sm text-gray-500 py-8 text-center">暂无切片数据</p>
                  ) : (
                    <div className="space-y-3">
                      {chunks.map(chunk => (
                        <div key={chunk.id} className="bg-dark-800 rounded-lg border border-dark-700 overflow-hidden">
                          <div className="flex items-center justify-between px-4 py-2 bg-dark-700/50 border-b border-dark-700">
                            <span className="text-xs text-accent-primary font-medium">
                              切片 #{chunk.chunk_index + 1}
                            </span>
                            <span className="text-xs text-gray-500">
                              {chunk.char_count} 字符
                            </span>
                          </div>
                          <pre className="text-sm text-gray-300 whitespace-pre-wrap font-mono p-4 max-h-[200px] overflow-auto leading-relaxed">
                            {chunk.content}
                          </pre>
                        </div>
                      ))}
                    </div>
                  )}
                  {/* Chunks Pagination */}
                  {chunksTotal > 100 && (
                    <div className="flex items-center justify-center gap-2 py-3 mt-3">
                      <button
                        onClick={() => handleChunksPageChange(Math.max(1, chunksPage - 1))}
                        disabled={chunksPage === 1}
                        className="px-3 py-1 text-xs rounded bg-dark-700 text-gray-400 hover:text-white disabled:opacity-30"
                      >
                        上一页
                      </button>
                      <span className="text-xs text-gray-500">{chunksPage} / {Math.ceil(chunksTotal / 100)}</span>
                      <button
                        onClick={() => handleChunksPageChange(chunksPage + 1)}
                        disabled={chunksPage >= Math.ceil(chunksTotal / 100)}
                        className="px-3 py-1 text-xs rounded bg-dark-700 text-gray-400 hover:text-white disabled:opacity-30"
                      >
                        下一页
                      </button>
                    </div>
                  )}
                </div>
              )}

              {/* Metadata Tab */}
              {detailTab === 'metadata' && (
                <div className="space-y-4">
                  {/* Parse Metadata */}
                  <div className="bg-dark-800 rounded-lg border border-dark-700 overflow-hidden">
                    <div className="px-4 py-2 bg-dark-700/50 border-b border-dark-700">
                      <span className="text-xs text-gray-400 font-medium">解析元数据</span>
                    </div>
                    <div className="p-4">
                      {selectedDoc.parsed_metadata && typeof selectedDoc.parsed_metadata === 'object' ? (
                        <table className="w-full text-sm">
                          <tbody>
                            {Object.entries(selectedDoc.parsed_metadata).map(([key, value]) => (
                              <tr key={key} className="border-b border-dark-700/50 last:border-0">
                                <td className="py-2 pr-4 text-gray-500 whitespace-nowrap align-top">{key}</td>
                                <td className="py-2 text-gray-300">
                                  {typeof value === 'object'
                                    ? (
                                      <table className="text-xs">
                                        <tbody>
                                          {Object.entries(value as Record<string, any>).map(([k, v]) => (
                                            <tr key={k}>
                                              <td className="pr-3 text-gray-500">{k}</td>
                                              <td className="text-gray-300">{String(v)}</td>
                                            </tr>
                                          ))}
                                        </tbody>
                                      </table>
                                    )
                                    : String(value)
                                  }
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      ) : (
                        <p className="text-sm text-gray-500">无解析元数据</p>
                      )}
                    </div>
                  </div>

                  {/* Document Info */}
                  <div className="bg-dark-800 rounded-lg border border-dark-700 overflow-hidden">
                    <div className="px-4 py-2 bg-dark-700/50 border-b border-dark-700">
                      <span className="text-xs text-gray-400 font-medium">文档信息</span>
                    </div>
                    <div className="p-4">
                      <table className="w-full text-sm">
                        <tbody>
                          <tr className="border-b border-dark-700/50">
                            <td className="py-2 pr-4 text-gray-500">文件哈希</td>
                            <td className="py-2 text-gray-300 font-mono text-xs">{selectedDoc.file_hash}</td>
                          </tr>
                          <tr className="border-b border-dark-700/50">
                            <td className="py-2 pr-4 text-gray-500">文件大小</td>
                            <td className="py-2 text-gray-300">{formatBytes(selectedDoc.file_size)}</td>
                          </tr>
                          <tr className="border-b border-dark-700/50">
                            <td className="py-2 pr-4 text-gray-500">来源类型</td>
                            <td className="py-2 text-gray-300">{selectedDoc.source_type}</td>
                          </tr>
                          <tr className="border-b border-dark-700/50">
                            <td className="py-2 pr-4 text-gray-500">切片数量</td>
                            <td className="py-2 text-gray-300">{selectedDoc.chunk_count}</td>
                          </tr>
                          <tr className="border-b border-dark-700/50">
                            <td className="py-2 pr-4 text-gray-500">解析字符数</td>
                            <td className="py-2 text-gray-300">{selectedDoc.parsed_char_count.toLocaleString()}</td>
                          </tr>
                          <tr className="border-b border-dark-700/50">
                            <td className="py-2 pr-4 text-gray-500">清洗后字符数</td>
                            <td className="py-2 text-gray-300">{selectedDoc.cleaned_char_count.toLocaleString()}</td>
                          </tr>
                          <tr className="border-b border-dark-700/50">
                            <td className="py-2 pr-4 text-gray-500">创建时间</td>
                            <td className="py-2 text-gray-300">{selectedDoc.created_at ? new Date(selectedDoc.created_at).toLocaleString('zh-CN') : '-'}</td>
                          </tr>
                          <tr>
                            <td className="py-2 pr-4 text-gray-500">更新时间</td>
                            <td className="py-2 text-gray-300">{selectedDoc.updated_at ? new Date(selectedDoc.updated_at).toLocaleString('zh-CN') : '-'}</td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
