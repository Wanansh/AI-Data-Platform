import React, { useState } from 'react'
import { BrowserRouter, useLocation, useNavigate } from 'react-router-dom'
import PrimarySidebar from './components/PrimarySidebar'
import ExportView from './components/ExportView'
import CustomDataView from './components/CustomDataView'
import IngestView from './components/IngestView'
import KnowledgeBaseView from './components/KnowledgeBaseView'
import PromptView from './components/PromptView'
import EvalView from './components/EvalView'
import DataCleanView from './components/DataCleanView'
import LoginPage from './components/LoginPage'
import ToastContainer from './components/Toast'
import { ToastProvider, useToast } from './contexts/ToastContext'
import { AuthProvider, useAuth } from './contexts/AuthContext'
import { getAppMainLayoutClasses } from './appLayout'
import { buildViewPath, getViewModeFromPath, type ViewMode } from './appRoutes'

function AppContent() {
  const layoutClasses = getAppMainLayoutClasses()
  const location = useLocation()
  const navigate = useNavigate()
  const [showLogin, setShowLogin] = useState(false)
  const { showToast } = useToast()
  const { isAuthenticated, isLoading } = useAuth()
  const viewMode = React.useMemo(() => getViewModeFromPath(location.pathname), [location.pathname])

  React.useEffect(() => {
    const handleUnauthorized = () => {
      showToast('登录已过期，请重新登录', 'error')
      setShowLogin(true)
    }
    window.addEventListener('auth:unauthorized', handleUnauthorized)
    return () => window.removeEventListener('auth:unauthorized', handleUnauthorized)
  }, [showToast])

  const loginVisible = showLogin || (!isAuthenticated && !isLoading)

  const openView = React.useCallback((nextView: ViewMode) => {
    navigate(buildViewPath(nextView))
  }, [navigate])

  return (
    <>
      <div className="flex h-screen w-screen overflow-hidden bg-dark-950">
        <PrimarySidebar
          currentView={viewMode}
          onOpenExport={() => openView('export')}
          onOpenCustom={() => openView('custom')}
          onOpenIngest={() => openView('ingest')}
          onOpenKnowledge={() => openView('knowledge')}
          onOpenPrompt={() => openView('prompt')}
          onOpenEval={() => openView('eval')}
          onOpenDataClean={() => openView('data-clean')}
          onLoginClick={() => setShowLogin(true)}
        />

        <main className={layoutClasses.main}>
          {viewMode === 'export' ? (
            <ExportView onClose={() => openView('knowledge')} />
          ) : viewMode === 'custom' ? (
            <CustomDataView />
          ) : viewMode === 'ingest' ? (
            <IngestView />
          ) : viewMode === 'knowledge' ? (
            <KnowledgeBaseView />
          ) : viewMode === 'prompt' ? (
            <PromptView />
          ) : viewMode === 'eval' ? (
            <EvalView />
          ) : viewMode === 'data-clean' ? (
            <DataCleanView />
          ) : (
            <EmptyState />
          )}
        </main>
      </div>
      {loginVisible && (
        <LoginPage
          onClose={() => setShowLogin(false)}
          onSuccess={() => setShowLogin(false)}
          canClose={isAuthenticated}
        />
      )}
    </>
  )
}

function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <BrowserRouter>
          <AppContent />
          <ToastContainer />
        </BrowserRouter>
      </AuthProvider>
    </ToastProvider>
  )
}

function EmptyState() {
  return (
    <div className="flex-1 flex flex-col items-center justify-center relative overflow-hidden">
      <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[600px] h-[600px] bg-accent-primary/5 rounded-full blur-[120px] pointer-events-none"></div>

      <div className="text-center animate-fade-in relative z-10 max-w-lg">
        <div className="w-24 h-24 mx-auto mb-8 rounded-3xl bg-dark-700/50 flex items-center justify-center shadow-2xl border border-dark-600/50">
          <svg className="w-12 h-12 text-accent-primary/80" fill="none" viewBox="0 0 24 24" stroke="currentColor">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M4 7v10c0 2 1 3 3 3h10c2 0 3-1 3-3V7M4 7c0-2 1-3 3-3h10c2 0 3 1 3 3M4 7h16M9 3v4M15 3v4" />
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M8 12h.01M12 12h.01M16 12h.01M8 16h.01M12 16h.01M16 16h.01" />
          </svg>
        </div>
        <h2 className="text-4xl font-extrabold tracking-tighter text-white mb-3">AIDataHub</h2>
        <h3 className="text-xl text-accent-primary font-medium mb-6">AI 数据中台</h3>
        <p className="text-gray-500 text-base leading-relaxed mb-10 font-light">
          ← 点击左侧导航开始使用
        </p>
      </div>
    </div>
  )
}

export default App
