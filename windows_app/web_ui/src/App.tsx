import { createTr } from './i18n'
import { LanguageSelector } from './components/LanguageSelector'
import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  BookOpen,
  Cpu,
  ExternalLink,
  Film,
  ListTodo,
  Lock,
  LogIn,
  LogOut,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  ScrollText,
  Settings,
  ShieldAlert,
  Sparkles,
  Square,
  Sun,
  Terminal,
  Trash2,
  Workflow,
  X,
} from 'lucide-react'
import type { AppState, NavPageId, SettingsGroupId, SettingsTabId, ThemeId } from './types'
import { fetchState, invokeAction, subscribeEvents } from './api'
import { CloseConfirmModal, CustomModelModal, ExpandedPromptModal, OnboardingModal } from './components/Modals'
import { AppDialogProvider, useAppDialog } from './components/AppDialogProvider'
import { LockScreen } from './components/LockScreen'
import { AgentWorkbenchPage } from './pages/AgentWorkbenchPage'
import { CloudModelsPage } from './pages/CloudModelsPage'
import { ComfyUiPage } from './pages/ComfyUiPage'
import { MediaStudioPage } from './pages/MediaStudioPage'
import { ResearchPage } from './pages/ResearchPage'
import { SettingsPage } from './pages/SettingsPage'
import { TaskCenterPage } from './pages/TaskCenterPage'
import { computeCapabilities } from './utils/capability'

export function mapLegacySettingsTab(tab?: SettingsTabId | SettingsGroupId | string | null): SettingsGroupId {
  switch (tab) {
    case 'account':
      return 'account'
    case 'storage':
      return 'storage'
    case 'claude':
    case 'keys_tools':
    case 'ai_cloud':
    case 'gateway':
      return 'keys_tools'
    case 'polling':
    case 'vram':
    case 'comfyui':
    case 'compute':
      return 'compute'
    default:
      return 'general'
  }
}

export function App() {
  const [state, setState] = useState<AppState | null>(null)

  // Initial fetch & SSE live subscription
  useEffect(() => {
    let cancelled = false
    fetchState()
      .then((s) => {
        if (!cancelled) {
          setState(s)
          document.documentElement.setAttribute('data-theme', s.theme_id)
        }
      })
      .catch(() => {})

    const unsub = subscribeEvents((next) => {
      if (!cancelled) {
        setState(next)
        document.documentElement.setAttribute('data-theme', next.theme_id)
      }
    })
    return () => {
      cancelled = true
      unsub()
    }
  }, [])

  return (
    <AppDialogProvider language={state?.language}>
      <AppContent state={state} />
    </AppDialogProvider>
  )
}

