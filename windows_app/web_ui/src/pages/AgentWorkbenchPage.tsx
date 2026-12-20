import { createTr } from '../i18n'
import React, { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  Archive,
  ArchiveRestore,
  ArrowUp,
  Bot,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Copy,
  ExternalLink,
  FileCode2,
  FolderOpen,
  FolderPlus,
  Globe,
  Home,
  Loader2,
  MoreVertical,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  Sparkles,
  Square,
  Terminal,
  Trash2,
  Wrench,
  X,
  XCircle,
} from 'lucide-react'
import { copyToClipboard, invokeAction, pickLocalDirectory } from '../api'
import { useAppDialog } from '../components/AppDialogProvider'
import type {
  AgentEffortLevel,
  AgentPendingApproval,
  AgentPermissionMode,
  AgentSession,
  AgentToolCall,
  AppState,
  SettingsTabId,
} from '../types'
import { computeCapabilities } from '../utils/capability'
import { MarkdownRenderer } from '../components/MarkdownRenderer'
import { Badge, SegmentedControl } from '../components/UiPrimitives'
import { useNativeWebEmbed } from '../utils/useNativeWebEmbed'

const LEFT_WIDTH_KEY = 'omnihub_agent_left_width'

function loadSavedLeftWidth(): number {
  try {
    const raw = Number(localStorage.getItem(LEFT_WIDTH_KEY))
    if (Number.isFinite(raw) && raw >= 200 && raw <= 440) return raw
  } catch {
    // ignore storage errors
  }
  return 264
}

function mapToolDisplay(name: string, tr: (zh: string, en: string) => string): {
  label: string
  kind: 'read' | 'edit' | 'shell' | 'other'
} {
  switch (name) {
    case 'Read':
      return { label: tr('读取文件', 'Read'), kind: 'read' }
    case 'Edit':
      return { label: tr('修改文件', 'Edit'), kind: 'edit' }
    case 'Write':
      return { label: tr('写入文件', 'Write'), kind: 'edit' }
    case 'Bash':
    case 'PowerShell':
      return { label: tr('执行命令', 'Run Command'), kind: 'shell' }
    case 'Grep':
      return { label: tr('搜索代码', 'Grep'), kind: 'read' }
    case 'Glob':
    case 'LS':
      return { label: tr('查找文件', 'Find Files'), kind: 'read' }
    case 'Task':
      return { label: tr('子任务', 'Subagent'), kind: 'other' }
    case 'WebSearch':
    case 'WebFetch':
      return { label: tr('网页检索', 'Web'), kind: 'read' }
    default:
      return { label: name, kind: 'other' }
  }
}

function EditDiffView({ inputData }: { inputData: Record<string, unknown> }) {
  const oldStr = typeof inputData.old_string === 'string' ? inputData.old_string : ''
  const newStr = typeof inputData.new_string === 'string' ? inputData.new_string : ''
  if (!oldStr && !newStr) return null
  return (
    <div className="overflow-x-auto rounded-lg border border-[var(--border)] bg-[var(--code-bg)] p-2 font-mono text-[11px] leading-relaxed">
      {oldStr &&
        oldStr.split('\n').map((line, i) => (
          <div key={`o-${i}`} className="bg-red-500/15 px-1.5 text-red-300">
            - {line}
          </div>
        ))}
      {newStr &&
        newStr.split('\n').map((line, i) => (
          <div key={`n-${i}`} className="bg-emerald-500/15 px-1.5 text-emerald-300">
            + {line}
          </div>
        ))}
    </div>
  )
}

function ToolCallRow({ tc, tr }: { tc: AgentToolCall; tr: (zh: string, en: string) => string }) {
  const [open, setOpen] = useState(false)
  const meta = mapToolDisplay(tc.name, tr)

  const icon =
    meta.kind === 'read' ? (
      <Search className="h-3.5 w-3.5 text-[var(--text-muted)]" />
    ) : meta.kind === 'edit' ? (
      <FileCode2 className="h-3.5 w-3.5 text-[var(--accent)]" />
    ) : meta.kind === 'shell' ? (
      <Terminal className="h-3.5 w-3.5 text-[var(--text-muted)]" />
    ) : (
      <Wrench className="h-3.5 w-3.5 text-[var(--text-muted)]" />
    )

  const statusNode =
    tc.status === 'running' ? (
      <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--accent)]" />
    ) : tc.status === 'done' ? (
      <CheckCircle2 className="h-3.5 w-3.5 text-[var(--success)]" />
    ) : tc.status === 'denied' ? (
      <XCircle className="h-3.5 w-3.5 text-[var(--warning)]" />
    ) : (
      <XCircle className="h-3.5 w-3.5 text-[var(--danger)]" />
    )

  const isEditDiff =
    tc.name === 'Edit' &&
    (typeof tc.input_data?.old_string === 'string' || typeof tc.input_data?.new_string === 'string')

  return (
    <div className="overflow-hidden rounded-lg border border-[var(--border)] bg-[var(--bg-subtle)]/40">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="flex w-full items-center justify-between gap-2 px-3 py-1.5 text-left text-xs hover:bg-[var(--bg-hover)] cursor-pointer"
      >
        <div className="flex min-w-0 flex-1 items-center gap-2">
          {icon}
          <span className="shrink-0 font-medium text-[var(--text-primary)]">{meta.label}</span>
          {tc.input_summary && (
            <span className="truncate font-mono text-[11px] text-[var(--text-muted)]" title={tc.input_summary}>
              {tc.input_summary}
            </span>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {statusNode}
          {open ? (
            <ChevronDown className="h-3.5 w-3.5 text-[var(--text-muted)]" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5 text-[var(--text-muted)]" />
          )}
        </div>
      </button>

      {open && (
        <div className="flex flex-col gap-2 border-t border-[var(--border)] px-2.5 py-2 text-xs">
          {isEditDiff ? (
            <EditDiffView inputData={tc.input_data} />
          ) : Object.keys(tc.input_data || {}).length > 0 ? (
            <pre className="max-h-40 overflow-auto rounded-md bg-[var(--bg-card)] p-2 font-mono text-[11px] text-[var(--text-secondary)] selectable">
              {JSON.stringify(tc.input_data, null, 2)}
            </pre>
          ) : null}

          {tc.output && (
            <pre className="max-h-48 overflow-auto rounded-md bg-[var(--code-bg)] p-2 font-mono text-[11px] text-[var(--code-fg)] selectable">
              {tc.output}
            </pre>
          )}
        </div>
      )}
    </div>
  )
}

function ApprovalBanner({
  sessionId,
  approval,
  pendingCount = 1,
  tr,
}: {
  sessionId: string
  approval: AgentPendingApproval
  pendingCount?: number
  tr: (zh: string, en: string) => string
}) {
  const [busy, setBusy] = useState(false)
  const meta = mapToolDisplay(approval.tool_name, tr)
  const hasDiff =
    approval.tool_name === 'Edit' &&
    (typeof approval.tool_input?.old_string === 'string' || typeof approval.tool_input?.new_string === 'string')

  const respond = async (decision: 'allow' | 'allow_session' | 'deny') => {
    setBusy(true)
    try {
      await invokeAction('agent_respond_approval', {
        session_id: sessionId,
        request_id: approval.request_id,
        decision,
      })
    } finally {
      setBusy(false)
    }
  }

  const remainingCount = Math.max(0, pendingCount - 1)

  return (
    <div className="rounded-xl border border-[var(--warning)]/45 bg-[var(--warning-soft)] p-3.5">
      <div className="flex items-center justify-between gap-2 text-xs font-bold text-[var(--warning)]">
        <div className="flex items-center gap-2">
          <ShieldAlert className="h-4 w-4 shrink-0" />
          <span>
            {tr(`等待确认：${meta.label}`, `Approval Required: ${meta.label}`)} ({approval.tool_name})
          </span>
        </div>
        {remainingCount > 0 && (
          <span className="shrink-0 rounded-full bg-[var(--warning)]/15 px-2 py-0.5 text-[11px] font-semibold">
            {tr(`还有 ${remainingCount} 项待确认`, `+${remainingCount} more pending`)}
          </span>
        )}
      </div>

      <div className="mt-2">
        {hasDiff ? (
          <EditDiffView inputData={approval.tool_input} />
        ) : (
          <pre className="max-h-40 overflow-auto rounded-lg border border-[var(--border)] bg-[var(--bg-card)] p-2.5 font-mono text-[11px] text-[var(--text-primary)] selectable">
            {approval.summary || JSON.stringify(approval.tool_input, null, 2)}
          </pre>
        )}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={busy}
          onClick={() => respond('allow')}
          className="inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-50 cursor-pointer"
        >
          <Check className="h-3.5 w-3.5" />
          {tr('允许', 'Allow')}
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => respond('allow_session')}
          className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--accent)]/45 bg-[var(--bg-card)] px-3 text-xs font-semibold text-[var(--accent)] hover:bg-[var(--accent-soft)] disabled:opacity-50 cursor-pointer"
        >
          {tr('本会话放行此类', 'Allow for Session')}
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => respond('deny')}
          className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--danger)]/40 bg-[var(--bg-card)] px-3 text-xs font-semibold text-[var(--danger)] hover:bg-[var(--danger-soft)] disabled:opacity-50 cursor-pointer"
        >
          <X className="h-3.5 w-3.5" />
          {tr('拒绝', 'Deny')}
        </button>
      </div>
    </div>
  )
}

