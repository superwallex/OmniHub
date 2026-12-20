import { createTr } from '../i18n'
import React, { useEffect, useRef, useState } from 'react'
import { Check, Download, ExternalLink, Heart, Loader2, Search, Sparkles, Terminal, X } from 'lucide-react'
import { invokeAction } from '../api'
import { useAppDialog } from './AppDialogProvider'
import type { CustomOpenTool, OpenToolRuntimeState } from '../types'

export interface OpenToolCatalogItem {
  id: string
  template_id: string
  name: string
  repo_id: string
  repo_url: string
  source: 'curated' | 'hf_space' | 'github' | string
  category: string
  sdk: string
  runnable: boolean
  port: number
  command: string
  workdir: string
  drive_dir: string
  likes: number
  summary_zh: string
  summary_en: string
}

interface OpenToolModalProps {
  open: boolean
  isEn: boolean
  language?: string
  editingTool: CustomOpenTool | null
  existingIds: string[]
  runtimeStates?: Record<string, OpenToolRuntimeState>
  onClose: () => void
  onSave: (tool: CustomOpenTool, isEdit: boolean) => Promise<void>
}

export function OpenToolModal({
  open,
  isEn,
  language,
  editingTool,
  existingIds,
  runtimeStates,
  onClose,
  onSave,
}: OpenToolModalProps) {
  const tr = createTr(language ?? (isEn ? 'en' : 'zh'))
  const { showAlert } = useAppDialog()
  const dlgRef = useRef<HTMLDialogElement | null>(null)

  const [draftId, setDraftId] = useState('')
  const [templateId, setTemplateId] = useState('custom')
  const [name, setName] = useState('')
  const [port, setPort] = useState(7860)
  const [repoUrl, setRepoUrl] = useState('')
  const [command, setCommand] = useState('')
  const [workdir, setWorkdir] = useState('')
  const [driveDir, setDriveDir] = useState('')
  const [saving, setSaving] = useState(false)
  const [addingRepoKey, setAddingRepoKey] = useState<string>('')
  const [detecting, setDetecting] = useState(false)
  const [showAdvanced, setShowAdvanced] = useState(false)

  const [category, setCategory] = useState<string>('all')
  const [query, setQuery] = useState('')
  const [loadingList, setLoadingList] = useState(false)
  const [catalogItems, setCatalogItems] = useState<OpenToolCatalogItem[]>([])
  const [selectedRepoId, setSelectedRepoId] = useState<string>('')

  const isEdit = Boolean(editingTool)

  useEffect(() => {
    const dlg = dlgRef.current
    if (!dlg) return
    if (open && !dlg.open) {
      dlg.showModal()
    } else if (!open && dlg.open) {
      dlg.close()
    }
  }, [open])

  useEffect(() => {
    if (!open) return
    if (editingTool) {
      setDraftId(editingTool.id)
      setTemplateId(editingTool.template_id || 'custom')
      setName(editingTool.name)
      setPort(editingTool.port || 7860)
      setRepoUrl(editingTool.repo_url || '')
      setCommand(editingTool.command || '')
      setWorkdir(editingTool.workdir || '')
      setDriveDir(editingTool.drive_dir || '')
      setSelectedRepoId('')
      setShowAdvanced(true)
    } else {
      setDraftId('')
      setTemplateId('custom')
      setName('')
      setPort(7860)
      setRepoUrl('')
      setCommand('')
      setWorkdir('')
      setDriveDir('')
      setSelectedRepoId('')
      setCategory('all')
      setQuery('')
      setShowAdvanced(false)
    }
  }, [open, editingTool])

  const loadTools = async (catVal: string, qVal: string) => {
    setLoadingList(true)
    try {
      const res = await invokeAction<{ ok: boolean; items?: OpenToolCatalogItem[] }>('fetch_open_tools', {
        category: catVal,
        query: qVal.trim(),
      })
      if (res?.ok && Array.isArray(res.items)) {
        setCatalogItems(res.items)
      }
    } catch {
      // keep existing items on transient network failure
    } finally {
      setLoadingList(false)
    }
  }

  useEffect(() => {
    if (!open || isEdit) return
    const timer = window.setTimeout(() => {
      void loadTools(category, query)
    }, query.trim() ? 320 : 0)
    return () => window.clearTimeout(timer)
  }, [open, isEdit, category, query])

  const applyCatalogItemToForm = (item: OpenToolCatalogItem) => {
    setDraftId(item.id)
    setTemplateId(item.template_id || 'custom')
    setName(item.name)
    setPort(item.port || 7860)
    setRepoUrl(item.repo_url || '')
    setCommand(item.command || '')
    setWorkdir(item.workdir || '')
    setDriveDir(item.drive_dir || '')
    setSelectedRepoId(item.repo_id || item.id)
  }

  const buildDraftPayload = (override?: OpenToolCatalogItem): CustomOpenTool | null => {
    const targetName = (override ? override.name : name).trim()
    if (!targetName) return null
    const targetPort = Number(override ? override.port : port) || 7860
    const targetCmd = (override ? override.command : command).trim() || `python launch.py --listen --port ${targetPort}`
    const cleanSlug = targetName.replace(/[^A-Za-z0-9_-]+/g, '_').replace(/^_+|_+$/g, '') || 'tool'
    const targetDrive = (override ? override.drive_dir : driveDir).trim() || `MyDrive/OmniHub/Tools/${cleanSlug}`
    const targetId = isEdit
      ? editingTool!.id
      : (override ? override.id : draftId).trim() || `tool_${Date.now().toString(36)}`

    return {
      id: targetId,
      name: targetName,
      template_id: (override ? override.template_id : templateId) || 'custom',
      port: targetPort,
      command: targetCmd,
      workdir: (override ? override.workdir : workdir).trim(),
      drive_dir: targetDrive,
      repo_url: (override ? override.repo_url : repoUrl).trim(),
    }
  }

  const handleDetectSource = async () => {
    const src = repoUrl.trim()
    if (!src) return
    setDetecting(true)
    try {
      const res = await invokeAction<{ ok: boolean; item?: OpenToolCatalogItem; error?: string }>(
        'inspect_open_tool_source',
        { source: src },
      )
      if (!res?.ok || !res.item) {
        await showAlert({
          tone: 'warning',
          title: tr('无法识别来源', 'Source Not Recognized'),
          message:
            res?.error ||
            tr(
              '请填写有效的 HuggingFace Space 或 GitHub 仓库链接。',
              'Enter a valid HuggingFace Space or GitHub repository URL.',
            ),
        })
        return
      }
      if (!res.item.runnable) {
        await showAlert({
          tone: 'warning',
          title: res.item.name,
          message: tr(
            '该 Space 基于 Docker 容器镜像运行，云端算力环境暂不支持 Docker Space。',
            'This Space uses Docker SDK, which is not supported in the cloud runtime.',
          ),
        })
        return
      }
      applyCatalogItemToForm(res.item)
    } finally {
      setDetecting(false)
    }
  }

  const handleSaveForm = async () => {
    const payload = buildDraftPayload()
    if (!payload) return
    setSaving(true)
    try {
      await onSave(payload, isEdit)
      onClose()
    } catch (err) {
      await showAlert({
        tone: 'error',
        title: tr('保存失败', 'Save Failed'),
        message: err instanceof Error ? err.message : tr('未能保存工具配置，请重试。', 'Failed to save tool configuration.'),
      })
    } finally {
      setSaving(false)
    }
  }

  const handleQuickAddItem = async (item: OpenToolCatalogItem) => {
    if (!item.runnable) {
      await showAlert({
        tone: 'warning',
        title: item.name,
        message: tr(
          '该 Space 暂不支持在当前云端环境直接启动。',
          'This Space is not supported in the current cloud runtime.',
        ),
      })
      return
    }
    const payload = buildDraftPayload(item)
    if (!payload) return
    const itemKey = `${item.source}_${item.id}_${item.repo_id}`
    setSaving(true)
    setAddingRepoKey(itemKey)
    try {
      await onSave(payload, false)
      onClose()
    } catch (err) {
      await showAlert({
        tone: 'error',
        title: tr('添加失败', 'Add Failed'),
        message: err instanceof Error ? err.message : tr('添加工具失败，请重试。', 'Failed to add tool.'),
      })
    } finally {
      setSaving(false)
      setAddingRepoKey('')
    }
  }

  const categories = [
    { id: 'all', label: tr('全部', 'All') },
    { id: 'curated', label: tr('精选', 'Curated') },
    { id: 'chat', label: tr('对话', 'Chat') },
    { id: 'image_video', label: tr('图像视频', 'Media') },
    { id: 'audio', label: tr('语音字幕', 'Audio') },
    { id: 'dev', label: tr('开发训练', 'Dev') },
  ]

  const sourceLabel = (src: string, sdk: string) => {
    if (src === 'curated') return tr('精选', 'Curated')
    if (src === 'github') return 'GitHub'
    if (src === 'hf_space') return `HF · ${sdk.toUpperCase()}`
    return sdk.toUpperCase()
  }

  return (
    <dialog
      ref={dlgRef}
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onClick={(e) => {
        if (e.target === dlgRef.current) onClose()
      }}
      className={`m-auto box-border max-w-[94vw] overflow-hidden rounded-2xl bg-[var(--bg-card)] p-0 text-[var(--text-primary)] shadow-[var(--shadow-float)] backdrop:bg-black/45 backdrop:backdrop-blur-[2px] ${
        isEdit ? 'w-[min(480px,94vw)]' : 'w-[min(920px,94vw)]'
      }`}
    >
      <div className="flex max-h-[86vh] min-w-0 flex-col overflow-hidden">
        {/* Header */}
        <div className="flex shrink-0 items-center justify-between border-b border-[var(--border)] px-5 py-3.5">
          <div className="flex items-center gap-2">
            <Terminal className="h-4 w-4 text-[var(--accent)]" />
            <span className="text-sm font-bold">
              {isEdit ? tr('编辑工具配置', 'Edit Tool') : tr('添加开源工具', 'Add Open Tool')}
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className={`flex min-h-0 min-w-0 flex-1 overflow-hidden ${isEdit ? 'flex-col' : 'flex-col md:flex-row'}`}>
          {/* Left Form */}
          <div
            className={`flex flex-col gap-3 overflow-y-auto p-5 ${
              isEdit
                ? 'w-full'
                : 'w-full border-b border-[var(--border)] md:w-[320px] md:shrink-0 md:border-r md:border-b-0'
            }`}
          >
            <div>
              <label className="mb-1 block text-[11px] font-semibold text-[var(--text-secondary)]">
                {tr('仓库地址（可选）', 'Repository URL (optional)')}
              </label>
              <div className="flex gap-1.5">
                <input
                  type="text"
                  value={repoUrl}
                  onChange={(e) => setRepoUrl(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && repoUrl.trim()) {
                      e.preventDefault()
                      void handleDetectSource()
                    }
                  }}
                  placeholder="https://huggingface.co/spaces/... or GitHub"
                  className="h-8 min-w-0 flex-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 font-mono text-[11.5px] outline-none focus:border-[var(--accent)]"
                />
                <button
                  type="button"
                  disabled={!repoUrl.trim() || detecting}
                  onClick={handleDetectSource}
                  className="inline-flex h-8 shrink-0 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-subtle)] px-2.5 text-[11.5px] font-semibold text-[var(--text-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-45 cursor-pointer"
                >
                  {detecting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                  {tr('探测', 'Detect')}
                </button>
              </div>
            </div>

            <div className="flex flex-col gap-3">
              <div>
                <label className="mb-1 block text-[11px] font-semibold text-[var(--text-secondary)]">
                  {tr('工具名称', 'Name')}
                </label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder={tr('例如 Whisper WebUI', 'e.g. Whisper WebUI')}
                  className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs outline-none focus:border-[var(--accent)]"
                />
              </div>

              <button
                type="button"
                onClick={() => setShowAdvanced((v) => !v)}
                className="flex w-fit items-center gap-1 text-[11.5px] font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <span>{showAdvanced ? '▾' : '▸'}</span>
                <span>{tr('高级配置', 'Advanced Settings')}</span>
              </button>

              {showAdvanced && (
                <div className="flex flex-col gap-3 border-t border-[var(--border)] pt-3">
                  <div className="w-28">
                    <label className="mb-1 block text-[11px] font-semibold text-[var(--text-secondary)]">
                      {tr('端口', 'Port')}
                    </label>
                    <input
                      type="number"
                      value={port}
                      onChange={(e) => setPort(Number(e.target.value))}
                      placeholder="7860"
                      className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 font-mono text-xs outline-none focus:border-[var(--accent)]"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] font-semibold text-[var(--text-secondary)]">
                      {tr('启动命令', 'Launch Command')}
                    </label>
                    <input
                      type="text"
                      value={command}
                      onChange={(e) => setCommand(e.target.value)}
                      placeholder="python app.py --port {port}"
                      className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 font-mono text-[11.5px] outline-none focus:border-[var(--accent)]"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] font-semibold text-[var(--text-secondary)]">
                      {tr('工作目录（可选）', 'Working Directory (optional)')}
                    </label>
                    <input
                      type="text"
                      value={workdir}
                      onChange={(e) => setWorkdir(e.target.value)}
                      placeholder="/content/tools/..."
                      className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 font-mono text-[11.5px] outline-none focus:border-[var(--accent)]"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-[11px] font-semibold text-[var(--text-secondary)]">
                      {tr('云盘目录（可选）', 'Drive Directory (optional)')}
                    </label>
                    <input
                      type="text"
                      value={driveDir}
                      onChange={(e) => setDriveDir(e.target.value)}
                      placeholder="MyDrive/OmniHub/Tools/..."
                      className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 font-mono text-[11.5px] outline-none focus:border-[var(--accent)]"
                    />
                  </div>
                </div>
              )}
            </div>

          </div>

          {/* Right Discovery Panel */}
          {!isEdit && (
            <div className="flex min-h-[380px] min-w-0 flex-1 flex-col overflow-hidden bg-[var(--bg-subtle)]/35 pt-4 pb-2">
              <div className="flex min-w-0 items-center gap-2 px-4">
                <div className="relative min-w-0 flex-1">
                  <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--text-muted)]" />
                  <input
                    type="text"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder={tr(
                      '搜索开源工具、HuggingFace Spaces 或粘贴仓库链接...',
                      'Search tools, HF Spaces, or paste repo URL...',
                    )}
                    className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-card)] pl-8 pr-3 text-xs outline-none focus:border-[var(--accent)]"
                  />
                </div>
              </div>

              <div className="mt-2.5 flex flex-wrap gap-1.5 px-4">
                {categories.map((cat) => {
                  const active = category === cat.id
                  return (
                    <button
                      key={cat.id}
                      type="button"
                      onClick={() => setCategory(cat.id)}
                      className={`rounded-full px-2.5 py-1 text-[11px] font-medium transition cursor-pointer ${
                        active
                          ? 'bg-[var(--accent)] text-white'
                          : 'border border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)]'
                      }`}
                    >
                      {cat.label}
                    </button>
                  )
                })}
              </div>

              <div className="mt-2 min-w-0 flex-1 space-y-2.5 overflow-y-auto px-4 py-2">
                {loadingList && catalogItems.length === 0 ? (
                  <div className="flex h-48 items-center justify-center gap-2 text-xs text-[var(--text-muted)]">
                    <Loader2 className="h-4 w-4 animate-spin" />
                    {tr('正在搜索开源工具...', 'Searching open-source tools...')}
                  </div>
                ) : catalogItems.length === 0 ? (
                  <div className="flex h-48 items-center justify-center text-xs text-[var(--text-muted)]">
                    {tr('未找到匹配的开源工具', 'No matching tools found')}
                  </div>
                ) : (
                  catalogItems.map((item) => {
                    const alreadyAdded = existingIds.includes(item.id)
                    const rt = runtimeStates?.[item.id]
                    const isRunning = rt?.status === 'running'
                    const selected = selectedRepoId === (item.repo_id || item.id)
                    return (
                      <div
                        key={`${item.source}_${item.id}_${item.repo_id}`}
                        onClick={() => {
                          if (item.runnable) {
                            applyCatalogItemToForm(item)
                          } else {
                            void showAlert({
                              tone: 'warning',
                              title: item.name,
                              message: tr(
                                '该 Space 基于 Docker 容器运行，云端算力环境暂不支持。',
                                'Docker Spaces are not supported in the cloud runtime.',
                              ),
                            })
                          }
                        }}
                        className={`flex min-w-0 flex-col gap-1.5 rounded-xl bg-[var(--bg-card)] px-3.5 py-3 shadow-[var(--shadow-card)] transition-all duration-150 ${
                          !item.runnable
                            ? 'opacity-60 cursor-not-allowed'
                            : selected
                              ? 'ring-2 ring-[var(--accent)] shadow-[var(--shadow-card-hover)] cursor-pointer'
                              : alreadyAdded
                                ? 'ring-1 ring-[var(--success)]/45 hover:shadow-[var(--shadow-card-hover)] hover:-translate-y-[1px] cursor-pointer'
                                : 'hover:shadow-[var(--shadow-card-hover)] hover:-translate-y-[1px] cursor-pointer'
                        }`}
                      >
                        <div className="flex min-w-0 items-center justify-between gap-2">
                          <div className="flex min-w-0 flex-1 items-center gap-1.5">
                            <span className="truncate text-[13px] font-semibold text-[var(--text-primary)]">
                              {item.name}
                            </span>
                            <span className="shrink-0 rounded bg-[var(--bg-subtle)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-secondary)]">
                              {sourceLabel(item.source, item.sdk)}
                            </span>
                            {isRunning ? (
                              <span className="inline-flex shrink-0 items-center gap-1 rounded bg-[var(--success-soft)] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--success)]">
                                <span className="h-1.5 w-1.5 rounded-full bg-[var(--success)]" />
                                {tr('运行中', 'Running')}
                              </span>
                            ) : alreadyAdded ? (
                              <span className="inline-flex shrink-0 items-center gap-0.5 rounded bg-[var(--success-soft)] px-1.5 py-0.5 text-[10px] font-semibold text-[var(--success)]">
                                <Check className="h-2.5 w-2.5" />
                                {tr('已安装', 'Installed')}
                              </span>
                            ) : null}
                            {item.likes > 0 && (
                              <span className="inline-flex shrink-0 items-center gap-0.5 text-[10px] text-[var(--text-muted)]">
                                <Heart className="h-2.5 w-2.5" />
                                {item.likes}
                              </span>
                            )}
                            {!item.runnable && (
                              <span className="shrink-0 rounded bg-[var(--warning-soft)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--warning)]">
                                {tr('暂不支持', 'Unsupported')}
                              </span>
                            )}
                          </div>

                          <div className="flex shrink-0 items-center gap-1">
                            {item.repo_url && (
                              <button
                                type="button"
                                title={tr('打开项目主页', 'Open Repository')}
                                onClick={(e) => {
                                  e.stopPropagation()
                                  void invokeAction('open_url', { url: item.repo_url })
                                }}
                                className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                              >
                                <ExternalLink className="h-3.5 w-3.5" />
                              </button>
                            )}
                            <button
                              type="button"
                              disabled={!item.runnable || saving}
                              onClick={(e) => {
                                e.stopPropagation()
                                void handleQuickAddItem(item)
                              }}
                              className={`inline-flex h-6.5 shrink-0 items-center gap-1 rounded-lg border px-2.5 text-[11px] font-semibold transition cursor-pointer disabled:opacity-45 ${
                                alreadyAdded
                                  ? 'border-[var(--success)]/40 bg-[var(--success-soft)] text-[var(--success)] hover:opacity-85'
                                  : 'border-[var(--border-strong)] bg-[var(--bg-card)] text-[var(--text-primary)] hover:border-[var(--accent)] hover:text-[var(--accent)]'
                              }`}
                            >
                              {addingRepoKey === `${item.source}_${item.id}_${item.repo_id}` ? (
                                <>
                                  <Loader2 className="h-3 w-3 animate-spin" />
                                  {tr('添加中', 'Adding')}
                                </>
                              ) : alreadyAdded ? (
                                <>
                                  <Check className="h-3 w-3" />
                                  {tr('切换', 'Open')}
                                </>
                              ) : (
                                <>
                                  <Download className="h-3 w-3" />
                                  {tr('添加', 'Add')}
                                </>
                              )}
                            </button>
                          </div>
                        </div>

                        {item.repo_id && (
                          <div className="truncate font-mono text-[10.5px] text-[var(--text-muted)]">
                            {item.repo_id}
                          </div>
                        )}
                        {(item.summary_zh || item.summary_en) && (
                          <div className="line-clamp-2 text-[11.5px] leading-snug text-[var(--text-secondary)]">
                            {tr(item.summary_zh || '', item.summary_en || '')}
                          </div>
                        )}
                      </div>
                    )
                  })
                )}
              </div>
            </div>
          )}
        </div>

        {/* Unified Bottom Footer */}
        <div className="flex shrink-0 items-center justify-between border-t border-[var(--border)] bg-[var(--bg-card)] px-5 py-3">
          <div className="min-w-0 truncate text-[11.5px] text-[var(--text-muted)]">
            {name.trim() ? name.trim() : ''}
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="h-8 rounded-lg border border-[var(--border)] px-3.5 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
            >
              {tr('取消', 'Cancel')}
            </button>
            <button
              type="button"
              disabled={!name.trim() || saving}
              onClick={handleSaveForm}
              className="h-8 rounded-lg bg-[var(--accent)] px-4 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer"
            >
              {saving ? tr('保存中...', 'Saving...') : tr('保存', 'Save')}
            </button>
          </div>
        </div>
      </div>
    </dialog>
  )
}
