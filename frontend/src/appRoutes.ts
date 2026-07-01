export type ViewMode =
  | 'export'
  | 'custom'
  | 'ingest'
  | 'knowledge'
  | 'prompt'
  | 'eval'
  | 'data-clean'

const VIEW_PATHS: Record<ViewMode, string> = {
  export: '/export',
  custom: '/custom',
  ingest: '/ingest',
  knowledge: '/knowledge',
  prompt: '/prompt',
  eval: '/eval',
  'data-clean': '/data-clean',
}

export const getViewModeFromPath = (pathname: string): ViewMode => {
  const normalized = pathname.replace(/\/+$/, '') || '/'

  for (const [viewMode, path] of Object.entries(VIEW_PATHS)) {
    if (normalized === path) {
      return viewMode as ViewMode
    }
  }

  // default to knowledge
  return 'knowledge'
}

export const buildViewPath = (viewMode: ViewMode): string => {
  return VIEW_PATHS[viewMode]
}