function AppContent({ state }: { state: AppState | null }) {
  const { showAlert, showConfirm, hasOpenDialog } = useAppDialog()
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [showLogs, setShowLogs] = useState(false)
  const [logFilter, setLogFilter] = useState<'all' | 'error' | 'local' | 'remote'>('all')
  const [accountMenuOpen, setAccountMenuOpen] = useState(false)
  const [settingsGroup, setSettingsGroup] = useState<SettingsGroupId>('general')
  const [customModalOpen, setCustomModalOpen] = useState(false)
  const [customModalInitialRepo, setCustomModalInitialRepo] = useState('')
  const [promptModalOpen, setPromptModalOpen] = useState(false)
  const [guideOpen, setGuideOpen] = useState(false)
  const [instanceInfoOpen, setInstanceInfoOpen] = useState(false)
  const [hideChromeForFocus, setHideChromeForFocus] = useState(false)

  const normalizeNavId = (raw?: string | null): NavPageId => {
    if (raw === 'ai_services') return 'settings'
    switch (raw) {
      case 'research':
      case 'media_studio':
      case 'comfyui':
      case 'agent_workbench':
      case 'task_center':
      case 'cloud_models':
      case 'settings':
        return raw
      default:
        return 'media_studio'
    }
  }

  const { standalonePage, standaloneProjectId } = useMemo(() => {
    const params = new URLSearchParams(window.location.search)
    const rawStandalone = params.get('standalone')
    const pid = params.get('project_id') || ''
    const valid = new Set<string>([
      'research',
      'media_studio',
      'comfyui',
      'agent_workbench',
      'task_center',
      'cloud_models',
      'settings',
      'ai_services',
    ])
    return {
      standalonePage: rawStandalone && valid.has(rawStandalone) ? normalizeNavId(rawStandalone) : null,
      standaloneProjectId: pid,
    }
  }, [])

  const effectiveState = useMemo(() => {
    if (!state) return null
    if (!standalonePage) return state
    return {
      ...state,
      embedded_notebooklm_supported: false,
      embedded_aistudio_supported: false,
      embedded_flow_supported: false,
    }
  }, [state, standalonePage])

  const [openTabs, setOpenTabs] = useState<NavPageId[]>(['media_studio'])
  const [activeTab, setActiveTab] = useState<NavPageId>('media_studio')
  const navInitRef = useRef(false)
  const lastRemoteNavRef = useRef<NavPageId | null>(null)

  useEffect(() => {
    if (activeTab !== 'media_studio' && hideChromeForFocus) {
      setHideChromeForFocus(false)
    }
  }, [activeTab, hideChromeForFocus])

  const accountMenuRef = useRef<HTMLDivElement>(null)
  const instanceInfoRef = useRef<HTMLDivElement>(null)
  const lastOrphanAlertTsRef = useRef<number>(0)
  const alertSyncInitRef = useRef(false)
  const prevAlertsRef = useRef({
    modelErr: '',
    driveErr: '',
    driveMsg: '',
    aiTestMsg: '',
    gwProbeMsg: '',
  })

  // Support deep link ?tab=storage|account|...&open_settings=1 (main window only)
  useEffect(() => {
    if (standalonePage) return
    const params = new URLSearchParams(window.location.search)
    const tabParam = params.get('tab')
    const openParam = params.get('open_settings')
    if (tabParam) {
      setSettingsGroup(mapLegacySettingsTab(tabParam))
    }
    if (openParam === '1') {
      setOpenTabs((prev) => (prev.includes('settings') ? prev : [...prev, 'settings']))
      setActiveTab('settings')
      lastRemoteNavRef.current = 'settings'
      void invokeAction('set_nav_page', { page: 'settings' })
    }
  }, [standalonePage])

  // Sync top module tabs when backend active_nav_page genuinely changes (ignore SSE heartbeat duplicates)
  useEffect(() => {
    if (!state || standalonePage) return
    const remote = normalizeNavId(state.active_nav_page)
    if (!navInitRef.current) {
      navInitRef.current = true
      lastRemoteNavRef.current = remote
      setOpenTabs((prev) => (prev.includes(remote) ? prev : [remote]))
      setActiveTab(remote)
      return
    }
    if (remote !== lastRemoteNavRef.current) {
      lastRemoteNavRef.current = remote
      setOpenTabs((prev) => (prev.includes(remote) ? prev : [...prev, remote]))
      setActiveTab(remote)
    }
  }, [state?.active_nav_page, standalonePage])

  // Surface key backend async action errors & test results via unified Alert dialog
  useEffect(() => {
    if (!state) return
    const cur = {
      modelErr: state.model_action_error || '',
      driveErr: state.drive_auth_error || '',
      driveMsg: state.drive_auth_message || '',
      aiTestMsg: state.ai_studio_test_message || '',
      gwProbeMsg: state.gateway_probe_message || '',
    }
    if (!alertSyncInitRef.current) {
      alertSyncInitRef.current = true
      prevAlertsRef.current = cur
      return
    }
    const prev = prevAlertsRef.current
    const isEnLang = state.language === 'en'
    const t = (zh: string, en: string) => (isEnLang ? en : zh)

    if (cur.modelErr && cur.modelErr !== prev.modelErr) {
      void showAlert({ tone: 'error', title: t('操作失败', 'Action Failed'), message: cur.modelErr })
    }
    if (cur.driveErr && cur.driveErr !== prev.driveErr) {
      void showAlert({ tone: 'error', title: t('云盘授权失败', 'Drive Auth Failed'), message: cur.driveErr })
    } else if (cur.driveMsg && cur.driveMsg !== prev.driveMsg) {
      void showAlert({ tone: 'success', title: 'Google Drive', message: cur.driveMsg })
    }
    if (cur.aiTestMsg && cur.aiTestMsg !== prev.aiTestMsg && state.ai_studio_test_ok !== null) {
      void showAlert({
        tone: state.ai_studio_test_ok === false ? 'error' : 'success',
        title: 'Google AI Studio',
        message: cur.aiTestMsg,
      })
    }
    if (cur.gwProbeMsg && cur.gwProbeMsg !== prev.gwProbeMsg && !state.gateway_probe_busy) {
      void showAlert({
        tone: state.gateway_probe_ok === false ? 'error' : 'success',
        title: t('本地网关', 'Local Gateway'),
        message: cur.gwProbeMsg,
      })
    }
    prevAlertsRef.current = cur
  }, [
    state,
    state?.model_action_error,
    state?.drive_auth_error,
    state?.drive_auth_message,
    state?.ai_studio_test_message,
    state?.ai_studio_test_ok,
    state?.gateway_probe_message,
    state?.gateway_probe_busy,
    state?.gateway_probe_ok,
    showAlert,
  ])

  // Idle auto-lock timer when app lock is enabled and unlocked
  const lastUserActivityRef = useRef<number>(Date.now())
  useEffect(() => {
    const lockEnabled = Boolean(state?.app_lock?.enabled)
    const isLocked = Boolean(state?.app_lock?.locked)
    const autoMinutes = Number(state?.app_lock?.auto_lock_minutes || 0)
    if (!lockEnabled || isLocked || autoMinutes <= 0) return

    lastUserActivityRef.current = Date.now()
    const markActive = () => {
      lastUserActivityRef.current = Date.now()
    }
    const evs = ['mousemove', 'mousedown', 'keydown', 'wheel', 'touchstart'] as const
    evs.forEach((ev) => window.addEventListener(ev, markActive, { passive: true }))
    const timer = window.setInterval(() => {
      if (Date.now() - lastUserActivityRef.current >= autoMinutes * 60 * 1000) {
        void invokeAction('lock_app')
      }
    }, 15_000)
    return () => {
      evs.forEach((ev) => window.removeEventListener(ev, markActive))
      window.clearInterval(timer)
    }
  }, [state?.app_lock?.enabled, state?.app_lock?.locked, state?.app_lock?.auto_lock_minutes])

  // Global shortcuts: Ctrl+, -> Settings, Alt+T -> Toggle Theme, Ctrl+W -> Close current module tab
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === ',') {
        e.preventDefault()
        if (!standalonePage) {
          setOpenTabs((prev) => (prev.includes('settings') ? prev : [...prev, 'settings']))
          setActiveTab('settings')
          lastRemoteNavRef.current = 'settings'
          void invokeAction('set_nav_page', { page: 'settings' })
        }
      } else if (e.altKey && (e.key === 't' || e.key === 'T')) {
        e.preventDefault()
        const curDark = state?.theme_id === 'midnight-dark' || state?.dark_mode
        void invokeAction('set_theme', { theme_id: curDark ? 'sky-light' : 'midnight-dark' })
      } else if (
        (e.ctrlKey || e.metaKey) &&
        !e.shiftKey &&
        !e.altKey &&
        (e.key === 'w' || e.key === 'W') &&
        !standalonePage &&
        !hasOpenDialog &&
        !guideOpen &&
        !customModalOpen &&
        !promptModalOpen &&
        openTabs.length > 1
      ) {
        e.preventDefault()
        const idx = openTabs.indexOf(activeTab)
        const next = openTabs.filter((t) => t !== activeTab)
        const fallback = next[Math.max(0, idx - 1)] || next[0]
        setOpenTabs(next)
        if (fallback) {
          setActiveTab(fallback)
          lastRemoteNavRef.current = fallback
          void invokeAction('set_nav_page', { page: fallback })
        }
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [
    state?.theme_id,
    state?.dark_mode,
    standalonePage,
    hasOpenDialog,
    guideOpen,
    customModalOpen,
    promptModalOpen,
    openTabs,
    activeTab,
  ])

  // Close popovers on outside click
  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (accountMenuRef.current && !accountMenuRef.current.contains(e.target as Node)) {
        setAccountMenuOpen(false)
      }
      if (instanceInfoRef.current && !instanceInfoRef.current.contains(e.target as Node)) {
        setInstanceInfoOpen(false)
      }
    }
    document.addEventListener('mousedown', onDocClick)
    return () => document.removeEventListener('mousedown', onDocClick)
  }, [])

  // First-time onboarding auto-popup
  useEffect(() => {
    if (state && !state.has_seen_onboarding) {
      setGuideOpen(true)
    }
  }, [state?.has_seen_onboarding])

  // Sync language on <html lang>
  useEffect(() => {
    if (state?.language) {
      document.documentElement.lang = state.language === 'en' ? 'en' : 'zh-CN'
    }
  }, [state?.language])

  // Orphan guard desktop notification
  useEffect(() => {
    const ts = state?.orphan_guard?.event_ts || 0
    if (ts > 0 && ts !== lastOrphanAlertTsRef.current && state?.orphan_guard?.active) {
      lastOrphanAlertTsRef.current = ts
      if (state.desktop_notify_enabled && typeof Notification !== 'undefined' && Notification.permission === 'granted') {
        const gpu = state.orphan_guard?.gpu || 'GPU'
        const rem = state.orphan_guard?.remaining_sec ?? 90
        try {
          new Notification('OmniHub · 云端实例闲置提醒', {
            body: `检测到 ${gpu} 实例仍在运行但未连接，将在 ${rem} 秒后自动释放。`,
          })
        } catch {}
      }
    }
  }, [state?.orphan_guard?.event_ts, state?.orphan_guard?.active, state?.desktop_notify_enabled])

  const filteredLogs = useMemo(() => {
    const lines = state?.live_console_lines || []
    if (logFilter === 'all') return lines
    if (logFilter === 'error') {
      return lines.filter((l) => /error|fail|exception|traceback|失败|异常|警告|warn/i.test(l))
    }
    if (logFilter === 'local') {
      return lines.filter((l) => /local|gateway|claude|comfy|本机|网关|media/i.test(l))
    }
    return lines.filter((l) => /colab|drive|cuda|vram|gpu|cloud|云端|挂载|tunnel/i.test(l))
  }, [state?.live_console_lines, logFilter])

  if (!effectiveState || !state) {
    return (
      <div className="flex h-screen w-screen items-center justify-center bg-[var(--bg-rail)] text-sm text-[var(--text-secondary)]">
        <div className="flex items-center gap-2.5 rounded-xl bg-[var(--bg-card)] px-4 py-2.5 shadow-[var(--shadow-card)]">
          <div className="h-4 w-4 animate-spin rounded-full border-2 border-[var(--accent)] border-t-transparent" />
          <span>OmniHub 正在准备...</span>
        </div>
      </div>
    )
  }

  if (effectiveState.app_lock?.locked) {
    return (
      <>
        <LockScreen state={effectiveState} />
        {!standalonePage && <CloseConfirmModal state={effectiveState} />}
      </>
    )
  }

  const isEn = effectiveState.language === 'en'
  const tr = createTr(effectiveState.language)
  const caps = computeCapabilities(effectiveState)

  const openOrFocusModule = (rawId: NavPageId) => {
    const id = normalizeNavId(rawId)
    if (standalonePage) return
    setOpenTabs((prev) => (prev.includes(id) ? prev : [...prev, id]))
    setActiveTab(id)
    lastRemoteNavRef.current = id
    void invokeAction('set_nav_page', { page: id })
  }

  const closeModuleTab = (id: NavPageId) => {
    if (openTabs.length <= 1) return
    const idx = openTabs.indexOf(id)
    const next = openTabs.filter((t) => t !== id)
    setOpenTabs(next)
    if (activeTab === id) {
      const fallback = next[Math.max(0, idx - 1)] || next[0]
      if (fallback) {
        setActiveTab(fallback)
        lastRemoteNavRef.current = fallback
        void invokeAction('set_nav_page', { page: fallback })
      }
    }
  }

  const popOutModule = (id: NavPageId) => {
    void invokeAction('open_workspace_window', { page: id })
  }

  const openSettings = (tab: SettingsTabId | SettingsGroupId = 'general') => {
    setSettingsGroup(mapLegacySettingsTab(tab))
    setAccountMenuOpen(false)
    if (!standalonePage) {
      openOrFocusModule('settings')
    }
  }

  const nativeOverlayBlocked =
    hasOpenDialog ||
    guideOpen ||
    customModalOpen ||
    promptModalOpen ||
    Boolean(effectiveState.close_prompt?.open) ||
    accountMenuOpen ||
    instanceInfoOpen

  if (standalonePage) {
    return (
      <div className="flex h-screen w-screen flex-col overflow-hidden bg-[var(--bg-app)] text-[var(--text-primary)] select-none">
        <main className="flex min-h-0 flex-1 flex-col overflow-hidden">
          {standalonePage === 'comfyui' && (
            <ComfyUiPage state={effectiveState} onOpenSettings={openSettings} />
          )}
          {standalonePage === 'agent_workbench' && (
            <AgentWorkbenchPage
              state={effectiveState}
              onOpenSettings={openSettings}
              nativeOverlayBlocked={nativeOverlayBlocked}
            />
          )}
          {standalonePage === 'task_center' && <TaskCenterPage state={effectiveState} />}
          {standalonePage === 'media_studio' && (
            <MediaStudioPage
              state={effectiveState}
              isActive={true}
              initialProjectId={standaloneProjectId || undefined}
              singleProjectMode={Boolean(standaloneProjectId)}
              onExpandPrompt={() => setPromptModalOpen(true)}
              onOpenSettings={openSettings}
            />
          )}
          {standalonePage === 'research' && (
            <ResearchPage
              state={effectiveState}
              onOpenSettings={openSettings}
              nativeOverlayBlocked={nativeOverlayBlocked}
            />
          )}
          {standalonePage === 'cloud_models' && (
            <CloudModelsPage
              state={effectiveState}
              onOpenCustomModal={(initialRepo?: string) => {
                setCustomModalInitialRepo(initialRepo || '')
                setCustomModalOpen(true)
              }}
              onOpenSettings={openSettings}
            />
          )}
          {standalonePage === 'settings' && (
            <SettingsPage
              state={effectiveState}
              activeGroup={settingsGroup}
              onSelectGroup={setSettingsGroup}
              onOpenGuide={() => setGuideOpen(true)}
            />
          )}
        </main>
        <CustomModelModal
          open={customModalOpen}
          state={effectiveState}
          initialRepoId={customModalInitialRepo}
          onClose={() => {
            setCustomModalOpen(false)
            setCustomModalInitialRepo('')
          }}
        />
        <ExpandedPromptModal open={promptModalOpen} state={effectiveState} onClose={() => setPromptModalOpen(false)} />
      </div>
    )
  }

  const activeMediaCount = state.local_media_items.length
  const runningResearchCount = (state.research_tasks || []).filter((t) => t.status === 'running').length
  const totalResearchCount = (state.research_tasks || []).length
  const activeTaskCount = state.tasks.filter(
    (t) => t.status === 'running' || t.status === 'pending' || t.status === 'waiting_server',
  ).length

  const workspaceNav: Array<{
    id: NavPageId
    label: string
    icon: React.ReactNode
    badge?: string | number
    dotTone?: 'success' | 'accent'
  }> = [
    {
      id: 'research',
      label: tr('研究与笔记', 'Research & Notes'),
      icon: <BookOpen className="h-[15px] w-[15px]" />,
      dotTone: runningResearchCount > 0 ? 'accent' : undefined,
      badge: runningResearchCount > 0 ? runningResearchCount : totalResearchCount > 0 ? totalResearchCount : undefined,
    },
    {
      id: 'media_studio',
      label: tr('媒体创作', 'Media Studio'),
      icon: <Film className="h-[15px] w-[15px]" />,
      badge: activeMediaCount > 0 ? activeMediaCount : undefined,
    },
    {
      id: 'comfyui',
      label: tr('开源工具', 'Open Tools'),
      icon: <Workflow className="h-[15px] w-[15px]" />,
      dotTone: state.comfy_running ? 'success' : undefined,
    },
    {
      id: 'agent_workbench',
      label: tr('AI 编程', 'AI Coding'),
      icon: <Terminal className="h-[15px] w-[15px]" />,
    },
    {
      id: 'task_center',
      label: tr('计划任务', 'Tasks'),
      icon: <ListTodo className="h-[15px] w-[15px]" />,
      badge: activeTaskCount > 0 ? activeTaskCount : undefined,
    },
  ]

  const computeNav: Array<{
    id: NavPageId
    label: string
    icon: React.ReactNode
    badge?: string
    dotTone?: 'success' | 'warning'
  }> = [
    {
      id: 'cloud_models',
      label: tr('算力与模型', 'Compute & Models'),
      icon: <Cpu className="h-[15px] w-[15px]" />,
      badge: caps.isOnline ? state.gpu_name || tr('在线', 'Online') : undefined,
      dotTone: caps.isOnline ? 'success' : caps.isPollingOrWaking ? 'warning' : undefined,
    },
  ]

  const isSettingsActive = activeTab === 'settings'
  const moduleMetaMap: Record<
    string,
    { label: string; icon: React.ReactNode; dotTone?: 'success' | 'accent' | 'warning' }
  > = {
    research: {
      label: tr('研究与笔记', 'Research & Notes'),
      icon: <BookOpen className="h-3.5 w-3.5" />,
      dotTone: runningResearchCount > 0 ? 'accent' : undefined,
    },
    media_studio: {
      label: tr('媒体创作', 'Media Studio'),
      icon: <Film className="h-3.5 w-3.5" />,
    },
    comfyui: {
      label: tr('开源工具', 'Open Tools'),
      icon: <Workflow className="h-3.5 w-3.5" />,
      dotTone: state.comfy_running ? 'success' : undefined,
    },
    agent_workbench: {
      label: tr('AI 编程', 'AI Coding'),
      icon: <Terminal className="h-3.5 w-3.5" />,
    },
    task_center: {
      label: tr('计划任务', 'Tasks'),
      icon: <ListTodo className="h-3.5 w-3.5" />,
    },
    cloud_models: {
      label: tr('算力与模型', 'Compute & Models'),
      icon: <Cpu className="h-3.5 w-3.5" />,
      dotTone: caps.isOnline ? 'success' : caps.isPollingOrWaking ? 'warning' : undefined,
    },
    settings: {
      label: tr('系统设置', 'Settings'),
      icon: <Settings className="h-3.5 w-3.5" />,
    },
  }
  const lastLogLine =
    state.live_console_lines.length > 0
      ? state.live_console_lines[state.live_console_lines.length - 1]
      : state.status_message || tr('就绪', 'Ready')

  const isDarkTheme = state.theme_id === 'midnight-dark' || state.dark_mode
  const nextTheme: ThemeId = isDarkTheme ? 'sky-light' : 'midnight-dark'

  const formatDuration = (sec: number) => {
    const m = Math.floor(sec / 60)
    const s = Math.floor(sec % 60)
    return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}m ${s}s`
  }

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-[var(--bg-rail)] text-[var(--text-primary)] select-none">
      {/* ── MAIN ROW: VIBRANT LEFT SIDEBAR + EMBEDDED ROUNDED CANVAS ── */}
      <div className="flex min-h-0 flex-1">
        {/* Left Sidebar (212px or 58px collapsed) */}
        <aside
          className={`flex shrink-0 flex-col justify-between px-2.5 pt-3 pb-2 transition-all duration-150 ${
            sidebarCollapsed ? 'w-[58px] px-1.5' : 'w-[212px]'
          }`}
        >
          {/* Top Brand + Nav Groups */}
          <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto">
            {/* Brand Row */}
            <div className={`flex h-8 items-center ${sidebarCollapsed ? 'justify-center' : 'justify-between px-1.5'}`}>
              {!sidebarCollapsed && (
                <div className="flex items-center gap-2">
                  <div className="flex h-6 w-6 items-center justify-center rounded-lg bg-[var(--accent)] text-white shadow-xs">
                    <Sparkles className="h-3.5 w-3.5" />
                  </div>
                  <span className="text-[14px] font-bold tracking-tight text-[var(--text-primary)]">OmniHub</span>
                </div>
              )}
              <button
                type="button"
                onClick={() => setSidebarCollapsed((v) => !v)}
                title={sidebarCollapsed ? tr('展开侧栏', 'Expand sidebar') : tr('收起侧栏', 'Collapse sidebar')}
                className="inline-flex h-6 w-6 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                {sidebarCollapsed ? <PanelLeftOpen className="h-3.5 w-3.5" /> : <PanelLeftClose className="h-3.5 w-3.5" />}
              </button>
            </div>

            {/* Group 1: Workspaces */}
            <div>
              {!sidebarCollapsed && (
                <div className="mb-1 px-2 text-[11px] font-medium text-[var(--text-muted)]">
                  {tr('工作区', 'Workspaces')}
                </div>
              )}
              <div className="flex flex-col gap-0.5">
                {workspaceNav.map((item) => {
                  const active = activeTab === item.id
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => openOrFocusModule(item.id)}
                      title={sidebarCollapsed ? item.label : undefined}
                      className={`group flex h-8 w-full items-center gap-2 rounded-[9px] px-2 text-[12.5px] transition-all cursor-pointer ${
                        sidebarCollapsed ? 'justify-center px-0' : ''
                      } ${
                        active
                          ? 'bg-[var(--bg-nav-active)] font-semibold text-[var(--text-primary)] shadow-[var(--shadow-nav-active)]'
                          : 'font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                      }`}
                    >
                      <span className={active ? 'text-[var(--accent)]' : 'text-[var(--text-muted)] group-hover:text-[var(--text-primary)]'}>
                        {item.icon}
                      </span>
                      {!sidebarCollapsed && (
                        <>
                          <span className="min-w-0 flex-1 truncate text-left">{item.label}</span>
                          {item.dotTone && (
                            <span
                              className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                                item.dotTone === 'success' ? 'bg-[var(--success)]' : 'bg-[var(--accent)]'
                              }`}
                            />
                          )}
                          {item.badge !== undefined && (
                            <span className="rounded-full bg-[var(--seg-bg)] px-1.5 py-0.2 font-mono text-[10px] font-medium text-[var(--text-secondary)]">
                              {item.badge}
                            </span>
                          )}
                        </>
                      )}
                    </button>
                  )
                })}
              </div>
            </div>

            {/* Group 2: Compute */}
            <div>
              {!sidebarCollapsed && (
                <div className="mb-1 px-2 text-[11px] font-medium text-[var(--text-muted)]">
                  {tr('算力', 'Compute')}
                </div>
              )}
              <div className="flex flex-col gap-0.5">
                {computeNav.map((item) => {
                  const active = activeTab === item.id
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => openOrFocusModule(item.id)}
                      title={sidebarCollapsed ? item.label : undefined}
                      className={`group flex h-8 w-full items-center gap-2 rounded-[9px] px-2 text-[12.5px] transition-all cursor-pointer ${
                        sidebarCollapsed ? 'justify-center px-0' : ''
                      } ${
                        active
                          ? 'bg-[var(--bg-nav-active)] font-semibold text-[var(--text-primary)] shadow-[var(--shadow-nav-active)]'
                          : 'font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                      }`}
                    >
                      <span className={active ? 'text-[var(--accent)]' : 'text-[var(--text-muted)] group-hover:text-[var(--text-primary)]'}>
                        {item.icon}
                      </span>
                      {!sidebarCollapsed && (
                        <>
                          <span className="min-w-0 flex-1 truncate text-left">{item.label}</span>
                          {item.dotTone && (
                            <span
                              className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                                item.dotTone === 'success'
                                  ? 'bg-[var(--success)]'
                                  : 'animate-pulse bg-[var(--warning)]'
                              }`}
                            />
                          )}
                          {item.badge && (
                            <span className="max-w-[70px] truncate rounded-full bg-[var(--success-soft)] px-1.5 py-0.2 text-[10px] font-medium text-[var(--success)]">
                              {item.badge}
                            </span>
                          )}
                        </>
                      )}
                    </button>
                  )
                })}
              </div>
            </div>
          </div>

          {/* Sidebar Bottom: Account Bar (Unified Settings & Auth Menu) */}
          <div className="flex shrink-0 flex-col pt-2">
            <div className="relative" ref={accountMenuRef}>
              <button
                type="button"
                data-testid="account-menu-trigger"
                onClick={() => setAccountMenuOpen((v) => !v)}
                className={`flex w-full items-center gap-2 rounded-[9px] px-2 py-1.5 text-left transition-colors hover:bg-[var(--bg-hover)] cursor-pointer ${
                  sidebarCollapsed ? 'justify-center px-0' : ''
                } ${isSettingsActive ? 'bg-[var(--bg-nav-active)] shadow-[var(--shadow-nav-active)]' : ''}`}
              >
                <div
                  className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold text-white ${
                    state.cli_logged_in ? 'bg-[var(--accent)]' : 'bg-[var(--text-muted)]'
                  }`}
                >
                  {(state.display_account_label || 'G')[0].toUpperCase()}
                </div>
                {!sidebarCollapsed && (
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[12px] font-medium text-[var(--text-primary)]">
                      {state.cli_logged_in
                        ? state.display_account_label || tr('Google 已登录', 'Google Signed In')
                        : tr('登录 Google 账号', 'Sign In Google')}
                    </div>
                  </div>
                )}
              </button>

              {accountMenuOpen && (
                <div className="anim-pop-up absolute bottom-full left-0 z-50 mb-2 w-56 rounded-2xl bg-[var(--bg-card)] p-1.5 shadow-[var(--shadow-float)]">
                  <div className="border-b border-[var(--border)] px-2.5 py-2">
                    <div className="text-[10.5px] font-medium text-[var(--text-muted)]">
                      {tr('当前账号', 'Account')}
                    </div>
                    <div className="mt-0.5 truncate text-xs font-semibold text-[var(--text-primary)]">
                      {state.cli_logged_in
                        ? state.display_account_label || tr('已登录', 'Signed in')
                        : tr('尚未登录', 'Not Signed In')}
                    </div>
                  </div>

                  <div className="py-1">
                    <button
                      type="button"
                      onClick={() => openSettings('general')}
                      className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--text-primary)] hover:bg-[var(--bg-hover)] cursor-pointer"
                    >
                      <Settings className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
                      <span>{tr('设置', 'Settings')}</span>
                    </button>

                    {state.app_lock?.enabled && (
                      <button
                        type="button"
                        onClick={() => {
                          setAccountMenuOpen(false)
                          void invokeAction('lock_app')
                        }}
                        className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--text-primary)] hover:bg-[var(--bg-hover)] cursor-pointer"
                      >
                        <Lock className="h-3.5 w-3.5 text-[var(--accent)]" />
                        <span>{tr('锁定应用', 'Lock App')}</span>
                      </button>
                    )}

                    {state.cli_logged_in ? (
                      <>
                        <button
                          type="button"
                          onClick={() => {
                            setAccountMenuOpen(false)
                            invokeAction('logout_account', { clear_local_data: false })
                          }}
                          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--danger)] hover:bg-[var(--danger-soft)] cursor-pointer"
                        >
                          <LogOut className="h-3.5 w-3.5" />
                          <span>{tr('退出登录', 'Sign Out')}</span>
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            setAccountMenuOpen(false)
                            const ok = await showConfirm({
                              tone: 'danger',
                              title: tr('退出并清除数据', 'Erase Data & Sign Out'),
                              message: tr(
                                '确认退出登录并清除本地网页登录态及已保存的密钥吗？',
                                'Sign out and clear local web sessions & saved keys?',
                              ),
                              confirmLabel: tr('清除并退出', 'Erase & Sign Out'),
                            })
                            if (ok) {
                              void invokeAction('logout_account', { clear_local_data: true })
                            }
                          }}
                          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--text-secondary)] hover:bg-[var(--danger-soft)] hover:text-[var(--danger)] cursor-pointer"
                        >
                          <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                          <span className="truncate">{tr('退出并清除数据', 'Erase Data & Sign Out')}</span>
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        onClick={() => {
                          setAccountMenuOpen(false)
                          invokeAction('start_oauth')
                        }}
                        className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs font-semibold text-[var(--accent)] hover:bg-[var(--accent-soft)] cursor-pointer"
                      >
                        <LogIn className="h-3.5 w-3.5" />
                        <span>{tr('登录 Google 账号', 'Sign In with Google')}</span>
                      </button>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        </aside>

        {/* Right Embedded Rounded Main Canvas */}
        <div
          className={`flex min-w-0 flex-1 flex-col overflow-hidden rounded-[14px] bg-[var(--bg-app)] shadow-[var(--shadow-canvas)] ${
            hideChromeForFocus ? 'my-1 mr-1' : 'my-2 mr-2'
          }`}
        >
          {/* Top Keep-Alive Module Tab Strip */}
          {!hideChromeForFocus && (
            <div className="flex h-9 shrink-0 items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--bg-rail)]/45 px-2.5">
            <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto py-1">
              {openTabs.map((tabId) => {
                const meta = moduleMetaMap[tabId] || {
                  label: tabId,
                  icon: <Sparkles className="h-3.5 w-3.5" />,
                }
                const isTabActive = activeTab === tabId
                return (
                  <div
                    key={tabId}
                    onClick={() => openOrFocusModule(tabId)}
                    role="tab"
                    aria-selected={isTabActive}
                    className={`group flex h-7 max-w-[180px] shrink-0 items-center gap-1.5 rounded-lg px-2.5 text-[12px] transition-all cursor-pointer ${
                      isTabActive
                        ? 'bg-[var(--bg-card)] font-semibold text-[var(--text-primary)] shadow-[var(--shadow-card)]'
                        : 'font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                    }`}
                  >
                    <span className={isTabActive ? 'text-[var(--accent)]' : 'text-[var(--text-muted)]'}>
                      {meta.icon}
                    </span>
                    <span className="truncate">{meta.label}</span>
                    {meta.dotTone && (
                      <span
                        className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                          meta.dotTone === 'success'
                            ? 'bg-[var(--success)]'
                            : meta.dotTone === 'accent'
                              ? 'bg-[var(--accent)]'
                              : 'bg-[var(--warning)]'
                        }`}
                      />
                    )}
                    {openTabs.length > 1 && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation()
                          closeModuleTab(tabId)
                        }}
                        title={tr('关闭页签 (Ctrl+W)', 'Close Tab (Ctrl+W)')}
                        className="ml-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center rounded text-[var(--text-muted)] opacity-65 transition-opacity hover:bg-[var(--seg-bg)] hover:text-[var(--text-primary)] group-hover:opacity-100 cursor-pointer"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    )}
                  </div>
                )
              })}
            </div>
            <button
              type="button"
              onClick={() => popOutModule(activeTab)}
              title={tr('在独立窗口打开当前页面', 'Open current workspace in standalone window')}
              className="inline-flex h-7 shrink-0 items-center gap-1 rounded-lg px-2 text-[11.5px] font-medium text-[var(--text-secondary)] transition-colors hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              <ExternalLink className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">{tr('新窗口', 'Pop Out')}</span>
            </button>
          </div>
          )}

          {/* Orphan Guard / Unconnected VM Warning Banner (Only when active orphan exists) */}
          {!caps.isOnline &&
            !caps.isPollingOrWaking &&
            (Boolean(state.orphan_guard?.active) || state.active_vm_count > 0 || state.active_sessions.length > 0) && (
              <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[var(--warning)]/30 bg-[var(--warning-soft)] px-4 py-2 text-xs">
                <div className="flex items-center gap-2 font-medium text-[var(--warning)]">
                  <AlertTriangle className="h-4 w-4 shrink-0" />
                  <span>
                    {state.orphan_guard?.active
                      ? tr(
                          `云端 ${state.orphan_guard.gpu || 'GPU'} 实例计费中 (${state.display_burn_rate.toFixed(2)} CU/h) · ${state.orphan_guard.remaining_sec}s 后无操作将自动释放`,
                          `Unconnected ${state.orphan_guard.gpu || 'GPU'} VM billing (${state.display_burn_rate.toFixed(2)} CU/h) · Auto-releasing in ${state.orphan_guard.remaining_sec}s`,
                        )
                      : tr(
                          `检测到后台仍有 ${Math.max(state.active_vm_count, state.active_sessions.length)} 台未连接的云端实例`,
                          `Detected ${Math.max(state.active_vm_count, state.active_sessions.length)} unconnected Colab GPU VM(s)`,
                        )}
                  </span>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={state.is_waking_colab}
                    onClick={() => invokeAction('hot_redeploy_colab')}
                    className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--accent)] px-2.5 text-[11px] font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer"
                  >
                    <RefreshCw className="h-3 w-3" />
                    {tr('恢复连接', 'Reconnect')}
                  </button>
                  {state.orphan_guard?.active && (
                    <button
                      type="button"
                      onClick={() => invokeAction('cancel_orphan_guard')}
                      className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--bg-card)] px-2.5 text-[11px] font-medium text-[var(--text-primary)] shadow-[var(--shadow-card)] cursor-pointer"
                    >
                      {tr('暂不释放', 'Keep Alive')}
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={state.is_releasing_colab}
                    onClick={() => invokeAction('release_all_vms')}
                    className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--danger)] px-2.5 text-[11px] font-semibold text-white hover:brightness-110 disabled:opacity-45 cursor-pointer"
                  >
                    <Square className="h-3 w-3" />
                    {tr('释放显卡', 'Release VM')}
                  </button>
                </div>
              </div>
            )}

          {/* Persistent ComfyUI Mount when open in tabs or running */}
          {(openTabs.includes('comfyui') || (state.comfy_running && Boolean(state.comfy_local_url))) && (
            <main className={activeTab === 'comfyui' ? 'min-h-0 flex-1 overflow-hidden' : 'hidden'}>
              <ComfyUiPage state={effectiveState} onOpenSettings={openSettings} />
            </main>
          )}

          {/* Keep-Alive Full-bleed Workspaces (Hide inactive tabs instead of unmounting) */}
          {openTabs.includes('agent_workbench') && (
            <main
              className={
                activeTab === 'agent_workbench'
                  ? 'flex min-h-0 flex-1 flex-col overflow-hidden'
                  : 'hidden'
              }
            >
              <AgentWorkbenchPage
                state={effectiveState}
                onOpenSettings={openSettings}
                nativeOverlayBlocked={nativeOverlayBlocked || activeTab !== 'agent_workbench'}
              />
            </main>
          )}
          {openTabs.includes('task_center') && (
            <main
              className={
                activeTab === 'task_center'
                  ? 'flex min-h-0 flex-1 flex-col overflow-hidden'
                  : 'hidden'
              }
            >
              <TaskCenterPage state={effectiveState} />
            </main>
          )}
          {openTabs.includes('media_studio') && (
            <main
              className={
                activeTab === 'media_studio'
                  ? 'flex min-h-0 flex-1 flex-col overflow-hidden'
                  : 'hidden'
              }
            >
              <MediaStudioPage
                state={effectiveState}
                isActive={activeTab === 'media_studio'}
                nativeOverlayBlocked={nativeOverlayBlocked || activeTab !== 'media_studio'}
                chromeCollapsed={hideChromeForFocus}
                onToggleChromeCollapsed={(next) => setHideChromeForFocus(next)}
                onExpandPrompt={() => setPromptModalOpen(true)}
                onOpenSettings={openSettings}
              />
            </main>
          )}
          {openTabs.includes('research') && (
            <main
              className={
                activeTab === 'research'
                  ? 'flex min-h-0 flex-1 flex-col overflow-hidden'
                  : 'hidden'
              }
            >
              <ResearchPage
                state={effectiveState}
                onOpenSettings={openSettings}
                nativeOverlayBlocked={nativeOverlayBlocked || activeTab !== 'research'}
              />
            </main>
          )}
          {openTabs.includes('cloud_models') && (
            <main
              className={
                activeTab === 'cloud_models'
                  ? 'flex min-h-0 flex-1 flex-col overflow-hidden'
                  : 'hidden'
              }
            >
              <CloudModelsPage
                state={effectiveState}
                onOpenCustomModal={(initialRepo?: string) => {
                  setCustomModalInitialRepo(initialRepo || '')
                  setCustomModalOpen(true)
                }}
                onOpenSettings={openSettings}
              />
            </main>
          )}
          {openTabs.includes('settings') && (
            <main
              className={
                isSettingsActive ? 'flex min-h-0 flex-1 flex-col overflow-hidden' : 'hidden'
              }
            >
              <SettingsPage
                state={effectiveState}
                activeGroup={settingsGroup}
                onSelectGroup={setSettingsGroup}
                onOpenGuide={() => setGuideOpen(true)}
              />
            </main>
          )}

          {/* Collapsible Live Log Drawer (ONLY opened from bottom status bar) */}
          {showLogs && (
            <section className="anim-slide-up flex h-52 shrink-0 flex-col border-t border-[var(--border)] bg-[var(--bg-card)]">
              <div className="flex items-center justify-between border-b border-[var(--border)] px-3.5 py-1.5">
                <div className="flex items-center gap-2">
                  <ScrollText className="h-3.5 w-3.5 text-[var(--accent)]" />
                  <span className="text-xs font-semibold text-[var(--text-primary)]">
                    {tr('运行日志', 'Console Logs')}
                  </span>
                  <div className="flex items-center gap-0.5 rounded-lg bg-[var(--seg-bg)] p-0.5 text-[11px]">
                    {(
                      [
                        ['all', tr('全部', 'All')],
                        ['error', tr('异常', 'Errors')],
                        ['local', tr('本机', 'Local')],
                        ['remote', tr('云端', 'Cloud')],
                      ] as const
                    ).map(([fid, flabel]) => (
                      <button
                        key={fid}
                        type="button"
                        onClick={() => setLogFilter(fid)}
                        className={`rounded-md px-2 py-0.5 cursor-pointer ${
                          logFilter === fid
                            ? 'bg-[var(--seg-active)] font-semibold text-[var(--text-primary)] shadow-[var(--seg-shadow)]'
                            : 'text-[var(--text-secondary)]'
                        }`}
                      >
                        {flabel}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => invokeAction('clear_logs')}
                    className="inline-flex h-6 items-center gap-1 rounded-md px-2 text-[11px] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--danger)] cursor-pointer"
                  >
                    <Trash2 className="h-3 w-3" />
                    {tr('清空', 'Clear')}
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowLogs(false)}
                    className="inline-flex h-6 w-6 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-[var(--bg-hover)] cursor-pointer"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto bg-[var(--code-bg)] px-3.5 py-2 font-mono text-[11px] leading-relaxed text-[var(--code-fg)] selectable">
                {filteredLogs.length === 0 ? (
                  <div className="py-4 text-center text-[var(--text-muted)]">
                    {tr('暂无日志记录', 'No matching log entries')}
                  </div>
                ) : (
                  filteredLogs.map((line, i) => (
                    <div key={i} className="whitespace-pre-wrap break-all">
                      {line}
                    </div>
                  ))
                )}
              </div>
            </section>
          )}
        </div>
      </div>

      {/* ── 30PX COMPACT BOTTOM STATUS BAR (Single source of logs & telemetry) ── */}
      <footer className="flex h-[30px] shrink-0 items-center justify-between gap-3 px-3 text-[11px] text-[var(--text-secondary)]">
        {/* Left: Compact GPU Status */}
        <div className="relative flex shrink-0 items-center" ref={instanceInfoRef}>
          <button
            type="button"
            onClick={() =>
              caps.isOnline
                ? setInstanceInfoOpen((v) => !v)
                : invokeAction('set_nav_page', { page: 'cloud_models' })
            }
            className="flex h-6 items-center gap-1.5 rounded-md px-2 hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                caps.isOnline
                  ? 'bg-[var(--success)]'
                  : caps.isPollingOrWaking
                    ? 'animate-pulse bg-[var(--warning)]'
                    : 'bg-[var(--text-muted)]'
              }`}
            />
            {caps.isOnline ? (
              <span className="flex items-center gap-1.5">
                <span className="font-medium text-[var(--text-primary)]">{state.gpu_name || 'GPU'}</span>
                {state.vram_total_gb > 0 && (
                  <span className="font-kpi-num font-mono text-[var(--accent)]">
                    {state.vram_used_gb.toFixed(0)}/{state.vram_total_gb.toFixed(0)} GB
                  </span>
                )}
              </span>
            ) : caps.isPollingOrWaking ? (
              <span className="font-medium text-[var(--warning)]">
                {tr('正在连接 GPU...', 'Connecting GPU...')}
              </span>
            ) : (
              <span>
                {tr('待机', 'Idle')} ·{' '}
                <span className="font-kpi-num font-mono text-[var(--text-primary)]">
                  {state.display_remaining_cu.toFixed(1)} CU
                </span>
              </span>
            )}
          </button>

          {instanceInfoOpen && caps.isOnline && (
            <div className="anim-pop-up absolute bottom-full left-0 z-50 mb-1.5 w-68 rounded-2xl bg-[var(--bg-card)] p-3 text-xs shadow-[var(--shadow-float)]">
              <div className="mb-2 flex items-center justify-between font-semibold text-[var(--text-primary)]">
                <span>{tr('云端实例', 'Cloud Instance')}</span>
                <button
                  type="button"
                  onClick={() => invokeAction('check_colab_status')}
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--accent)] hover:underline cursor-pointer"
                >
                  <RefreshCw className="h-3 w-3" />
                  {tr('刷新', 'Refresh')}
                </button>
              </div>
              <div className="flex flex-col gap-1.5 text-[11.5px]">
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">{tr('显卡', 'GPU')}</span>
                  <span className="font-medium">{state.gpu_name || 'GPU'}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">{tr('余额 / 速率', 'Balance / Rate')}</span>
                  <span className="font-kpi-num font-mono">
                    {state.display_remaining_cu.toFixed(1)} CU ({state.display_burn_rate.toFixed(2)}/h)
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">{tr('运行时长', 'Uptime')}</span>
                  <span className="font-kpi-num font-mono">{formatDuration(state.uptime_seconds)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--text-muted)]">{tr('云盘挂载', 'Drive')}</span>
                  <span className={state.drive_persisted ? 'font-medium text-[var(--success)]' : 'text-[var(--text-muted)]'}>
                    {state.drive_persisted ? tr('已挂载', 'Mounted') : tr('未挂载', 'Unmounted')}
                  </span>
                </div>
              </div>
              <div className="mt-2.5 flex justify-end border-t border-[var(--border)] pt-2">
                <button
                  type="button"
                  onClick={() => {
                    setInstanceInfoOpen(false)
                    invokeAction('set_nav_page', { page: 'cloud_models' })
                  }}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-[var(--accent)] hover:underline cursor-pointer"
                >
                  <span>{tr('前往算力与模型', 'Open Compute')}</span>
                  <ExternalLink className="h-3 w-3" />
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Center: ONLY Log Trigger (Single-line summary + count -> opens drawer) */}
        <button
          type="button"
          data-testid="bottom-log-trigger"
          onClick={() => setShowLogs((v) => !v)}
          title={tr('点击展开或收起运行日志', 'Click to toggle logs')}
          className={`flex h-6 min-w-0 flex-1 items-center justify-center gap-2 rounded-md px-2.5 transition-colors cursor-pointer ${
            showLogs ? 'bg-[var(--accent-soft)] text-[var(--accent)]' : 'hover:bg-[var(--bg-hover)]'
          }`}
        >
          <ScrollText className="h-3 w-3 shrink-0 opacity-75" />
          <span className="min-w-0 truncate font-mono text-[10.5px]">{lastLogLine}</span>
          {state.live_console_lines.length > 0 && (
            <span className="shrink-0 rounded-full bg-[var(--seg-bg)] px-1.5 font-mono text-[10px] text-[var(--text-muted)]">
              {state.live_console_lines.length}
            </span>
          )}
        </button>

        {/* Right: Minimal Gateway Link + Theme Toggle */}
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            onClick={() => openSettings('keys_tools')}
            title={tr('打开本机接口与密钥设置', 'Open Keys & API Settings')}
            className="flex h-6 items-center gap-1.5 rounded-md px-2 hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                state.local_gateway_running ? 'bg-[var(--success)]' : 'bg-[var(--text-muted)]'
              }`}
            />
            <Activity className="h-3 w-3 opacity-75" />
            <span className="font-mono text-[10.5px]">
              {tr('网关', 'API')} :{state.local_gateway_port}
            </span>
          </button>

          <LanguageSelector language={effectiveState.language} compact direction="up" align="right" />

          <button
            type="button"
            onClick={() => invokeAction('set_theme', { theme_id: nextTheme })}
            title={isDarkTheme ? tr('切换浅色模式', 'Switch to Light') : tr('切换深色模式', 'Switch to Dark')}
            className="inline-flex h-6 w-6 items-center justify-center rounded-md hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            {isDarkTheme ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
          </button>
        </div>
      </footer>

      {/* Non-settings Modals */}
      <CustomModelModal
        open={customModalOpen}
        state={state}
        initialRepoId={customModalInitialRepo}
        onClose={() => {
          setCustomModalOpen(false)
          setCustomModalInitialRepo('')
        }}
      />
      <ExpandedPromptModal open={promptModalOpen} state={state} onClose={() => setPromptModalOpen(false)} />
      <OnboardingModal open={guideOpen} state={state} onClose={() => setGuideOpen(false)} />
      <CloseConfirmModal state={state} />
    </div>
  )
}
