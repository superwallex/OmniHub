import { createTr } from '../i18n'
import React, { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  Copy,
  ExternalLink,
  Maximize2,
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  RotateCw,
  Settings2,
  Square,
  Terminal,
  Trash2,
  Workflow,
} from 'lucide-react'
import { copyToClipboard, invokeAction } from '../api'
import { useAppDialog } from '../components/AppDialogProvider'
import { OpenToolModal } from '../components/OpenToolModal'
import type { AppState, CustomOpenTool, SettingsTabId } from '../types'
import { computeCapabilities } from '../utils/capability'
import { Badge, Card } from '../components/UiPrimitives'

export function ComfyUiPage({
  state,
  onOpenSettings,
}: {
  state: AppState
  onOpenSettings: (tab: SettingsTabId) => void
}) {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)
  const caps = computeCapabilities(state)
  const { showAlert, showConfirm } = useAppDialog()

  const [configCollapsed, setConfigCollapsed] = useState(false)
  const [canvasNonce, setCanvasNonce] = useState(0)
  const [activeToolId, setActiveToolId] = useState<string>('comfyui')
  const [addToolOpen, setAddToolOpen] = useState(false)
  const [editingTool, setEditingTool] = useState<CustomOpenTool | null>(null)
  const [toolCanvasNonce, setToolCanvasNonce] = useState(0)
  const [pendingOps, setPendingOps] = useState<Record<string, boolean>>({})

  const withPending = async (key: string, fn: () => Promise<unknown>) => {
    if (pendingOps[key]) return
    setPendingOps((prev) => ({ ...prev, [key]: true }))
    try {
      await fn()
    } finally {
      setPendingOps((prev) => {
        const next = { ...prev }
        delete next[key]
        return next
      })
    }
  }

  const customTools = state.custom_open_tools || []
  const openToolsRuntime = state.open_tools_runtime || {}
  const prevToolErrRef = useRef<Record<string, string>>({})

  useEffect(() => {
    const nextMap: Record<string, string> = {}
    for (const [tid, rt] of Object.entries(openToolsRuntime)) {
      const errKey = rt?.status === 'error' ? String(rt.message || tr('启动失败', 'Launch failed')) : ''
      nextMap[tid] = errKey
      if (errKey && prevToolErrRef.current[tid] !== errKey) {
        void showAlert({
          tone: 'error',
          title: rt.name || tid,
          message: errKey,
        })
      }
    }
    prevToolErrRef.current = nextMap
  }, [openToolsRuntime, showAlert])
  const selectedCustomTool = customTools.find((t) => t.id === activeToolId) || null
  const selectedToolRt = selectedCustomTool ? openToolsRuntime[selectedCustomTool.id] : undefined

  const saveCustomTools = async (nextTools: typeof customTools) => {
    await invokeAction('save_custom_open_tools', { tools: nextTools })
  }

  const openCreateToolModal = () => {
    setEditingTool(null)
    setAddToolOpen(true)
  }

  const openEditToolModal = (tool: CustomOpenTool) => {
    setEditingTool(tool)
    setAddToolOpen(true)
  }

  const handleSaveCustomTool = async (tool: CustomOpenTool, isEdit: boolean) => {
    if (isEdit) {
      const updated = customTools.map((t) => (t.id === tool.id ? tool : t))
      await saveCustomTools(updated)
      setEditingTool(null)
      return
    }
    if (customTools.some((t) => t.id === tool.id)) {
      setActiveToolId(tool.id)
      return
    }
    await saveCustomTools([...customTools, tool])
    setActiveToolId(tool.id)
  }

  const removeCustomTool = async (toolId: string) => {
    const target = customTools.find((t) => t.id === toolId)
    const ok = await showConfirm({
      tone: 'danger',
      title: tr('移除工具', 'Remove Tool'),
      message: tr(
        `确认从工具栏移除「${target?.name || toolId}」？`,
        `Remove "${target?.name || toolId}" from toolbar?`,
      ),
      confirmLabel: tr('移除', 'Remove'),
    })
    if (!ok) return
    const next = customTools.filter((t) => t.id !== toolId)
    await saveCustomTools(next)
    if (activeToolId === toolId) setActiveToolId('comfyui')
  }

  const readyPacks = state.comfy_preset_packs.filter((p) => p.ready).length
  const canvasUrl = state.comfy_local_url || ''
  const externalUrl = state.comfy_local_url || state.comfy_public_url || ''
  const isBusy =
    state.comfy_starting || state.comfy_downloading_weight || Boolean(state.comfy_installing_pack_id)

  const handleLaunchOrFocus = async (forceRestart = false) => {
    if (state.comfy_running && !forceRestart) {
      setCanvasNonce((n) => n + 1)
      return
    }
    await invokeAction('start_comfyui', { force_restart: forceRestart, open_browser: false })
  }

  const renderCanvasToolbar = ({
    ready,
    starting,
    statusText,
    reloadUrl,
    popoutUrl,
    popoutTitle,
    onReload,
  }: {
    ready: boolean
    starting: boolean
    statusText: string
    reloadUrl: string
    popoutUrl: string
    popoutTitle?: string
    onReload: () => void
  }) => (
    <div className="flex h-10 shrink-0 items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--bg-card)] px-3">
      <div className="flex min-w-0 items-center gap-2">
        {configCollapsed && (
          <button
            type="button"
            title={tr('展开左侧面板', 'Expand panel')}
            onClick={() => setConfigCollapsed(false)}
            className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <PanelLeftOpen className="h-3.5 w-3.5" />
          </button>
        )}
        <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--bg-subtle)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--text-secondary)]">
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              ready
                ? 'bg-[var(--success)]'
                : starting
                  ? 'animate-pulse bg-[var(--warning)]'
                  : 'bg-[var(--text-muted)]'
            }`}
          />
          <span className="truncate">{statusText}</span>
        </span>
      </div>

      <div className="flex shrink-0 items-center gap-1.5">
        <button
          type="button"
          disabled={!ready || !reloadUrl}
          onClick={onReload}
          className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-[11px] font-medium text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--text-primary)] disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
        >
          <RefreshCw className="h-3 w-3" />
          {tr('刷新', 'Reload')}
        </button>
        <button
          type="button"
          disabled={!ready || !popoutUrl}
          onClick={() =>
            popoutUrl &&
            invokeAction(
              'open_comfy_window',
              popoutTitle ? { url: popoutUrl, title: popoutTitle } : { url: popoutUrl },
            )
          }
          className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--accent)]/30 bg-[var(--accent-soft)] px-2.5 text-[11px] font-semibold text-[var(--accent)] hover:bg-[var(--accent)] hover:text-white disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
        >
          <Maximize2 className="h-3 w-3" />
          {tr('独立窗口', 'Pop Out')}
        </button>
        <button
          type="button"
          disabled={!ready || !popoutUrl}
          onClick={() => popoutUrl && invokeAction('open_url', { url: popoutUrl })}
          className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-[11px] font-medium text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--text-primary)] disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
        >
          <ExternalLink className="h-3 w-3" />
          {tr('浏览器', 'Browser')}
        </button>
      </div>
    </div>
  )

  const renderWizardEmptyState = ({
    toolName,
    isStarting,
    progress,
    statusMsg,
    onLaunch,
    icon,
  }: {
    toolName: string
    isStarting: boolean
    progress?: number
    statusMsg?: string
    onLaunch: () => void
    icon: React.ReactNode
    showPackStep?: boolean
  }) => {
    return (
      <div className="flex h-full w-full items-center justify-center p-6">
        <div className="flex w-full max-w-sm flex-col items-center gap-4 rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] p-6 text-center text-[var(--text-primary)] shadow-[var(--shadow-card)]">
          <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[var(--accent-soft)] text-[var(--accent)]">
            {icon}
          </div>
          <div>
            <h2 className="text-sm font-bold text-[var(--text-primary)]">
              {isStarting ? tr(`正在启动 ${toolName}...`, `Launching ${toolName}...`) : toolName}
            </h2>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              {isStarting
                ? statusMsg || tr('正在准备运行环境...', 'Preparing environment...')
                : caps.isOnline
                  ? tr('服务未启动', 'Service Stopped')
                  : tr('未连接云端显卡', 'No GPU Connected')}
            </p>
          </div>

          {isStarting ? (
            <div className="w-full">
              {typeof progress === 'number' && (
                <>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--seg-bg)]">
                    <div
                      className="h-full bg-[var(--accent)] transition-all"
                      style={{ width: `${Math.max(8, Math.round(progress * 100))}%` }}
                    />
                  </div>
                  <div className="mt-1.5 text-right font-mono text-[11px] text-[var(--text-muted)]">
                    {Math.round(progress * 100)}%
                  </div>
                </>
              )}
            </div>
          ) : caps.isOnline ? (
            <button
              type="button"
              disabled={!caps.canControlComfy}
              onClick={onLaunch}
              className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-[var(--accent)] px-5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer"
            >
              <Play className="h-3.5 w-3.5" />
              {tr('启动', 'Launch')}
            </button>
          ) : (
            <button
              type="button"
              onClick={() => invokeAction('set_nav_page', { page: 'cloud_models' })}
              className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-[var(--accent)] px-5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
            >
              {tr('连接显卡', 'Connect GPU')}
            </button>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="flex h-full w-full min-h-0 flex-col overflow-hidden bg-[var(--bg-app)]">
      {/* ── TOP 52PX GLASS EXTENSIBLE OPEN-SOURCE TOOLS BAR ── */}
      <header className="glass-topbar flex h-[52px] shrink-0 items-center justify-between gap-3 px-4">
        <div className="flex min-w-0 items-center gap-2.5 overflow-x-auto">
          <div className="inline-flex items-center gap-1 rounded-xl bg-[var(--seg-bg)] p-0.5">
            <button
              type="button"
              onClick={() => setActiveToolId('comfyui')}
              className={`inline-flex h-7 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium whitespace-nowrap transition-all cursor-pointer ${
                activeToolId === 'comfyui'
                  ? 'bg-[var(--seg-active)] font-semibold text-[var(--text-primary)] shadow-[var(--seg-shadow)]'
                  : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  state.comfy_running ? 'bg-[var(--success)]' : 'bg-[var(--text-muted)]'
                }`}
              />
              <span>ComfyUI</span>
            </button>

            {customTools.map((tool) => {
              const active = activeToolId === tool.id
              const rt = openToolsRuntime[tool.id]
              const dotClass =
                rt?.status === 'running'
                  ? 'bg-[var(--success)]'
                  : rt?.status === 'starting'
                    ? 'animate-pulse bg-[var(--warning)]'
                    : rt?.status === 'error'
                      ? 'bg-[var(--danger)]'
                      : 'bg-[var(--text-muted)]'
              return (
                <button
                  key={tool.id}
                  type="button"
                  onClick={() => setActiveToolId(tool.id)}
                  className={`inline-flex h-7 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium whitespace-nowrap transition-all cursor-pointer ${
                    active
                      ? 'bg-[var(--seg-active)] font-semibold text-[var(--text-primary)] shadow-[var(--seg-shadow)]'
                      : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  <span className={`h-1.5 w-1.5 rounded-full ${dotClass}`} />
                  <span>{tool.name}</span>
                </button>
              )
            })}
          </div>

          <button
            type="button"
            onClick={openCreateToolModal}
            className="inline-flex h-7 shrink-0 items-center gap-1 rounded-lg border border-dashed border-[var(--border-strong)] bg-[var(--bg-subtle)]/50 px-2.5 text-xs font-medium text-[var(--accent)] hover:border-[var(--accent)] hover:bg-[var(--accent-soft)] cursor-pointer"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>{tr('添加工具', 'Add Tool')}</span>
          </button>
        </div>
      </header>

      {/* ── WORKSPACE BODY ── */}
      {selectedCustomTool ? (
        <div className="flex min-h-0 flex-1 overflow-hidden">
          {!configCollapsed && (
            <aside className="flex w-[320px] shrink-0 flex-col gap-3 overflow-y-auto border-r border-[var(--border)] bg-[var(--bg-subrail)]/60 p-3">
              <Card
                title={
                  <span className="inline-flex items-center gap-1.5">
                    <Terminal className="h-4 w-4 text-[var(--accent)]" />
                    <span className="truncate">{selectedCustomTool.name}</span>
                  </span>
                }
                right={
                  <div className="flex items-center gap-1">
                    <Badge
                      tone={
                        selectedToolRt?.status === 'running'
                          ? 'success'
                          : selectedToolRt?.status === 'starting'
                            ? 'warning'
                            : selectedToolRt?.status === 'error'
                              ? 'danger'
                              : 'neutral'
                      }
                    >
                      {selectedToolRt?.status === 'running'
                        ? tr('运行中', 'Running')
                        : selectedToolRt?.status === 'starting'
                          ? tr('启动中', 'Starting')
                          : selectedToolRt?.status === 'error'
                            ? tr('异常', 'Error')
                            : tr('未启动', 'Stopped')}
                    </Badge>
                    <button
                      type="button"
                      title={tr('收起左侧面板', 'Collapse panel')}
                      onClick={() => setConfigCollapsed(true)}
                      className="flex h-6 w-6 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                    >
                      <PanelLeftClose className="h-3.5 w-3.5" />
                    </button>
                  </div>
                }
              >
                <div className="flex flex-col gap-2.5">
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={!caps.canControlComfy || selectedToolRt?.status === 'starting'}
                      title={caps.disabledReasonComfy}
                      onClick={() =>
                        invokeAction('start_open_tool', {
                          tool_id: selectedCustomTool.id,
                          force_restart: selectedToolRt?.status === 'running',
                        })
                      }
                      className="inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-xl bg-[var(--accent)] px-3 text-xs font-semibold text-white shadow-sm hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed"
                    >
                      {selectedToolRt?.status === 'running' ? (
                        <>
                          <RotateCw className="h-3.5 w-3.5" />
                          {tr('重启服务', 'Restart')}
                        </>
                      ) : selectedToolRt?.status === 'starting' ? (
                        <>
                          <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                          {tr('启动中...', 'Starting...')}
                        </>
                      ) : (
                        <>
                          <Play className="h-3.5 w-3.5" />
                          {tr('启动', 'Launch')}
                        </>
                      )}
                    </button>

                    <button
                      type="button"
                      disabled={
                        !caps.canControlComfy ||
                        (selectedToolRt?.status !== 'running' && selectedToolRt?.status !== 'starting')
                      }
                      onClick={() => invokeAction('stop_open_tool', { tool_id: selectedCustomTool.id })}
                      className="inline-flex h-8 items-center gap-1 rounded-xl border border-[var(--danger)]/35 bg-[var(--danger-soft)] px-2.5 text-xs font-semibold text-[var(--danger)] disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed"
                    >
                      <Square className="h-3 w-3" />
                      {tr('停止', 'Stop')}
                    </button>

                    <button
                      type="button"
                      title={tr('编辑工具设置', 'Edit Tool')}
                      onClick={() => openEditToolModal(selectedCustomTool)}
                      className="inline-flex h-8 w-8 items-center justify-center rounded-xl border border-[var(--border)] bg-[var(--bg-input)] text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </button>

                    <button
                      type="button"
                      title={tr('移除工具', 'Remove Tool')}
                      onClick={() => removeCustomTool(selectedCustomTool.id)}
                      className="inline-flex h-8 w-8 items-center justify-center rounded-xl border border-[var(--border)] bg-[var(--bg-input)] text-[var(--text-muted)] hover:border-[var(--danger)] hover:text-[var(--danger)] cursor-pointer"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>

                  {selectedToolRt?.local_url && (
                    <div className="flex items-center gap-1.5 rounded-lg bg-[var(--bg-subtle)] px-2.5 py-1.5">
                      <span className="shrink-0 rounded bg-[var(--success-soft)] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--success)]">
                        {tr('访问地址', 'URL')}
                      </span>
                      <span className="min-w-0 flex-1 truncate font-mono text-[11px] text-[var(--text-secondary)]">
                        {selectedToolRt.local_url}
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          copyToClipboard(selectedToolRt.local_url!, tr('已复制访问地址', 'Copied URL'))
                        }
                        className="rounded p-1 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
                      >
                        <Copy className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  )}

                  {selectedToolRt?.status === 'starting' && selectedToolRt.message && (
                    <div className="rounded-lg bg-[var(--bg-subtle)] px-2.5 py-1.5 text-[11px] text-[var(--text-secondary)]">
                      {selectedToolRt.message}
                    </div>
                  )}
                </div>
              </Card>
            </aside>
          )}

          {/* Right Embedded Tool Canvas */}
          <section className="flex min-w-0 flex-1 flex-col overflow-hidden bg-[var(--bg-app)]">
            {renderCanvasToolbar({
              ready: selectedToolRt?.status === 'running',
              starting: selectedToolRt?.status === 'starting',
              statusText:
                selectedToolRt?.status === 'running' && selectedToolRt.local_url
                  ? tr('云端画布已就绪', 'Canvas Ready')
                  : selectedToolRt?.status === 'starting'
                    ? selectedToolRt.message || tr('正在启动...', 'Starting...')
                    : tr('等待启动', 'Ready to Launch'),
              reloadUrl: selectedToolRt?.local_url || '',
              popoutUrl: selectedToolRt?.local_url || '',
              popoutTitle: selectedCustomTool.name,
              onReload: () => setToolCanvasNonce((n) => n + 1),
            })}

            <div className="relative min-h-0 flex-1 bg-[#16181d]">
              {selectedToolRt?.status === 'running' && selectedToolRt.local_url ? (
                <iframe
                  key={`${selectedToolRt.local_url}-${toolCanvasNonce}`}
                  src={selectedToolRt.local_url}
                  title={selectedCustomTool.name}
                  className="h-full w-full border-0 bg-white"
                  allow="clipboard-read; clipboard-write"
                />
              ) : (
                renderWizardEmptyState({
                  toolName: selectedCustomTool.name,
                  isStarting: selectedToolRt?.status === 'starting',
                  statusMsg: selectedToolRt?.message,
                  onLaunch: () => invokeAction('start_open_tool', { tool_id: selectedCustomTool.id }),
                  icon: <Terminal className="h-5 w-5" />,
                })
              )}
            </div>
          </section>
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 overflow-hidden">
          {/* ── LEFT CONFIG PANEL (360px, collapsible) ── */}
          {!configCollapsed && (
            <aside className="anim-slide-left flex w-[340px] shrink-0 flex-col divide-y divide-[var(--border)] overflow-y-auto border-r border-[var(--border)] bg-[var(--bg-card)]">
              {/* Section 1: ComfyUI Workbench Controls */}
              <div className="flex flex-col gap-3 p-4">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-[var(--text-primary)]">
                    <Workflow className="h-4 w-4 text-[var(--accent)]" />
                    ComfyUI
                  </span>
                  <div className="flex items-center gap-1">
                    <Badge tone={state.comfy_running ? 'success' : state.comfy_starting ? 'warning' : 'neutral'}>
                      {state.comfy_running
                        ? tr('运行中', 'Online')
                        : state.comfy_starting
                          ? tr('部署中', 'Deploying')
                          : tr('未启动', 'Stopped')}
                    </Badge>
                    <button
                      type="button"
                      title={tr('收起左侧面板', 'Collapse panel')}
                      onClick={() => setConfigCollapsed(true)}
                      className="flex h-6 w-6 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                    >
                      <PanelLeftClose className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                <div className="flex items-center gap-1.5">
                  {state.comfy_running ? (
                    <button
                      type="button"
                      disabled={!caps.canControlComfy || state.comfy_starting || Boolean(pendingOps.comfy_start)}
                      title={caps.disabledReasonComfy}
                      onClick={() => void withPending('comfy_start', () => handleLaunchOrFocus(true))}
                      className="inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-lg bg-[var(--accent)] px-3 text-xs font-semibold text-[var(--accent-fg)] hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed"
                    >
                      <RotateCw className={`h-3.5 w-3.5 ${pendingOps.comfy_start ? 'animate-spin' : ''}`} />
                      {pendingOps.comfy_start ? tr('重启中...', 'Restarting...') : tr('重启服务', 'Restart')}
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={!caps.canControlComfy || state.comfy_starting || Boolean(pendingOps.comfy_start)}
                      title={caps.disabledReasonComfy}
                      onClick={() => void withPending('comfy_start', () => handleLaunchOrFocus(false))}
                      className="inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-lg bg-[var(--accent)] px-3 text-xs font-semibold text-[var(--accent-fg)] hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed"
                    >
                      <Play className="h-3.5 w-3.5" />
                      {state.comfy_starting || pendingOps.comfy_start ? tr('启动中...', 'Launching...') : tr('启动', 'Launch')}
                    </button>
                  )}

                  <button
                    type="button"
                    disabled={!caps.canControlComfy || !state.comfy_running || Boolean(pendingOps.comfy_stop)}
                    onClick={() => void withPending('comfy_stop', () => invokeAction('stop_comfyui'))}
                    className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--danger)]/35 px-2.5 text-xs font-semibold text-[var(--danger)] hover:bg-[var(--danger-soft)] disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed"
                  >
                    <Square className="h-3 w-3" />
                    {pendingOps.comfy_stop ? tr('停止中', 'Stopping') : tr('停止', 'Stop')}
                  </button>

                  <button
                    type="button"
                    onClick={() => onOpenSettings('comfyui')}
                    className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] px-2.5 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
                  >
                    <Settings2 className="h-3.5 w-3.5" />
                    {tr('设置', 'Settings')}
                  </button>
                </div>

                {(canvasUrl || state.comfy_public_url) && (
                  <div className="flex items-center gap-1.5 rounded-lg bg-[var(--bg-subtle)] px-2.5 py-1.5">
                    <span className="min-w-0 flex-1 truncate font-mono text-[11px] text-[var(--text-secondary)]">
                      {canvasUrl
                        ? canvasUrl
                        : state.mask_server_url
                          ? state.masked_comfy_public_url || 'https://••••••••••••'
                          : state.comfy_public_url}
                    </span>
                    <button
                      type="button"
                      title={tr('复制地址', 'Copy URL')}
                      onClick={() =>
                        copyToClipboard(canvasUrl || state.comfy_public_url, tr('已复制地址', 'Copied URL'))
                      }
                      className="rounded p-1 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
                    >
                      <Copy className="h-3.5 w-3.5" />
                    </button>
                  </div>
                )}

                {isBusy && (
                  <div className="flex flex-col gap-1">
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--border)]">
                      <div
                        className="h-full bg-[var(--accent)] transition-all"
                        style={{ width: `${Math.max(5, Math.round(state.comfy_progress * 100))}%` }}
                      />
                    </div>
                    {state.comfy_status_message && (
                      <div className="truncate text-[10.5px] text-[var(--text-muted)]">
                        {state.comfy_status_message}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Section 2: Preset Video Workflow Packs */}
              <div className="flex flex-col gap-2 p-4">
                <div className="flex items-center justify-between">
                  <span className="text-[11.5px] font-semibold tracking-wide text-[var(--text-muted)]">
                    {tr('预设工作流', 'Workflows')}
                  </span>
                  <span className="font-kpi-num text-[11px] text-[var(--text-muted)]">
                    {readyPacks} / {state.comfy_preset_packs.length} {tr('就绪', 'Ready')}
                  </span>
                </div>
                <div className="flex flex-col divide-y divide-[var(--border)]">
                  {state.comfy_preset_packs.map((pack) => {
                    const installing = state.comfy_installing_pack_id === pack.id
                    return (
                      <div key={pack.id} className="flex flex-col gap-1.5 py-2.5 first:pt-1 last:pb-0">
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate text-xs font-semibold text-[var(--text-primary)]">
                            {pack.title}
                          </span>
                          <Badge tone={pack.ready ? 'success' : 'neutral'}>{pack.badge}</Badge>
                        </div>
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-kpi-num text-[11px] text-[var(--text-muted)]">
                            {pack.installed_models}/{pack.total_models} · ~{pack.approx_size_gb.toFixed(1)} GB
                          </span>
                          <div className="flex shrink-0 items-center gap-1.5">
                            {pack.ready && !installing ? (
                              <>
                                <button
                                  type="button"
                                  disabled={!caps.canControlComfy}
                                  title={caps.disabledReasonComfy}
                                  onClick={() => void handleLaunchOrFocus(false)}
                                  className="h-6.5 rounded-lg bg-[var(--accent)] px-2.5 text-[11px] font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed"
                                >
                                  {state.comfy_running ? tr('打开', 'Open') : tr('启动', 'Launch')}
                                </button>
                                <button
                                  type="button"
                                  disabled={!caps.canControlComfy || Boolean(pendingOps[`pack_${pack.id}`])}
                                  title={caps.disabledReasonComfy}
                                  onClick={() =>
                                    void withPending(`pack_${pack.id}`, () =>
                                      invokeAction('install_comfy_pack', {
                                        pack_id: pack.id,
                                        open_when_ready: false,
                                      }),
                                    )
                                  }
                                  className="h-6.5 rounded-lg border border-[var(--border)] px-2 text-[11px] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed"
                                >
                                  {pendingOps[`pack_${pack.id}`] ? tr('同步中', 'Syncing') : tr('重配', 'Sync')}
                                </button>
                              </>
                            ) : (
                              <button
                                type="button"
                                disabled={!caps.canControlComfy || installing || state.comfy_downloading_weight}
                                title={caps.disabledReasonComfy}
                                onClick={() =>
                                  void withPending(`pack_${pack.id}`, () =>
                                    invokeAction('install_comfy_pack', {
                                      pack_id: pack.id,
                                      open_when_ready: false,
                                    }),
                                  )
                                }
                                className="h-6.5 rounded-lg border border-[var(--border-strong)] px-2.5 text-[11px] font-semibold text-[var(--text-primary)] hover:border-[var(--accent)] hover:text-[var(--accent)] disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed"
                              >
                                {installing ? `${Math.round(state.comfy_progress * 100)}%` : tr('安装', 'Install')}
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    )
                  })}
                </div>
              </div>

              {/* Section 3: Cloud Outputs */}
              <div className="flex flex-col gap-2 p-4">
                <div className="flex items-center justify-between">
                  <span className="text-[11.5px] font-semibold tracking-wide text-[var(--text-muted)]">
                    {tr('云端输出', 'Cloud Outputs')}
                  </span>
                  <button
                    type="button"
                    disabled={!caps.isOnline || Boolean(pendingOps.refresh_outputs)}
                    title={tr('刷新云端输出列表', 'Refresh outputs')}
                    onClick={() => void withPending('refresh_outputs', () => invokeAction('check_colab_status'))}
                    className="rounded-lg p-1 text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] disabled:opacity-40 cursor-pointer"
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${pendingOps.refresh_outputs ? 'animate-spin' : ''}`} />
                  </button>
                </div>
                {state.comfy_recent_outputs.length === 0 ? (
                  <div className="py-4 text-center text-xs text-[var(--text-muted)]">
                    {tr('暂无云端输出', 'No recent cloud outputs')}
                  </div>
                ) : (
                  <div className="flex flex-col divide-y divide-[var(--border)]">
                    {state.comfy_recent_outputs.map((item) => {
                      const pullKey = `pull_${item.rel_path || item.filename}`
                      return (
                        <div
                          key={item.rel_path || item.filename}
                          className="flex items-center justify-between gap-2 py-2 first:pt-0 last:pb-0"
                        >
                          <span className="min-w-0 flex-1 truncate font-mono text-[11px] text-[var(--text-primary)]">
                            {item.filename}
                          </span>
                          <button
                            type="button"
                            disabled={Boolean(pendingOps[pullKey])}
                            onClick={() => void withPending(pullKey, () => invokeAction('pull_comfy_output', { item }))}
                            className="shrink-0 rounded-md border border-[var(--border)] px-2 py-1 text-[11px] font-medium text-[var(--accent)] hover:border-[var(--accent)] disabled:opacity-45 cursor-pointer"
                          >
                            {pendingOps[pullKey] ? tr('导入中…', 'Importing…') : tr('导入', 'Import')}
                          </button>
                        </div>
                      )
                    })}
                  </div>
                )}
              </div>
            </aside>
          )}

          {/* ── RIGHT EMBEDDED COMFYUI CANVAS STAGE ── */}
          <section className="flex min-w-0 flex-1 flex-col overflow-hidden bg-[var(--bg-app)]">
            {renderCanvasToolbar({
              ready: state.comfy_running,
              starting: state.comfy_starting,
              statusText: state.comfy_running
                ? tr(
                    `画布已就绪 · 运行 ${state.comfy_queue_running} / 等待 ${state.comfy_queue_pending}`,
                    `Ready · Queue: ${state.comfy_queue_running} running / ${state.comfy_queue_pending} pending`,
                  )
                : state.comfy_starting
                  ? tr('正在启动 ComfyUI...', 'Starting ComfyUI...')
                  : tr('画布待启动', 'Canvas Idle'),
              reloadUrl: canvasUrl,
              popoutUrl: externalUrl,
              onReload: () => setCanvasNonce((n) => n + 1),
            })}

            {state.comfy_running && state.comfy_proxy_legacy_fallback && (
              <div className="flex shrink-0 items-center justify-between gap-3 border-b border-[var(--warning)]/35 bg-[var(--warning-soft)] px-3 py-1.5 text-[11px] text-[var(--warning)]">
                <span className="flex min-w-0 items-center gap-1.5 font-medium">
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                  <span className="truncate">
                    {tr(
                      '当前服务版本较旧，建议更新服务。',
                      'Cloud server version is older. Update recommended.',
                    )}
                  </span>
                </span>
                {state.cli_logged_in && (
                  <button
                    type="button"
                    disabled={state.is_waking_colab}
                    onClick={() => invokeAction('hot_redeploy_colab')}
                    className="shrink-0 rounded-lg bg-[var(--warning)] px-2.5 py-1 text-[11px] font-semibold text-white hover:opacity-90 disabled:opacity-50 cursor-pointer"
                  >
                    {state.is_waking_colab
                      ? tr('更新中...', 'Updating...')
                      : tr('更新服务', 'Update')}
                  </button>
                )}
              </div>
            )}

            <div className="relative min-h-0 flex-1 bg-[#16181d]">
              {state.comfy_running && canvasUrl ? (
                <iframe
                  key={`${canvasUrl}-${canvasNonce}`}
                  src={canvasUrl}
                  title="ComfyUI Canvas"
                  className="h-full w-full border-0 bg-[#16181d]"
                  allow="clipboard-read; clipboard-write"
                />
              ) : (
                renderWizardEmptyState({
                  toolName: 'ComfyUI',
                  isStarting: state.comfy_starting,
                  progress: state.comfy_progress,
                  statusMsg: state.comfy_status_message,
                  onLaunch: () => void handleLaunchOrFocus(false),
                  icon: <Workflow className="h-5 w-5" />,
                  showPackStep: true,
                })
              )}
            </div>
          </section>
        </div>
      )}

      <OpenToolModal
        open={addToolOpen}
        isEn={isEn}
        language={state.language}
        editingTool={editingTool}
        existingIds={customTools.map((t) => t.id)}
        runtimeStates={openToolsRuntime}
        onClose={() => {
          setAddToolOpen(false)
          setEditingTool(null)
        }}
        onSave={handleSaveCustomTool}
      />
    </div>
  )
}