type WorkbenchMode = 'claude_code' | 'google_aistudio'

export function AgentWorkbenchPage({
  state,
  onOpenSettings,
  nativeOverlayBlocked = false,
}: {
  state: AppState
  onOpenSettings: (tab: SettingsTabId) => void
  nativeOverlayBlocked?: boolean
}) {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)
  const caps = computeCapabilities(state)
  const { showAlert, showConfirm } = useAppDialog()
  const workbenchMode: WorkbenchMode = state.agent_workbench_mode || 'claude_code'
  const shouldShowAiStudioEmbed = workbenchMode === 'google_aistudio' && !nativeOverlayBlocked

  const { hostRef: aiStudioHostRef, syncRect: syncAiStudioRect } = useNativeWebEmbed({
    actionName: 'embedded_aistudio_sync',
    supported: Boolean(state.embedded_aistudio_supported),
    visible: shouldShowAiStudioEmbed,
  })

  const wb = state.agent_workbench || {
    projects: [],
    sessions: [],
    active_session_id: '',
    running_count: 0,
    waiting_approval_count: 0,
  }

  const activeSession: AgentSession | null =
    wb.sessions.find((s) => s.id === wb.active_session_id) ||
    wb.sessions.find((s) => !s.archived) ||
    wb.sessions[0] ||
    null
  const activeProject = activeSession
    ? wb.projects.find((p) => p.id === activeSession.project_id) || null
    : null

  // Left resizable & collapsible panel state
  const [leftWidth, setLeftWidth] = useState<number>(loadSavedLeftWidth)
  const [leftCollapsed, setLeftCollapsed] = useState(false)
  const [isDraggingLeft, setIsDraggingLeft] = useState(false)

  // Right inspector state (accessible on any viewport via toggle)
  const [showInspector, setShowInspector] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth >= 1320 : true,
  )

  // Session management UI state (rename / menu / archived drawer)
  const [menuSessionId, setMenuSessionId] = useState<string | null>(null)
  const [renamingSessionId, setRenamingSessionId] = useState<string | null>(null)
  const [renameDraft, setRenameDraft] = useState('')
  const [archivedOpen, setArchivedOpen] = useState(false)

  const [draft, setDraft] = useState('')
  const [expandedThink, setExpandedThink] = useState<Record<string, boolean>>({})
  const [collapsedProjects, setCollapsedProjects] = useState<Record<string, boolean>>({})
  const chatEndRef = useRef<HTMLDivElement>(null)
  const latestWidthRef = useRef<number>(leftWidth)
  latestWidthRef.current = leftWidth

  const lastMsg = activeSession?.messages[activeSession.messages.length - 1]
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [
    activeSession?.id,
    activeSession?.messages.length,
    lastMsg?.content.length,
    activeSession?.pending_approval?.request_id,
  ])

  // Close session context menu on outside click
  useEffect(() => {
    if (!menuSessionId) return
    const close = () => setMenuSessionId(null)
    window.addEventListener('click', close)
    return () => window.removeEventListener('click', close)
  }, [menuSessionId])

  // Drag-resize handler for left panel border
  const startLeftResize = (ev: React.MouseEvent) => {
    ev.preventDefault()
    const startX = ev.clientX
    const startW = latestWidthRef.current
    setIsDraggingLeft(true)
    document.body.style.userSelect = 'none'
    document.body.style.cursor = 'col-resize'

    const onMove = (moveEv: MouseEvent) => {
      const next = Math.max(200, Math.min(440, startW + (moveEv.clientX - startX)))
      setLeftWidth(next)
    }
    const onUp = () => {
      setIsDraggingLeft(false)
      document.body.style.userSelect = ''
      document.body.style.cursor = ''
      try {
        localStorage.setItem(LEFT_WIDTH_KEY, String(latestWidthRef.current))
      } catch {
        // ignore
      }
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mouseup', onUp)
    }

    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
  }

  const handleOpenProject = async () => {
    const dir = await pickLocalDirectory()
    if (dir) {
      await invokeAction('agent_add_project', { path: dir })
    }
  }

  const beginRename = (sess: AgentSession) => {
    setMenuSessionId(null)
    setRenamingSessionId(sess.id)
    setRenameDraft(sess.title)
  }

  const commitRename = async (sessId: string) => {
    const next = renameDraft.trim()
    setRenamingSessionId(null)
    if (next) {
      await invokeAction('agent_rename_session', { session_id: sessId, title: next })
    }
  }

  // LLM / Coding models list (loaded first)
  const llmModels = useMemo(() => {
    const all = state.all_models.filter((m) => m.modality === 'llm_vlm')
    return [...all].sort((a, b) => {
      const aLoaded = state.loaded_model_ids.includes(a.id) ? 0 : 1
      const bLoaded = state.loaded_model_ids.includes(b.id) ? 0 : 1
      return aLoaded - bLoaded
    })
  }, [state.all_models, state.loaded_model_ids])

  const selectedModelSpec = activeSession?.model_id
    ? llmModels.find((m) => m.id === activeSession.model_id) || null
    : null
  const isSpecificModelUnloaded =
    Boolean(selectedModelSpec) && !state.loaded_model_ids.includes(selectedModelSpec!.id)

  const effectiveModelLabel = selectedModelSpec
    ? selectedModelSpec.name
    : caps.loadedLlmModel
      ? caps.loadedLlmModel.name
      : tr('未加载模型', 'No Model')

  const isBusy = activeSession?.status === 'running' || activeSession?.status === 'waiting_approval'
  const effectiveReady = caps.canUseAgent && !isSpecificModelUnloaded
  const effectiveDisabledReason = !caps.canUseAgent
    ? caps.disabledReasonAgent
    : isSpecificModelUnloaded
      ? tr(
          `所选模型 ${selectedModelSpec?.name} 尚未加载到 GPU，请先加载或切换为已加载模型`,
          `${selectedModelSpec?.name} is not loaded on GPU`,
        )
      : ''
  const canSend = effectiveReady && Boolean(activeSession) && !isBusy

  const handleSend = async () => {
    if (!activeSession || !canSend) return
    const text = draft.trim()
    if (!text) return
    setDraft('')
    const res = await invokeAction<{ ok: boolean; message?: string }>('agent_send_message', {
      session_id: activeSession.id,
      content: text,
    })
    if (!res.ok) {
      setDraft(text)
      void showAlert({ tone: 'error', title: tr('发送失败', 'Send Failed'), message: res.message || tr('发送失败', 'Failed to send') })
    }
  }

  // Extract touched files & tool activity stats for Right Overview Inspector
  const sessionStats = useMemo(() => {
    const editedFiles: Array<{ path: string; status: string }> = []
    const seen = new Set<string>()
    let readCount = 0
    let shellCount = 0

    for (const m of activeSession?.messages || []) {
      for (const tc of m.tool_calls) {
        if (tc.name === 'Edit' || tc.name === 'Write') {
          const fp = String(tc.input_data?.file_path || tc.input_summary || '').trim()
          if (fp && !seen.has(fp)) {
            seen.add(fp)
            editedFiles.push({ path: fp, status: tc.status })
          }
        } else if (tc.name === 'Read' || tc.name === 'Grep' || tc.name === 'Glob' || tc.name === 'LS') {
          readCount += 1
        } else if (tc.name === 'Bash' || tc.name === 'PowerShell') {
          shellCount += 1
        }
      }
    }
    return { editedFiles, readCount, shellCount }
  }, [activeSession?.messages])

  const archivedSessions = wb.sessions.filter((s) => s.archived)
  const activeTasksElsewhere = wb.sessions.filter(
    (s) => !s.archived && (s.status === 'running' || s.status === 'waiting_approval'),
  )

  const permModes: Array<{ id: AgentPermissionMode; zh: string; en: string; tipZh: string; tipEn: string }> = [
    {
      id: 'smart',
      zh: '自动确认',
      en: 'Auto Confirm',
      tipZh: '读取自动放行，修改或命令执行前确认',
      tipEn: 'Auto-allow reads; ask before edits or commands',
    },
    {
      id: 'auto',
      zh: '全自动',
      en: 'Auto',
      tipZh: '全程自动修改文件并执行命令',
      tipEn: 'Execute edits and commands automatically',
    },
    {
      id: 'plan',
      zh: '只读模式',
      en: 'Read Only',
      tipZh: '仅分析读取，禁止写操作与命令',
      tipEn: 'Read and analyze only',
    },
  ]

  const effortOptions: Array<{ id: AgentEffortLevel; zh: string; en: string }> = [
    { id: 'low', zh: '思考: 极简', en: 'Effort: Low' },
    { id: 'medium', zh: '思考: 均衡', en: 'Effort: Med' },
    { id: 'high', zh: '思考: 深度', en: 'Effort: High' },
    { id: 'xhigh', zh: '思考: 超深度', en: 'Effort: Extra' },
    { id: 'max', zh: '思考: 极限', en: 'Effort: Max' },
  ]

  const quickPrompts = [
    tr('梳理当前项目目录结构与核心模块职责', 'Summarize project layout & architecture'),
    tr('排查近期代码中的潜在缺陷并修复', 'Check codebase for bugs & fix them'),
    tr('为核心模块补充单元测试并运行验证', 'Add unit tests & verify'),
  ]

  return (
    <div className="flex h-full w-full min-h-0 flex-col overflow-hidden bg-[var(--bg-app)]">
      {/* ── UNIFIED 52PX GLASS TOPBAR WITH MODE SWITCHER ── */}
      <header className="glass-topbar flex h-[52px] shrink-0 items-center justify-between gap-3 px-4">
        <div className="flex min-w-0 flex-1 items-center gap-2.5 pr-2">
          {workbenchMode === 'claude_code' && leftCollapsed && (
            <button
              type="button"
              title={tr('展开项目侧栏', 'Show projects sidebar')}
              onClick={() => setLeftCollapsed(false)}
              className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              <PanelLeftOpen className="h-4 w-4" />
            </button>
          )}
          {workbenchMode === 'google_aistudio' ? (
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-[var(--accent)]" />
              <span className="text-[13.5px] font-semibold tracking-tight text-[var(--text-primary)]">
                Google AI Studio
              </span>
            </div>
          ) : activeProject && activeSession ? (
            <div className="flex min-w-0 items-center gap-1.5">
              <span className="truncate text-xs font-medium text-[var(--text-secondary)]" title={activeProject.path}>
                {activeProject.name}
              </span>
              <span className="text-[var(--text-muted)]">/</span>
              <span className="truncate text-[13px] font-semibold text-[var(--text-primary)]">
                {activeSession.title}
              </span>
              {activeSession.archived && <Badge tone="neutral">{tr('已归档', 'Archived')}</Badge>}
              {activeSession.status_detail && (
                <Badge
                  tone={
                    activeSession.status === 'error'
                      ? 'danger'
                      : activeSession.status === 'waiting_approval'
                        ? 'warning'
                        : 'accent'
                  }
                >
                  {activeSession.status_detail}
                </Badge>
              )}
            </div>
          ) : (
            <span className="text-[13.5px] font-semibold tracking-tight text-[var(--text-primary)]">
              {tr('AI 编程', 'AI Coding')}
            </span>
          )}
        </div>

        {/* Center Mode Switcher (Scheme A) */}
        <SegmentedControl<WorkbenchMode>
          value={workbenchMode}
          onChange={(next) => invokeAction('set_agent_workbench_mode', { mode: next })}
          className="shrink-0"
          options={[
            { id: 'claude_code', label: tr('编程代理', 'Coding Agent') },
            { id: 'google_aistudio', label: 'Google AI Studio' },
          ]}
        />

        {/* Right Contextual Actions */}
        <div className="flex flex-1 shrink-0 items-center justify-end gap-1.5">
          {workbenchMode === 'google_aistudio' ? (
            <>
              {state.embedded_aistudio_supported && (
                <>
                  <button
                    type="button"
                    onClick={() => syncAiStudioRect('home')}
                    title={tr('返回首页', 'Home')}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-2.5 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
                  >
                    <Home className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
                    <span className="hidden lg:inline">{tr('首页', 'Home')}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => syncAiStudioRect('reload')}
                    title={tr('刷新页面', 'Reload')}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-2.5 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
                  >
                    <RefreshCw className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
                    <span className="hidden md:inline">{tr('刷新', 'Reload')}</span>
                  </button>
                </>
              )}
              <button
                type="button"
                onClick={() => invokeAction('open_url', { url: 'https://aistudio.google.com' })}
                title={tr('用电脑默认浏览器打开', 'Open in system browser')}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-2.5 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
              >
                <Globe className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
                <span className="hidden lg:inline">{tr('浏览器', 'Browser')}</span>
              </button>
              <button
                type="button"
                onClick={() => invokeAction('open_aistudio_window', { url: 'https://aistudio.google.com' })}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                <span>{tr('独立窗口', 'Popout')}</span>
              </button>
            </>
          ) : (
            <>
              {activeSession && activeSession.messages.length > 0 && (
                <button
                  type="button"
                  title={tr('清空当前会话记录', 'Clear thread')}
                  onClick={async () => {
                    const ok = await showConfirm({
                      tone: 'danger',
                      title: tr('清空当前对话', 'Clear Thread'),
                      message: tr('确认清空当前对话记录？', 'Clear all messages in this thread?'),
                      confirmLabel: tr('清空', 'Clear'),
                    })
                    if (ok) void invokeAction('agent_clear_session', { session_id: activeSession.id })
                  }}
                  className="inline-flex h-7 items-center gap-1 rounded-lg px-2 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--danger)] cursor-pointer"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  {tr('清空', 'Clear')}
                </button>
              )}
              <button
                type="button"
                title={showInspector ? tr('收起右侧概览栏', 'Hide inspector') : tr('展开右侧概览栏', 'Show inspector')}
                onClick={() => setShowInspector(!showInspector)}
                className="flex h-7 w-7 items-center justify-center rounded-lg text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                {showInspector ? <PanelRightClose className="h-4 w-4" /> : <PanelRightOpen className="h-4 w-4" />}
              </button>
            </>
          )}
        </div>
      </header>

      {/* ── BODY: GOOGLE AI STUDIO EMBEDDED HOST OR LOCAL CLAUDE WORKBENCH ── */}
      {workbenchMode === 'google_aistudio' ? (
        <div ref={aiStudioHostRef} className="relative flex min-h-0 flex-1 items-center justify-center bg-[var(--bg-card)]">
          {state.embedded_aistudio_supported ? (
            <div className="flex flex-col items-center gap-3 px-6 text-center">
              <div className="h-7 w-7 animate-spin rounded-full border-2 border-[var(--accent)] border-t-transparent" />
              <div className="text-xs font-medium text-[var(--text-secondary)]">
                {tr('正在加载 Google AI Studio...', 'Loading Google AI Studio...')}
              </div>
              {nativeOverlayBlocked && (
                <div className="text-[11px] text-[var(--text-muted)]">
                  {tr('关闭弹窗或菜单后将恢复显示', 'Close popup or menu to resume view')}
                </div>
              )}
            </div>
          ) : (
            <div className="flex max-w-md flex-col items-center gap-4 px-6 text-center">
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--accent-soft)] text-[var(--accent)]">
                <Sparkles className="h-6 w-6" />
              </div>
              <div>
                <h2 className="text-sm font-semibold text-[var(--text-primary)]">Google AI Studio</h2>
              </div>
              <div className="flex items-center gap-2.5">
                <button
                  type="button"
                  onClick={() => invokeAction('open_aistudio_window', { url: 'https://aistudio.google.com' })}
                  className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-[var(--accent)] px-4 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  {tr('打开独立窗口', 'Open Popout Window')}
                </button>
                <button
                  type="button"
                  onClick={() => invokeAction('open_url', { url: 'https://aistudio.google.com' })}
                  className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-4 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
                >
                  <Globe className="h-3.5 w-3.5" />
                  {tr('浏览器打开', 'System Browser')}
                </button>
              </div>
            </div>
          )}
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 overflow-hidden bg-[var(--bg-card)]">
          {/* ── ZONE 1 (LEFT RESIZABLE & COLLAPSIBLE): Projects & Threads Rail ── */}
          {!leftCollapsed && (
            <aside
              style={{ width: `${leftWidth}px` }}
              className="anim-slide-left relative flex shrink-0 flex-col border-r border-[var(--border)] bg-[var(--bg-subrail)]/60"
            >
              <div className="flex h-10 shrink-0 items-center justify-between border-b border-[var(--border)] px-3">
                <span className="text-[11.5px] font-semibold text-[var(--text-secondary)]">
                  {tr('项目与会话', 'Projects')}
                </span>
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={handleOpenProject}
                    className="inline-flex h-7 items-center gap-1 rounded-lg px-2 text-xs font-medium text-[var(--accent)] hover:bg-[var(--bg-hover)] cursor-pointer"
                  >
                    <FolderPlus className="h-3.5 w-3.5" />
                    {tr('打开项目', 'Open')}
                  </button>
                  <button
                    type="button"
                    title={tr('折叠左侧栏', 'Collapse sidebar')}
                    onClick={() => setLeftCollapsed(true)}
                    className="flex h-7 w-7 items-center justify-center rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                  >
                    <PanelLeftClose className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>

          <div className="min-h-0 flex-1 overflow-y-auto px-2 py-2">
            {wb.projects.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center gap-2 px-3 py-8 text-center">
                <FolderOpen className="h-6 w-6 text-[var(--text-muted)] opacity-60" />
                <span className="text-xs text-[var(--text-muted)]">{tr('暂无项目', 'No projects')}</span>
              </div>
            ) : (
              <div className="flex flex-col gap-1.5">
                {wb.projects.map((proj) => {
                  const collapsed = Boolean(collapsedProjects[proj.id])
                  const projSessions = wb.sessions.filter((s) => s.project_id === proj.id && !s.archived)
                  return (
                    <div key={proj.id} className="flex flex-col">
                      <div className="group flex h-8 items-center justify-between gap-1 rounded-lg px-2 hover:bg-[var(--bg-hover)]">
                        <button
                          type="button"
                          onClick={() =>
                            setCollapsedProjects((prev) => ({ ...prev, [proj.id]: !prev[proj.id] }))
                          }
                          title={proj.path}
                          className="flex min-w-0 flex-1 items-center gap-1.5 text-left cursor-pointer"
                        >
                          {collapsed ? (
                            <ChevronRight className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)]" />
                          ) : (
                            <ChevronDown className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)]" />
                          )}
                          <FolderOpen className="h-3.5 w-3.5 shrink-0 text-[var(--text-secondary)]" />
                          <span className="truncate text-xs font-semibold text-[var(--text-primary)]">
                            {proj.name}
                          </span>
                        </button>
                        <div className="flex shrink-0 items-center gap-0.5 opacity-0 transition-opacity group-hover:opacity-100">
                          <button
                            type="button"
                            title={tr('新建对话', 'New thread')}
                            onClick={() => invokeAction('agent_create_session', { project_id: proj.id })}
                            className="flex h-6 w-6 items-center justify-center rounded text-[var(--text-muted)] hover:bg-[var(--bg-card)] hover:text-[var(--accent)] cursor-pointer"
                          >
                            <Plus className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            title={tr('移除项目', 'Remove project')}
                            onClick={async () => {
                              const ok = await showConfirm({
                                tone: 'danger',
                                title: tr('移除项目', 'Remove Project'),
                                message: tr(`确认从工作台移除项目「${proj.name}」？（不会删除磁盘文件）`, `Remove "${proj.name}" from workspace? Files stay on disk.`),
                                confirmLabel: tr('移除', 'Remove'),
                              })
                              if (ok) void invokeAction('agent_remove_project', { project_id: proj.id })
                            }}
                            className="flex h-6 w-6 items-center justify-center rounded text-[var(--text-muted)] hover:bg-[var(--danger-soft)] hover:text-[var(--danger)] cursor-pointer"
                          >
                            <X className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>

                      {!collapsed && (
                        <div className="mt-0.5 flex flex-col gap-0.5 pl-4">
                          {projSessions.length === 0 ? (
                            <button
                              type="button"
                              onClick={() => invokeAction('agent_create_session', { project_id: proj.id })}
                              className="flex h-7 items-center gap-1.5 rounded-lg px-2 text-[11px] text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--accent)] cursor-pointer"
                            >
                              <Plus className="h-3 w-3" />
                              {tr('新建会话', 'New Session')}
                            </button>
                          ) : (
                            projSessions.map((sess) => {
                              const selected = activeSession?.id === sess.id
                              const isRenaming = renamingSessionId === sess.id
                              const isMenuOpen = menuSessionId === sess.id
                              const dotCls =
                                sess.status === 'running'
                                  ? 'bg-[var(--accent)] animate-pulse'
                                  : sess.status === 'waiting_approval'
                                    ? 'bg-[var(--warning)] animate-pulse'
                                    : sess.status === 'error'
                                      ? 'bg-[var(--danger)]'
                                      : 'bg-transparent'
                              return (
                                <div
                                  key={sess.id}
                                  className={`group relative flex h-8 items-center justify-between gap-1 rounded-lg px-2 text-xs transition-colors ${
                                    selected
                                      ? 'bg-[var(--bg-nav-active)] font-medium text-[var(--accent)]'
                                      : 'text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                                  }`}
                                >
                                  {isRenaming ? (
                                    <input
                                      type="text"
                                      autoFocus
                                      value={renameDraft}
                                      onChange={(e) => setRenameDraft(e.target.value)}
                                      onBlur={() => commitRename(sess.id)}
                                      onKeyDown={(e) => {
                                        if (e.key === 'Enter') {
                                          e.preventDefault()
                                          commitRename(sess.id)
                                        } else if (e.key === 'Escape') {
                                          setRenamingSessionId(null)
                                        }
                                      }}
                                      className="h-6 min-w-0 flex-1 rounded border border-[var(--accent)] bg-[var(--bg-card)] px-1.5 text-xs text-[var(--text-primary)] outline-none"
                                    />
                                  ) : (
                                    <>
                                      <button
                                        type="button"
                                        onClick={() => invokeAction('agent_select_session', { session_id: sess.id })}
                                        onDoubleClick={() => beginRename(sess)}
                                        className="flex min-w-0 flex-1 items-center gap-2 text-left cursor-pointer"
                                      >
                                        <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${dotCls}`} />
                                        <span className="truncate">{sess.title}</span>
                                      </button>
                                      <div
                                        className={`flex shrink-0 items-center gap-0.5 ${
                                          isMenuOpen ? 'opacity-100' : 'opacity-0 group-hover:opacity-100'
                                        }`}
                                      >
                                        <button
                                          type="button"
                                          title={tr('归档', 'Archive')}
                                          onClick={(e) => {
                                            e.stopPropagation()
                                            invokeAction('agent_archive_session', {
                                              session_id: sess.id,
                                              archived: true,
                                            })
                                          }}
                                          className="flex h-5 w-5 items-center justify-center rounded text-[var(--text-muted)] hover:bg-[var(--bg-card)] hover:text-[var(--text-primary)] cursor-pointer"
                                        >
                                          <Archive className="h-3 w-3" />
                                        </button>
                                        <button
                                          type="button"
                                          title={tr('更多操作', 'More')}
                                          onClick={(e) => {
                                            e.stopPropagation()
                                            setMenuSessionId(isMenuOpen ? null : sess.id)
                                          }}
                                          className="flex h-5 w-5 items-center justify-center rounded text-[var(--text-muted)] hover:bg-[var(--bg-card)] hover:text-[var(--text-primary)] cursor-pointer"
                                        >
                                          <MoreVertical className="h-3 w-3" />
                                        </button>
                                      </div>

                                      {isMenuOpen && (
                                        <div
                                          onClick={(e) => e.stopPropagation()}
                                          className="absolute right-1 top-8 z-30 w-32 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-1 shadow-xl"
                                        >
                                          <button
                                            type="button"
                                            onClick={() => beginRename(sess)}
                                            className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--text-primary)] hover:bg-[var(--bg-hover)] cursor-pointer"
                                          >
                                            <Pencil className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                                            {tr('重命名', 'Rename')}
                                          </button>
                                          <button
                                            type="button"
                                            onClick={() => {
                                              setMenuSessionId(null)
                                              invokeAction('agent_archive_session', {
                                                session_id: sess.id,
                                                archived: true,
                                              })
                                            }}
                                            className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--text-primary)] hover:bg-[var(--bg-hover)] cursor-pointer"
                                          >
                                            <Archive className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                                            {tr('归档', 'Archive')}
                                          </button>
                                          <div className="my-1 h-px bg-[var(--border)]" />
                                          <button
                                            type="button"
                                            onClick={async () => {
                                              setMenuSessionId(null)
                                              const ok = await showConfirm({
                                                tone: 'danger',
                                                title: tr('删除对话', 'Delete Thread'),
                                                message: tr(`确认删除对话「${sess.title}」？`, `Delete thread "${sess.title}"?`),
                                                confirmLabel: tr('删除', 'Delete'),
                                              })
                                              if (ok) void invokeAction('agent_delete_session', { session_id: sess.id })
                                            }}
                                            className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--danger)] hover:bg-[var(--danger-soft)] cursor-pointer"
                                          >
                                            <Trash2 className="h-3.5 w-3.5" />
                                            {tr('删除', 'Delete')}
                                          </button>
                                        </div>
                                      )}
                                    </>
                                  )}
                                </div>
                              )
                            })
                          )}
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            )}
          </div>

          {/* Archived Sessions Collapsible Drawer at Bottom of Left Rail */}
          {archivedSessions.length > 0 && (
            <div className="shrink-0 border-t border-[var(--border)] p-2">
              <button
                type="button"
                onClick={() => setArchivedOpen(!archivedOpen)}
                className="flex h-7 w-full items-center justify-between rounded-lg px-2 text-[11.5px] font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
              >
                <span className="flex items-center gap-1.5">
                  <Archive className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                  {tr('已归档', 'Archived')} ({archivedSessions.length})
                </span>
                {archivedOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
              </button>

              {archivedOpen && (
                <div className="mt-1 flex max-h-40 flex-col gap-0.5 overflow-y-auto pl-1">
                  {archivedSessions.map((sess) => {
                    const selected = activeSession?.id === sess.id
                    return (
                      <div
                        key={sess.id}
                        className={`group flex h-7 items-center justify-between gap-1 rounded-lg px-2 text-[11.5px] ${
                          selected
                            ? 'bg-[var(--bg-nav-active)] font-medium text-[var(--accent)]'
                            : 'text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                        }`}
                      >
                        <button
                          type="button"
                          onClick={() => invokeAction('agent_select_session', { session_id: sess.id })}
                          className="min-w-0 flex-1 truncate text-left cursor-pointer"
                        >
                          {sess.title}
                        </button>
                        <div className="flex shrink-0 items-center gap-0.5 opacity-0 group-hover:opacity-100">
                          <button
                            type="button"
                            title={tr('取消归档', 'Unarchive')}
                            onClick={() =>
                              invokeAction('agent_archive_session', {
                                session_id: sess.id,
                                archived: false,
                              })
                            }
                            className="flex h-5 w-5 items-center justify-center rounded hover:bg-[var(--bg-card)] hover:text-[var(--accent)] cursor-pointer"
                          >
                            <ArchiveRestore className="h-3 w-3" />
                          </button>
                          <button
                            type="button"
                            title={tr('删除会话', 'Delete')}
                            onClick={async () => {
                              const ok = await showConfirm({
                                tone: 'danger',
                                title: tr('删除对话', 'Delete Thread'),
                                message: tr(`确认删除对话「${sess.title}」？`, `Delete thread "${sess.title}"?`),
                                confirmLabel: tr('删除', 'Delete'),
                              })
                              if (ok) void invokeAction('agent_delete_session', { session_id: sess.id })
                            }}
                            className="flex h-5 w-5 items-center justify-center rounded hover:bg-[var(--danger-soft)] hover:text-[var(--danger)] cursor-pointer"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          )}

          {/* Drag Resize Handle */}
          <div
            onMouseDown={startLeftResize}
            title={tr('左右拖动调整宽度', 'Drag to resize')}
            className={`absolute right-0 top-0 bottom-0 w-1 cursor-col-resize transition-colors hover:bg-[var(--accent)]/60 ${
              isDraggingLeft ? 'bg-[var(--accent)]' : ''
            }`}
          />
        </aside>
      )}

      {/* ── ZONE 2 (CENTER): Seamless Conversation Canvas + Wide Composer ── */}
      <section className="flex min-w-0 flex-1 flex-col bg-[var(--bg-card)]">
        {/* Full-Bleed Thin Readiness Strip */}
        {!effectiveReady && (
          <div className="flex shrink-0 items-center justify-between gap-2 border-b border-[var(--warning)]/35 bg-[var(--warning-soft)] px-4 py-1.5 text-xs">
            <div className="flex items-center gap-2 font-medium text-[var(--warning)]">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
              <span>{effectiveDisabledReason}</span>
            </div>
            {!state.claude_cli_installed || !state.local_gateway_running ? (
              <button
                type="button"
                onClick={() => onOpenSettings('claude')}
                className="shrink-0 font-semibold text-[var(--accent)] hover:underline cursor-pointer"
              >
                {tr('前往环境设置 →', 'Environment Settings →')}
              </button>
            ) : (
              <button
                type="button"
                onClick={async () => {
                  await invokeAction('set_model_filter', { filter: 'coding' })
                  await invokeAction('set_nav_page', { page: 'cloud_models' })
                }}
                className="shrink-0 font-semibold text-[var(--accent)] hover:underline cursor-pointer"
              >
                {tr('去算力页就绪 →', 'Setup Model →')}
              </button>
            )}
          </div>
        )}

        {/* Messages Stream (Wide max-w-5xl Column, Unboxed Agent Responses) */}
        <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
          {!activeSession ? (
            <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
              <Bot className="h-9 w-9 text-[var(--accent)]/80" />
              <div className="text-sm font-bold text-[var(--text-primary)]">
                {tr('打开本地项目以开始', 'Open a Project to Start')}
              </div>
              <button
                type="button"
                onClick={handleOpenProject}
                className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-[var(--accent)] px-4 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
              >
                <FolderPlus className="h-4 w-4" />
                {tr('打开项目', 'Open Folder')}
              </button>
            </div>
          ) : activeSession.messages.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center gap-4 text-center">
              <div>
                <div className="text-sm font-bold text-[var(--text-primary)]">{activeProject?.name}</div>
                <div className="mt-0.5 font-mono text-[11px] text-[var(--text-muted)]">{activeProject?.path}</div>
              </div>
              <div className="flex max-w-3xl flex-wrap justify-center gap-2">
                {quickPrompts.map((qp, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => setDraft(qp)}
                    className="rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)]/50 px-3 py-2 text-xs text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
                  >
                    {qp}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="mx-auto flex w-full max-w-5xl flex-col gap-6">
              {activeSession.messages.map((msg) => {
                if (msg.role === 'user') {
                  return (
                    <div key={msg.id} className="flex justify-end">
                      <div className="max-w-[78%] rounded-2xl border border-[var(--border)] bg-[var(--bg-subtle)] px-4 py-2.5 text-[13.5px] leading-relaxed text-[var(--text-primary)] whitespace-pre-wrap selectable">
                        {msg.content}
                      </div>
                    </div>
                  )
                }

                const thinkOpen = Boolean(expandedThink[msg.id])
                return (
                  <div key={msg.id} className="flex flex-col gap-2.5">
                    {msg.thinking && (
                      <div>
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedThink((prev) => ({ ...prev, [msg.id]: !prev[msg.id] }))
                          }
                          className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] font-medium text-[var(--text-muted)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)] cursor-pointer"
                        >
                          {thinkOpen ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
                          {tr(`思考过程 (${msg.thinking.length} 字)`, `Thought (${msg.thinking.length} chars)`)}
                        </button>
                        {thinkOpen && (
                          <pre className="mt-1.5 max-h-48 overflow-auto rounded-lg border border-[var(--border)] bg-[var(--bg-subtle)]/45 p-3 font-mono text-[11px] text-[var(--text-muted)] whitespace-pre-wrap selectable">
                            {msg.thinking}
                          </pre>
                        )}
                      </div>
                    )}

                    {msg.tool_calls.length > 0 && (
                      <div className="flex flex-col gap-1.5">
                        {msg.tool_calls.map((tc) => (
                          <ToolCallRow key={tc.id} tc={tc} tr={tr} />
                        ))}
                      </div>
                    )}

                    {(msg.content || (isBusy && msg.id === lastMsg?.id)) && (
                      <div
                        className={
                          msg.is_error
                            ? 'rounded-xl border border-[var(--danger)]/35 bg-[var(--danger-soft)] px-3.5 py-2.5 text-[var(--danger)]'
                            : 'text-[var(--text-primary)]'
                        }
                      >
                        {msg.content ? (
                          <MarkdownRenderer content={msg.content} tr={tr} />
                        ) : (
                          <div className="flex items-center gap-2 text-xs text-[var(--text-muted)]">
                            <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--accent)]" />
                            <span>{activeSession.status_detail || tr('正在分析执行...', 'Thinking...')}</span>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )
              })}

              {activeSession.pending_approval && (
                <ApprovalBanner
                  sessionId={activeSession.id}
                  approval={activeSession.pending_approval}
                  pendingCount={activeSession.pending_approval_count ?? 1}
                  tr={tr}
                />
              )}
              <div ref={chatEndRef} />
            </div>
          )}
        </div>

        {/* Wide Centered Codex/Antigravity Composer Dock (max-w-5xl) */}
        <div className="shrink-0 px-6 pb-4 pt-2">
          <div className="mx-auto w-full max-w-5xl">
            <div className="flex flex-col gap-2 rounded-2xl bg-[var(--bg-input)] px-4 py-3 shadow-[var(--shadow-float)] ring-1 ring-[var(--border)] focus-within:ring-2 focus-within:ring-[var(--accent)]">
              <textarea
                rows={2}
                value={draft}
                disabled={!activeSession}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    handleSend()
                  }
                }}
                placeholder={
                  !activeSession
                    ? tr('请先在左侧打开项目文件夹...', 'Open a project folder first...')
                    : !effectiveReady
                      ? effectiveDisabledReason
                      : tr('输入开发任务指令... (Enter 发送，Shift+Enter 换行)', 'Ask Agent to work on this project...')
                }
                className="w-full resize-none bg-transparent text-[13.5px] leading-relaxed text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)] disabled:cursor-not-allowed"
              />

              <div className="flex flex-wrap items-center justify-between gap-2">
                {/* Left Controls: Permission Mode + Model Picker + Reasoning Effort */}
                <div className="flex flex-wrap items-center gap-2">
                  <div className="inline-flex items-center rounded-lg bg-[var(--bg-subtle)] p-0.5">
                    {permModes.map((pm) => {
                      const selected = activeSession?.permission_mode === pm.id
                      return (
                        <button
                          key={pm.id}
                          type="button"
                          disabled={!activeSession || isBusy}
                          title={tr(pm.tipZh, pm.tipEn)}
                          onClick={() =>
                            activeSession &&
                            invokeAction('agent_set_permission_mode', {
                              session_id: activeSession.id,
                              mode: pm.id,
                            })
                          }
                          className={`rounded-md px-2.5 py-1 text-[11px] font-medium transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
                            selected
                              ? 'bg-[var(--bg-card)] font-semibold text-[var(--accent)] shadow-xs'
                              : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                          }`}
                        >
                          {tr(pm.zh, pm.en)}
                        </button>
                      )
                    })}
                  </div>

                  {/* Model Selector */}
                  <select
                    disabled={!activeSession || isBusy}
                    value={activeSession?.model_id || ''}
                    title={tr('选择推理模型（自动模式优先匹配当前已加载到 GPU 的模型）', 'Select LLM / Coding model')}
                    onChange={(e) =>
                      activeSession &&
                      invokeAction('agent_set_model', {
                        session_id: activeSession.id,
                        model_id: e.target.value,
                      })
                    }
                    className="h-7 max-w-[200px] rounded-lg border border-[var(--border)] bg-[var(--bg-subtle)] px-2 text-[11px] font-medium text-[var(--text-primary)] outline-none hover:border-[var(--accent)] disabled:opacity-45 cursor-pointer"
                  >
                    <option value="">
                      {caps.loadedLlmModel
                        ? `${tr('自动', 'Auto')} (${caps.loadedLlmModel.name})`
                        : tr('自动 (跟随已加载)', 'Auto (Loaded)')}
                    </option>
                    {llmModels.map((m) => {
                      const loaded = state.loaded_model_ids.includes(m.id)
                      return (
                        <option key={m.id} value={m.id}>
                          {loaded ? `● ${m.name}` : `${m.name} (${tr('未加载', 'Not Loaded')})`}
                        </option>
                      )
                    })}
                  </select>

                  {/* Reasoning Effort Selector */}
                  <select
                    disabled={!activeSession || isBusy}
                    value={activeSession?.effort || 'high'}
                    title={tr('调节本次对话的思考与推理深度', 'Adjust reasoning depth')}
                    onChange={(e) =>
                      activeSession &&
                      invokeAction('agent_set_effort', {
                        session_id: activeSession.id,
                        effort: e.target.value,
                      })
                    }
                    className="h-7 rounded-lg border border-[var(--border)] bg-[var(--bg-subtle)] px-2 text-[11px] font-medium text-[var(--text-primary)] outline-none hover:border-[var(--accent)] disabled:opacity-45 cursor-pointer"
                  >
                    {effortOptions.map((opt) => (
                      <option key={opt.id} value={opt.id}>
                        {tr(opt.zh, opt.en)}
                      </option>
                    ))}
                  </select>
                </div>

                {/* Right Action: Stop / Send */}
                {isBusy && activeSession ? (
                  <button
                    type="button"
                    title={tr('停止任务', 'Stop')}
                    onClick={() => invokeAction('agent_stop_session', { session_id: activeSession.id })}
                    className="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--danger)] text-white hover:opacity-90 cursor-pointer"
                  >
                    <Square className="h-3.5 w-3.5 fill-current" />
                  </button>
                ) : (
                  <button
                    type="button"
                    disabled={!canSend || !draft.trim()}
                    title={!effectiveReady ? effectiveDisabledReason : tr('发送', 'Send')}
                    onClick={handleSend}
                    className="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--accent)] text-white hover:bg-[var(--accent-hover)] disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
                  >
                    <ArrowUp className="h-4 w-4" />
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ── ZONE 3 (RIGHT 260px): Toggleable Antigravity-Style Overview & Changes Panel ── */}
      {showInspector && (
        <aside className="anim-slide-right flex w-[260px] shrink-0 flex-col border-l border-[var(--border)] bg-[var(--bg-subrail)]/55">
          <div className="flex h-10 shrink-0 items-center justify-between border-b border-[var(--border)] px-3.5">
            <span className="text-[11.5px] font-semibold text-[var(--text-secondary)]">
              {tr('概览与变更', 'Overview')}
            </span>
          </div>

          <div className="min-h-0 flex-1 divide-y divide-[var(--border)] overflow-y-auto">
            <div className="flex flex-col gap-2 p-3.5 text-xs">
              <div className="text-[11px] font-semibold text-[var(--text-muted)]">
                {tr('执行环境', 'Environment')}
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="shrink-0 whitespace-nowrap text-[var(--text-secondary)]">{tr('引擎', 'Engine')}</span>
                <span className="truncate font-mono font-medium text-[var(--text-primary)]">
                  Claude Code {state.claude_cli_version || (state.claude_cli_installed ? 'CLI' : tr('未装', 'N/A'))}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="shrink-0 whitespace-nowrap text-[var(--text-secondary)]">{tr('模型', 'Model')}</span>
                <span className="truncate font-medium text-[var(--text-primary)]" title={effectiveModelLabel}>
                  {effectiveModelLabel}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="shrink-0 whitespace-nowrap text-[var(--text-secondary)]">{tr('推理强度', 'Effort')}</span>
                <span className="font-medium text-[var(--text-primary)]">
                  {(() => {
                    const eff = effortOptions.find((e) => e.id === (activeSession?.effort || 'high'))
                    if (!eff) return activeSession?.effort || 'high'
                    return tr(eff.zh, eff.en).replace(/^(思考|Effort|Denktiefe|Réflexion|Esfuerzo|推論|추론):\s*/i, '')
                  })()}
                </span>
              </div>
              {activeProject && (
                <div className="mt-1 flex items-center justify-between gap-1.5 rounded-lg bg-[var(--bg-subtle)] px-2.5 py-1.5">
                  <span className="truncate font-mono text-[10.5px] text-[var(--text-secondary)]" title={activeProject.path}>
                    {activeProject.path}
                  </span>
                  <button
                    type="button"
                    title={tr('复制项目路径', 'Copy path')}
                    onClick={() => copyToClipboard(activeProject.path, tr('已复制项目路径', 'Copied'))}
                    className="shrink-0 text-[var(--text-muted)] hover:text-[var(--accent)] cursor-pointer"
                  >
                    <Copy className="h-3 w-3" />
                  </button>
                </div>
              )}
            </div>

            <div className="flex flex-col gap-2 p-3.5 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold text-[var(--text-muted)]">
                  {tr('文件改动', 'Files Changed')}
                </span>
                <span className="font-mono text-[11px] text-[var(--text-muted)]">
                  {sessionStats.editedFiles.length}
                </span>
              </div>

              {sessionStats.editedFiles.length === 0 ? (
                <div className="text-[11px] text-[var(--text-muted)]">
                  {tr('本次会话暂未修改文件', 'No file edits yet')}
                </div>
              ) : (
                <div className="flex flex-col gap-1">
                  {sessionStats.editedFiles.map((f) => (
                    <div
                      key={f.path}
                      title={f.path}
                      className="flex items-center justify-between gap-2 rounded-md px-1.5 py-1 hover:bg-[var(--bg-hover)]"
                    >
                      <span className="flex min-w-0 items-center gap-1.5">
                        <FileCode2 className="h-3.5 w-3.5 shrink-0 text-[var(--accent)]" />
                        <span className="truncate font-mono text-[11px] text-[var(--text-primary)]">
                          {f.path.split(/[\\/]/).pop() || f.path}
                        </span>
                      </span>
                      <span className="shrink-0 font-mono text-[10px] text-[var(--success)]">
                        {f.status === 'done' ? 'M' : f.status}
                      </span>
                    </div>
                  ))}
                </div>
              )}

              {(sessionStats.readCount > 0 || sessionStats.shellCount > 0) && (
                <div className="mt-1 flex items-center gap-3 text-[11px] text-[var(--text-muted)]">
                  <span>{tr(`读取/检索 ${sessionStats.readCount} 次`, `Reads ${sessionStats.readCount}`)}</span>
                  <span>{tr(`命令 ${sessionStats.shellCount} 次`, `Commands ${sessionStats.shellCount}`)}</span>
                </div>
              )}
            </div>

            <div className="flex flex-col gap-2 p-3.5 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold text-[var(--text-muted)]">
                  {tr('运行中任务', 'Active Tasks')}
                </span>
                <span className="font-mono text-[11px] text-[var(--text-muted)]">
                  {activeTasksElsewhere.length}
                </span>
              </div>
              {activeTasksElsewhere.length === 0 ? (
                <div className="text-[11px] text-[var(--text-muted)]">
                  {tr('当前无后台并发任务', 'No running threads')}
                </div>
              ) : (
                <div className="flex flex-col gap-1">
                  {activeTasksElsewhere.map((s) => (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => invokeAction('agent_select_session', { session_id: s.id })}
                      className="flex items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-[var(--bg-hover)] cursor-pointer"
                    >
                      <span className="truncate text-[11.5px] font-medium text-[var(--text-primary)]">
                        {s.title}
                      </span>
                      <span
                        className={`h-2 w-2 shrink-0 rounded-full ${
                          s.status === 'waiting_approval'
                            ? 'bg-[var(--warning)] animate-pulse'
                            : 'bg-[var(--accent)] animate-pulse'
                        }`}
                      />
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        </aside>
      )}
        </div>
      )}
    </div>
  )
}
