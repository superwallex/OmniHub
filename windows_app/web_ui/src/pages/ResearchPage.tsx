import { createTr } from '../i18n'
import React, { useMemo, useRef, useState } from 'react'
import {
  ArrowRight,
  ArrowUp,
  AudioLines,
  BarChart3,
  BookOpen,
  Check,
  CheckSquare,
  ChevronDown,
  ClipboardCheck,
  Copy,
  Edit3,
  ExternalLink,
  FileText,
  Film,
  FolderOpen,
  GitBranch,
  Globe,
  HelpCircle,
  Layers,
  MessageSquarePlus,
  Plus,
  Presentation,
  RefreshCw,
  Search,
  Sparkles,
  Subtitles,
  Trash2,
  Video,
  X,
} from 'lucide-react'
import type {
  AppState,
  NotebookItem,
  NotebookSource,
  NotebookStudioOutput,
  SettingsTabId,
  StudioOutputType,
} from '../types'
import { copyToClipboard, invokeAction } from '../api'
import { useAppDialog } from '../components/AppDialogProvider'
import { AddSourceModal } from '../components/AddSourceModal'
import { NotebookStudioViewer } from '../components/NotebookStudioViewer'
import { Badge, SegmentedControl } from '../components/UiPrimitives'
import { useNativeWebEmbed } from '../utils/useNativeWebEmbed'

interface Props {
  state: AppState
  onOpenSettings: (tab?: SettingsTabId) => void
  nativeOverlayBlocked?: boolean
}

type MainViewMode = 'notebook' | 'media_batch'

const STUDIO_CARDS: Array<{
  type: StudioOutputType
  zh: string
  en: string
  icon: React.ReactNode
}> = [
  { type: 'audio_overview', zh: '音频概览', en: 'Audio Overview', icon: <AudioLines className="h-4 w-4 text-[var(--accent)]" /> },
  { type: 'slides', zh: '演示文稿', en: 'Slides', icon: <Presentation className="h-4 w-4 text-[var(--accent)]" /> },
  { type: 'video_overview', zh: '视频概览', en: 'Video Overview', icon: <Video className="h-4 w-4 text-[var(--accent)]" /> },
  { type: 'mind_map', zh: '思维导图', en: 'Mind Map', icon: <GitBranch className="h-4 w-4 text-[var(--accent)]" /> },
  { type: 'report', zh: '报告', en: 'Report', icon: <FileText className="h-4 w-4 text-[var(--accent)]" /> },
  { type: 'flashcards', zh: '闪卡', en: 'Flashcards', icon: <Layers className="h-4 w-4 text-[var(--accent)]" /> },
  { type: 'quiz', zh: '测验', en: 'Quiz', icon: <HelpCircle className="h-4 w-4 text-[var(--accent)]" /> },
  { type: 'infographic', zh: '信息图', en: 'Infographic', icon: <BarChart3 className="h-4 w-4 text-[var(--accent)]" /> },
]

export const ResearchPage: React.FC<Props> = ({ state, onOpenSettings, nativeOverlayBlocked = false }) => {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)
  const engine = state.research_notebook_engine || 'google_notebooklm'
  const { showAlert } = useAppDialog()

  const [mainView, setMainView] = useState<MainViewMode>('notebook')
  const [nbMenuOpen, setNbMenuOpen] = useState(false)
  const [renamingNb, setRenamingNb] = useState(false)
  const [nbNameDraft, setNbNameDraft] = useState('')
  const [addSourceOpen, setAddSourceOpen] = useState(false)

  // Left Source Pane state
  const [webQuery, setWebQuery] = useState('')
  const [webMode, setWebMode] = useState<'fast' | 'deep'>('fast')
  const [webSearching, setWebSearching] = useState(false)
  const [savingNote, setSavingNote] = useState(false)
  const [busyStudioTypes, setBusyStudioTypes] = useState<Record<string, boolean>>({})
  const [creatingNb, setCreatingNb] = useState(false)
  const [newNoteOpen, setNewNoteOpen] = useState(false)
  const [noteTitleDraft, setNoteTitleDraft] = useState('')
  const [noteBodyDraft, setNoteBodyDraft] = useState('')
  const [previewSource, setPreviewSource] = useState<NotebookSource | null>(null)

  // Center Chat Pane state
  const [chatDraft, setChatDraft] = useState('')
  const chatEndRef = useRef<HTMLDivElement>(null)

  // Right Studio Pane state
  const [viewingOutputId, setViewingOutputId] = useState<string | null>(null)

  // Batch Media Captions & Analysis state (preserved cleanly under second segment)
  const [mediaFilterProject, setMediaFilterProject] = useState<string>('all')
  const [mediaSearch, setMediaSearch] = useState('')
  const [selectedMediaPaths, setSelectedMediaPaths] = useState<string[]>([])
  const [analysisMode, setAnalysisMode] = useState<'srt_bilingual' | 'storyboard_analysis'>('srt_bilingual')
  const [analysisExtraPrompt, setAnalysisExtraPrompt] = useState('')
  const [analysisAutoSync, setAnalysisAutoSync] = useState(false)
  const [analysisBusy, setAnalysisBusy] = useState(false)

  const nbState = state.notebooks || { active_notebook_id: 'nb_default', notebooks: [] }
  const notebooks = nbState.notebooks || []
  const activeNb: NotebookItem =
    notebooks.find((n) => n.id === nbState.active_notebook_id) ||
    notebooks[0] || {
      id: 'nb_default',
      title: tr('未命名的笔记本', 'Untitled Notebook'),
      created_ts: 0,
      updated_ts: 0,
      chat_busy: false,
      sources: [],
      chat_messages: [],
      studio_outputs: [],
    }

  const sources = activeNb.sources || []
  const selectedSourcesCount = sources.filter((s) => s.selected).length
  const allSelected = sources.length > 0 && selectedSourcesCount === sources.length
  const chatMessages = activeNb.chat_messages || []
  const studioOutputs = activeNb.studio_outputs || []
  const viewingOutput: NotebookStudioOutput | null =
    studioOutputs.find((o) => o.id === viewingOutputId) || null

  const shouldShowNativeEmbed =
    engine === 'google_notebooklm' &&
    mainView === 'notebook' &&
    !nativeOverlayBlocked &&
    !previewSource &&
    !addSourceOpen &&
    !viewingOutputId

  const { hostRef: embedHostRef, syncRect: syncEmbeddedRect } = useNativeWebEmbed({
    actionName: 'embedded_notebooklm_sync',
    supported: Boolean(state.embedded_notebooklm_supported),
    visible: shouldShowNativeEmbed,
  })

  const mediaProjects = state.media_projects || []
  const projectMap = useMemo(() => {
    const m: Record<string, string> = { shared: tr('公共素材库', 'Shared Library') }
    for (const p of mediaProjects) m[p.id] = p.name
    return m
  }, [mediaProjects, state.language])

  const filteredMediaItems = useMemo(() => {
    const q = mediaSearch.trim().toLowerCase()
    return state.local_media_items.filter((it) => {
      const pid = it.project_id || 'proj_default'
      if (mediaFilterProject !== 'all' && pid !== mediaFilterProject) return false
      if (q && !it.filename.toLowerCase().includes(q)) return false
      return true
    })
  }, [state.local_media_items, mediaFilterProject, mediaSearch])

  const mediaAnalysisTasks = useMemo(
    () => (state.research_tasks || []).filter((t) => t.kind === 'media_srt' || t.kind === 'media_storyboard'),
    [state.research_tasks],
  )

  const requireApiKey = () => {
    void showAlert({
      tone: 'warning',
      title: 'Google AI Studio',
      message: tr('请先在设置中填写 Google AI Studio API Key。', 'Set Google AI Studio API Key in Settings first.'),
      actionLabel: tr('前往设置', 'Settings'),
      onAction: () => onOpenSettings('keys_tools'),
    })
  }

  const handleWebSearch = async () => {
    const q = webQuery.trim()
    if (!q || webSearching) return
    if (!state.ai_studio_key_configured) {
      requireApiKey()
      return
    }
    setWebSearching(true)
    try {
      const res = await invokeAction<{ ok?: boolean; message?: string }>('notebook_add_web_source', {
        notebook_id: activeNb.id,
        query: q,
        mode: webMode,
      })
      if (res?.ok === false) {
        void showAlert({ tone: 'error', title: tr('搜索失败', 'Search Failed'), message: res.message || tr('搜索失败', 'Search failed') })
      } else {
        setWebQuery('')
      }
    } finally {
      setWebSearching(false)
    }
  }

  const handleSaveNote = async () => {
    const body = noteBodyDraft.trim()
    if (!body || savingNote) return
    setSavingNote(true)
    try {
      await invokeAction('notebook_add_text_source', {
        notebook_id: activeNb.id,
        title: noteTitleDraft.trim() || tr('新笔记', 'New Note'),
        content: body,
        kind: 'note',
      })
      setNoteTitleDraft('')
      setNoteBodyDraft('')
      setNewNoteOpen(false)
    } finally {
      setSavingNote(false)
    }
  }

  const handleSendChat = async (overrideQuestion?: string) => {
    const q = (overrideQuestion ?? chatDraft).trim()
    if (!q || activeNb.chat_busy) return
    if (!state.ai_studio_key_configured) {
      requireApiKey()
      return
    }
    if (overrideQuestion === undefined) setChatDraft('')
    const res = await invokeAction<{ ok?: boolean; message?: string }>('notebook_send_chat', {
      notebook_id: activeNb.id,
      question: q,
    })
    if (res?.ok === false && res.message) {
      void showAlert({ tone: 'error', title: tr('发送失败', 'Failed'), message: res.message })
    } else {
      setTimeout(() => chatEndRef.current?.scrollIntoView({ behavior: 'smooth' }), 80)
    }
  }

  const handleGenerateStudio = async (studioType: StudioOutputType) => {
    if (busyStudioTypes[studioType]) return
    if (!state.ai_studio_key_configured) {
      requireApiKey()
      return
    }
    setBusyStudioTypes((prev) => ({ ...prev, [studioType]: true }))
    try {
      const res = await invokeAction<{ ok?: boolean; message?: string; output?: NotebookStudioOutput }>(
        'notebook_generate_studio',
        {
          notebook_id: activeNb.id,
          studio_type: studioType,
        },
      )
      if (res?.ok === false && res.message) {
        void showAlert({ tone: 'error', title: tr('生成失败', 'Generation Failed'), message: res.message })
      }
    } finally {
      setBusyStudioTypes((prev) => {
        const next = { ...prev }
        delete next[studioType]
        return next
      })
    }
  }

  const handleStartBatchAnalysis = async () => {
    if (selectedMediaPaths.length === 0 || analysisBusy) return
    if (!state.ai_studio_key_configured) {
      requireApiKey()
      return
    }
    setAnalysisBusy(true)
    try {
      const resp = await invokeAction<{ ok?: boolean; message?: string }>('start_media_analysis_task', {
        media_paths: selectedMediaPaths,
        analysis_mode: analysisMode,
        extra_prompt: analysisExtraPrompt.trim(),
        auto_sync_drive: analysisAutoSync,
      })
      if (resp?.ok === false) {
        void showAlert({ tone: 'error', title: tr('提交失败', 'Submit Failed'), message: resp?.message || tr('提交失败', 'Failed') })
      } else {
        setSelectedMediaPaths([])
        if (resp?.message) {
          void showAlert({ tone: 'success', title: tr('批量处理', 'Batch'), message: resp.message })
        }
      }
    } finally {
      setAnalysisBusy(false)
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      {/* 52px Glass Topbar */}
      <header className="glass-topbar flex h-[52px] shrink-0 items-center justify-between gap-3 px-5">
        {/* Left: Engine Title or Notebook Switcher */}
        {engine === 'google_notebooklm' ? (
          <div className="flex min-w-0 items-center gap-2">
            <BookOpen className="h-4 w-4 shrink-0 text-[var(--accent)]" />
            <span className="truncate text-[14px] font-semibold text-[var(--text-primary)]">
              Google NotebookLM
            </span>
          </div>
        ) : (
          <div className="relative flex min-w-0 items-center gap-2">
            {renamingNb ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  if (nbNameDraft.trim()) {
                    void invokeAction('notebook_rename', {
                      notebook_id: activeNb.id,
                      title: nbNameDraft.trim(),
                    })
                  }
                  setRenamingNb(false)
                }}
                className="flex items-center gap-1.5"
              >
                <input
                  type="text"
                  autoFocus
                  value={nbNameDraft}
                  onChange={(e) => setNbNameDraft(e.target.value)}
                  onBlur={() => setRenamingNb(false)}
                  className="h-8 w-52 rounded-lg border border-[var(--accent)] bg-[var(--bg-input)] px-2.5 text-xs font-semibold outline-none"
                />
              </form>
            ) : (
              <button
                type="button"
                onClick={() => setNbMenuOpen((v) => !v)}
                className="inline-flex h-8 max-w-[260px] items-center gap-1.5 rounded-lg px-2 text-[14px] font-semibold text-[var(--text-primary)] hover:bg-[var(--bg-hover)] cursor-pointer"
              >
                <BookOpen className="h-4 w-4 shrink-0 text-[var(--accent)]" />
                <span className="truncate">{activeNb.title}</span>
                <ChevronDown className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)]" />
              </button>
            )}

            <button
              type="button"
              onClick={() => {
                setNbNameDraft(activeNb.title)
                setRenamingNb(true)
              }}
              title={tr('重命名笔记本', 'Rename Notebook')}
              className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              <Edit3 className="h-3.5 w-3.5" />
            </button>

            <button
              type="button"
              disabled={creatingNb}
              onClick={async () => {
                setCreatingNb(true)
                try {
                  await invokeAction('notebook_create', { title: '' })
                } finally {
                  setCreatingNb(false)
                }
              }}
              title={tr('新建笔记本', 'New Notebook')}
              className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-2.5 text-xs font-medium hover:border-[var(--accent)] disabled:opacity-45 cursor-pointer"
            >
              <Plus className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">{creatingNb ? tr('创建中...', 'Creating...') : tr('新建笔记本', 'New')}</span>
            </button>

            {nbMenuOpen && (
              <div className="anim-pop-down absolute left-0 top-10 z-40 w-64 rounded-2xl bg-[var(--bg-card)] p-1.5 shadow-[var(--shadow-float)]">
                <div className="max-h-60 overflow-y-auto">
                  {notebooks.map((nb) => {
                    const isCur = nb.id === activeNb.id
                    return (
                      <div
                        key={nb.id}
                        className={`group flex items-center justify-between rounded-xl px-2.5 py-2 text-xs ${
                          isCur ? 'bg-[var(--accent-soft)] font-semibold text-[var(--accent)]' : 'hover:bg-[var(--bg-hover)]'
                        }`}
                      >
                        <button
                          type="button"
                          onClick={() => {
                            void invokeAction('notebook_select', { notebook_id: nb.id })
                            setNbMenuOpen(false)
                          }}
                          className="min-w-0 flex-1 truncate text-left cursor-pointer"
                        >
                          {nb.title}
                        </button>
                        {notebooks.length > 1 && (
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation()
                              void invokeAction('notebook_delete', { notebook_id: nb.id })
                            }}
                            className="ml-2 hidden text-[var(--text-muted)] hover:text-[var(--danger)] group-hover:inline-flex cursor-pointer"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </div>
                    )
                  })}
                </div>
              </div>
            )}
          </div>
        )}

        {/* Center Segmented Switch */}
        <SegmentedControl<MainViewMode>
          value={mainView}
          onChange={setMainView}
          options={[
            {
              id: 'notebook',
              label: engine === 'google_notebooklm' ? 'Google NotebookLM' : tr('OmniHub 笔记本', 'OmniHub Notebook'),
            },
            { id: 'media_batch', label: tr('批量处理', 'Batch') },
          ]}
        />

        {/* Right Controls */}
        <div className="flex items-center gap-2">
          {engine === 'google_notebooklm' && mainView === 'notebook' && state.embedded_notebooklm_supported && (
            <button
              type="button"
              onClick={() => syncEmbeddedRect('reload')}
              title={tr('刷新页面', 'Reload')}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-2.5 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
            >
              <RefreshCw className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
              <span className="hidden md:inline">{tr('刷新', 'Reload')}</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => invokeAction('open_research_dir')}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-2.5 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
          >
            <FolderOpen className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
            <span className="hidden md:inline">{tr('打开目录', 'Folder')}</span>
          </button>

          {engine === 'google_notebooklm' && (
            <>
              <button
                type="button"
                onClick={() => invokeAction('open_url', { url: 'https://notebooklm.google.com' })}
                title={tr('用电脑默认浏览器打开', 'Open in system browser')}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-2.5 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
              >
                <Globe className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
                <span className="hidden lg:inline">{tr('浏览器', 'Browser')}</span>
              </button>
              <button
                type="button"
                onClick={() => invokeAction('open_notebooklm_window', { url: 'https://notebooklm.google.com' })}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
              >
                <ExternalLink className="h-3.5 w-3.5" />
                <span>{tr('独立窗口', 'Popout')}</span>
              </button>
            </>
          )}
        </div>
      </header>

      {mainView === 'notebook' ? (
        engine === 'google_notebooklm' ? (
          /* ── EMBEDDED GOOGLE NOTEBOOKLM HOST ── */
          <div
            ref={embedHostRef}
            data-testid="google-notebooklm-embed-host"
            className="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden bg-[var(--bg-app)]"
          >
            {state.embedded_notebooklm_supported ? (
              <div className="flex flex-col items-center gap-2 text-center text-xs text-[var(--text-muted)]">
                <div className="h-5 w-5 animate-spin rounded-full border-2 border-[var(--accent)] border-t-transparent" />
                <span>{tr('正在加载 Google NotebookLM...', 'Loading Google NotebookLM...')}</span>
              </div>
            ) : (
              <div className="flex max-w-md flex-col items-center gap-3 rounded-2xl bg-[var(--bg-card)] p-6 text-center shadow-[var(--shadow-card)]">
                <BookOpen className="h-7 w-7 text-[var(--accent)]" />
                <div className="text-[14px] font-semibold text-[var(--text-primary)]">
                  Google NotebookLM
                </div>
                <div className="flex items-center gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => invokeAction('open_notebooklm_window', { url: 'https://notebooklm.google.com' })}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
                  >
                    <ExternalLink className="h-3.5 w-3.5" />
                    {tr('打开 Google NotebookLM', 'Open Google NotebookLM')}
                  </button>
                  <button
                    type="button"
                    onClick={() => invokeAction('set_research_notebook_engine', { engine: 'omnihub_notebook' })}
                    className="inline-flex h-8 items-center rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
                  >
                    {tr('切回 OmniHub 笔记本', 'Use OmniHub Notebook')}
                  </button>
                </div>
              </div>
            )}
          </div>
        ) : (
          /* ── 3-COLUMN OMNIHUB NOTEBOOK WORKSPACE ── */
          <div className="flex min-h-0 flex-1 overflow-hidden">
          {/* LEFT PANE: SOURCES */}
          <aside className="flex w-[276px] shrink-0 flex-col border-r border-[var(--border)] bg-[var(--bg-card)]/60">
            <div className="flex items-center justify-between border-b border-[var(--border)] px-4 py-3">
              <span className="text-[13px] font-semibold text-[var(--text-primary)]">
                {tr('来源', 'Sources')}
              </span>
              {sources.length > 0 && (
                <label className="inline-flex items-center gap-1.5 text-[11px] text-[var(--text-secondary)] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={allSelected}
                    onChange={(e) =>
                      void invokeAction('notebook_toggle_all_sources', {
                        notebook_id: activeNb.id,
                        selected: e.target.checked,
                      })
                    }
                    className="rounded accent-[var(--accent)]"
                  />
                  <span>{tr('全选', 'All')}</span>
                </label>
              )}
            </div>

            <div className="flex flex-col gap-2.5 p-3">
              {/* + Add Source & + Create Note */}
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => setAddSourceOpen(true)}
                  className="inline-flex h-8 items-center justify-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-2 text-xs font-medium text-[var(--text-primary)] shadow-xs hover:border-[var(--accent)] cursor-pointer"
                >
                  <Plus className="h-3.5 w-3.5 text-[var(--accent)]" />
                  <span>{tr('添加来源', 'Add Source')}</span>
                </button>
                <button
                  type="button"
                  onClick={() => setNewNoteOpen((v) => !v)}
                  className="inline-flex h-8 items-center justify-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-2 text-xs font-medium text-[var(--text-primary)] shadow-xs hover:border-[var(--accent)] cursor-pointer"
                >
                  <FileText className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
                  <span>{tr('创建笔记', 'New Note')}</span>
                </button>
              </div>

              {newNoteOpen && (
                <div className="flex flex-col gap-2 rounded-xl bg-[var(--bg-card)] p-2.5 shadow-[var(--shadow-card)]">
                  <input
                    type="text"
                    value={noteTitleDraft}
                    onChange={(e) => setNoteTitleDraft(e.target.value)}
                    placeholder={tr('笔记标题...', 'Note title...')}
                    className="h-7 rounded-md border border-[var(--border)] bg-[var(--bg-input)] px-2 text-xs outline-none"
                  />
                  <textarea
                    rows={3}
                    value={noteBodyDraft}
                    onChange={(e) => setNoteBodyDraft(e.target.value)}
                    placeholder={tr('输入笔记正文...', 'Write note content...')}
                    className="w-full resize-none rounded-md border border-[var(--border)] bg-[var(--bg-input)] p-2 text-xs outline-none"
                  />
                  <div className="flex justify-end gap-1.5">
                    <button
                      type="button"
                      onClick={() => setNewNoteOpen(false)}
                      className="h-6 rounded px-2 text-[11px] text-[var(--text-secondary)] cursor-pointer"
                    >
                      {tr('取消', 'Cancel')}
                    </button>
                    <button
                      type="button"
                      disabled={!noteBodyDraft.trim()}
                      onClick={handleSaveNote}
                      className="h-6 rounded bg-[var(--accent)] px-2.5 text-[11px] font-semibold text-white disabled:opacity-45 cursor-pointer"
                    >
                      {tr('保存', 'Save')}
                    </button>
                  </div>
                </div>
              )}

              {/* Search Web for New Sources */}
              <div className="flex flex-col gap-1.5 rounded-xl bg-[var(--bg-subtle)] p-2.5">
                <div className="flex items-center gap-1.5">
                  <Search className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)]" />
                  <input
                    type="text"
                    value={webQuery}
                    onChange={(e) => setWebQuery(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') void handleWebSearch()
                    }}
                    placeholder={tr('在网络中搜索新来源', 'Search web sources')}
                    className="h-6 min-w-0 flex-1 bg-transparent text-xs outline-none placeholder:text-[var(--text-muted)]"
                  />
                </div>
                <div className="flex items-center justify-between pt-0.5">
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => setWebMode('fast')}
                      className={`rounded-md px-2 py-0.5 text-[10.5px] font-medium cursor-pointer ${
                        webMode === 'fast'
                          ? 'bg-[var(--bg-card)] text-[var(--text-primary)] shadow-xs'
                          : 'text-[var(--text-secondary)]'
                      }`}
                    >
                      {tr('快速搜索', 'Fast')}
                    </button>
                    <button
                      type="button"
                      onClick={() => setWebMode('deep')}
                      className={`rounded-md px-2 py-0.5 text-[10.5px] font-medium cursor-pointer ${
                        webMode === 'deep'
                          ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                          : 'text-[var(--text-secondary)]'
                      }`}
                    >
                      {tr('深度调研', 'Deep')}
                    </button>
                  </div>
                  <button
                    type="button"
                    disabled={!webQuery.trim()}
                    onClick={handleWebSearch}
                    className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-[var(--accent)] text-white disabled:opacity-40 cursor-pointer"
                  >
                    <ArrowRight className="h-3 w-3" />
                  </button>
                </div>
              </div>
            </div>

            {/* Source Items List */}
            <div className="min-h-0 flex-1 overflow-y-auto px-3 pb-3">
              {sources.length === 0 ? (
                <div className="py-10 text-center text-xs text-[var(--text-muted)]">
                  {tr('暂无来源', 'No sources')}
                </div>
              ) : (
                <div className="flex flex-col gap-1">
                  {sources.map((s) => (
                    <div
                      key={s.id}
                      className="group flex items-center gap-2 rounded-xl px-2.5 py-2 hover:bg-[var(--bg-hover)]"
                    >
                      <button
                        type="button"
                        onClick={() => setPreviewSource(s)}
                        className="flex min-w-0 flex-1 items-center gap-2 text-left cursor-pointer"
                      >
                        <span
                          className={`h-2 w-2 shrink-0 rounded-full ${
                            s.status === 'loading'
                              ? 'animate-pulse bg-[var(--accent)]'
                              : s.status === 'failed'
                                ? 'bg-[var(--danger)]'
                                : 'bg-[var(--success)]'
                          }`}
                        />
                        {s.kind === 'url' ? (
                          <Globe className="h-3.5 w-3.5 shrink-0 text-[var(--accent)]" />
                        ) : s.kind === 'web_search' ? (
                          <Sparkles className="h-3.5 w-3.5 shrink-0 text-[var(--accent)]" />
                        ) : (
                          <FileText className="h-3.5 w-3.5 shrink-0 text-[var(--text-secondary)]" />
                        )}
                        <span className="min-w-0 flex-1 truncate text-xs font-medium text-[var(--text-primary)]">
                          {s.title}
                        </span>
                      </button>

                      <button
                        type="button"
                        onClick={() =>
                          void invokeAction('notebook_delete_source', {
                            notebook_id: activeNb.id,
                            source_id: s.id,
                          })
                        }
                        className="hidden text-[var(--text-muted)] hover:text-[var(--danger)] group-hover:inline-flex cursor-pointer"
                      >
                        <Trash2 className="h-3 w-3" />
                      </button>

                      <input
                        type="checkbox"
                        checked={s.selected}
                        onChange={(e) =>
                          void invokeAction('notebook_toggle_source', {
                            notebook_id: activeNb.id,
                            source_id: s.id,
                            selected: e.target.checked,
                          })
                        }
                        className="shrink-0 rounded accent-[var(--accent)] cursor-pointer"
                      />
                    </div>
                  ))}
                </div>
              )}
            </div>
          </aside>

          {/* CENTER PANE: GROUNDED CHAT */}
          <section className="relative flex min-w-0 flex-1 flex-col overflow-hidden bg-[var(--bg-app)]">
            <div className="min-h-0 flex-1 overflow-y-auto px-6 pt-5 pb-28">
              {chatMessages.length === 0 ? (
                <div className="mx-auto flex h-full max-w-[640px] flex-col justify-center py-8">
                  <h2 className="text-xl font-semibold tracking-tight text-[var(--text-primary)]">
                    {tr('研究对话', 'Research Chat')}
                  </h2>

                  <div className="mt-6 grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                    {(
                      [
                        [
                          tr('了解新主题', 'Explore a Topic'),
                          tr('请帮我梳理已选来源的核心脉络与关键结论。', 'Summarize the key themes and takeaways across my selected sources.'),
                        ],
                        [
                          tr('创建内容', 'Create Content'),
                          tr('请结合来源资料，整理一份可直接用于视频或演讲的文案大纲。', 'Draft an engaging script or outline based on my sources.'),
                        ],
                        [
                          tr('推进项目', 'Move Project Forward'),
                          tr('请对比来源里的不同方案，列出可执行清单与待确认风险。', 'Compare options in the sources and list actionable next steps.'),
                        ],
                      ] as Array<[string, string]>
                    ).map(([label, promptText]) => (
                      <button
                        key={label}
                        type="button"
                        onClick={() => void handleSendChat(promptText)}
                        className="flex flex-col justify-between gap-2 rounded-2xl bg-[var(--bg-card)] p-3.5 text-left shadow-[var(--shadow-card)] hover:ring-1 hover:ring-[var(--accent)]/40 cursor-pointer"
                      >
                        <span className="text-xs font-semibold text-[var(--text-primary)]">{label}</span>
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="mx-auto flex max-w-[740px] flex-col gap-4">
                  <div className="flex justify-end">
                    <button
                      type="button"
                      onClick={() => void invokeAction('notebook_clear_chat', { notebook_id: activeNb.id })}
                      className="text-[11px] text-[var(--text-muted)] hover:text-[var(--danger)] cursor-pointer"
                    >
                      {tr('清空对话', 'Clear chat')}
                    </button>
                  </div>
                  {chatMessages.map((msg) => (
                    <div
                      key={msg.id}
                      className={`flex flex-col gap-1.5 ${msg.role === 'user' ? 'items-end' : 'items-start'}`}
                    >
                      <div
                        className={`max-w-[88%] rounded-2xl px-4 py-3 text-[13px] leading-relaxed ${
                          msg.role === 'user'
                            ? 'bg-[var(--accent)] text-white'
                            : msg.is_error
                              ? 'bg-[var(--danger-soft)] text-[var(--danger)]'
                              : 'bg-[var(--bg-card)] text-[var(--text-primary)] shadow-[var(--shadow-card)] selectable'
                        }`}
                      >
                        <div className="whitespace-pre-wrap break-words">{msg.content}</div>
                      </div>
                      {msg.role === 'assistant' && !msg.is_error && (
                        <div className="flex flex-wrap items-center gap-2 px-1">
                          {(msg.citations || []).slice(0, 3).map((c) => (
                            <span
                              key={c}
                              className="rounded-full bg-[var(--bg-subtle)] px-2 py-0.5 text-[10.5px] text-[var(--text-muted)]"
                            >
                              {c}
                            </span>
                          ))}
                          <button
                            type="button"
                            onClick={() =>
                              void invokeAction('notebook_add_text_source', {
                                notebook_id: activeNb.id,
                                title: `${tr('笔记', 'Note')} · ${msg.content.slice(0, 20)}`,
                                content: msg.content,
                                kind: 'note',
                              })
                            }
                            className="inline-flex items-center gap-1 text-[11px] text-[var(--accent)] hover:underline cursor-pointer"
                          >
                            <MessageSquarePlus className="h-3 w-3" />
                            {tr('存为来源笔记', 'Save to Sources')}
                          </button>
                        </div>
                      )}
                    </div>
                  ))}
                  {activeNb.chat_busy && (
                    <div className="flex items-center gap-2 text-xs text-[var(--text-muted)]">
                      <span className="h-2 w-2 animate-pulse rounded-full bg-[var(--accent)]" />
                      <span>{tr('正在结合来源思考...', 'Thinking...')}</span>
                    </div>
                  )}
                  <div ref={chatEndRef} />
                </div>
              )}
            </div>

            {/* Bottom Floating Chat Input */}
            <div className="pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-[var(--bg-app)] via-[var(--bg-app)]/90 to-transparent px-6 pb-4 pt-5">
              <div className="pointer-events-auto mx-auto flex max-w-[740px] items-center gap-2 rounded-2xl border border-[var(--border-strong)] bg-[var(--glass)] px-4 py-2.5 shadow-[var(--shadow-float)] backdrop-blur-md">
                <input
                  type="text"
                  value={chatDraft}
                  onChange={(e) => setChatDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.preventDefault()
                      void handleSendChat()
                    }
                  }}
                  placeholder={tr('提问或创作内容...', 'Ask or create content...')}
                  className="h-7 min-w-0 flex-1 bg-transparent text-[13px] text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
                />
                <span className="shrink-0 text-[11px] text-[var(--text-muted)]">
                  {selectedSourcesCount} {tr('个来源', 'sources')}
                </span>
                <button
                  type="button"
                  disabled={!chatDraft.trim() || activeNb.chat_busy}
                  onClick={() => void handleSendChat()}
                  className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[var(--accent)] text-white disabled:opacity-40 cursor-pointer"
                >
                  <ArrowUp className="h-4 w-4" />
                </button>
              </div>
            </div>
          </section>

          {/* RIGHT PANE: STUDIO 8-CARD GRID & OUTPUTS (Matching Official Image 5 Red Box) */}
          <aside className="flex w-[320px] xl:w-[356px] shrink-0 flex-col border-l border-[var(--border)] bg-[var(--bg-card)]/60">
            <div className="border-b border-[var(--border)] px-4 py-3 text-[13px] font-semibold text-[var(--text-primary)]">
              Studio
            </div>

            {/* 2x4 Grid of 8 Studio Creation Buttons */}
            <div className="grid grid-cols-2 gap-2 p-3">
              {STUDIO_CARDS.map((card) => {
                const isCardBusy = Boolean(busyStudioTypes[card.type])
                return (
                  <button
                    key={card.type}
                    type="button"
                    disabled={isCardBusy}
                    onClick={() => void handleGenerateStudio(card.type)}
                    className="flex h-11 items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-3 text-left text-xs font-medium text-[var(--text-primary)] transition-all duration-150 hover:border-[var(--accent)]/60 disabled:opacity-55 cursor-pointer"
                  >
                    {isCardBusy ? (
                      <RefreshCw className="h-4 w-4 shrink-0 animate-spin text-[var(--accent)]" />
                    ) : (
                      card.icon
                    )}
                    <span className="truncate">{isCardBusy ? tr('生成中…', 'Working…') : tr(card.zh, card.en)}</span>
                  </button>
                )
              })}
            </div>

            {/* Studio Generated Outputs List */}
            <div className="min-h-0 flex-1 overflow-y-auto px-3 pb-3">
              {studioOutputs.length === 0 ? (
                <div className="flex h-full min-h-[160px] flex-col items-center justify-center px-4 text-center text-xs text-[var(--text-muted)]">
                  <Sparkles className="mb-2 h-5 w-5 opacity-45" />
                  <span>{tr('暂无生成结果', 'No outputs')}</span>
                </div>
              ) : (
                <div className="flex flex-col gap-2">
                  {studioOutputs.map((out) => {
                    const cardMeta = STUDIO_CARDS.find((c) => c.type === out.type)
                    return (
                      <div
                        key={out.id}
                        onClick={() => setViewingOutputId(out.id)}
                        className="group flex items-center justify-between gap-2 rounded-xl bg-[var(--bg-card)] px-3 py-2.5 shadow-[var(--shadow-card)] transition-all duration-150 hover:-translate-y-[1px] hover:shadow-[var(--shadow-card-hover)] hover:ring-1 hover:ring-[var(--accent)]/40 cursor-pointer"
                      >
                        <div className="flex min-w-0 flex-1 items-center gap-2.5">
                          <span className="shrink-0">{cardMeta?.icon}</span>
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-xs font-medium text-[var(--text-primary)]">
                              {out.title}
                            </div>
                            <div className="mt-0.5 flex items-center gap-1.5 text-[10.5px] text-[var(--text-muted)]">
                              <span
                                className={`h-1.5 w-1.5 rounded-full ${
                                  out.status === 'running'
                                    ? 'animate-pulse bg-[var(--accent)]'
                                    : out.status === 'completed'
                                      ? 'bg-[var(--success)]'
                                      : 'bg-[var(--danger)]'
                                }`}
                              />
                              <span className="truncate">
                                {out.status === 'running'
                                  ? out.step_text || tr('生成中...', 'Generating...')
                                  : out.status === 'completed'
                                    ? tr('点击查看', 'Click to view')
                                    : tr('生成失败', 'Failed')}
                              </span>
                            </div>
                          </div>
                        </div>

                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation()
                            void invokeAction('notebook_delete_studio', {
                              notebook_id: activeNb.id,
                              output_id: out.id,
                            })
                          }}
                          className="hidden text-[var(--text-muted)] hover:text-[var(--danger)] group-hover:inline-flex cursor-pointer"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          </aside>
        </div>
        )
      ) : (
        /* ── VIEW 2: BATCH MEDIA CAPTIONS & STORYBOARD ANALYSIS ── */
        <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
          <div className="mx-auto flex max-w-[1180px] flex-col gap-5 pb-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={mediaFilterProject}
                  onChange={(e) => setMediaFilterProject(e.target.value)}
                  className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-2.5 text-xs outline-none focus:border-[var(--accent)] cursor-pointer"
                >
                  <option value="all">{tr('全部项目', 'All Projects')}</option>
                  {mediaProjects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                  <option value="shared">{tr('公共素材库', 'Shared Library')}</option>
                </select>

                <div className="relative">
                  <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--text-muted)]" />
                  <input
                    type="text"
                    value={mediaSearch}
                    onChange={(e) => setMediaSearch(e.target.value)}
                    placeholder={tr('搜索素材文件名...', 'Search files...')}
                    className="h-8 w-48 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] pl-8 pr-3 text-xs outline-none focus:border-[var(--accent)]"
                  />
                </div>

                <button
                  type="button"
                  onClick={() =>
                    setSelectedMediaPaths(
                      selectedMediaPaths.length === filteredMediaItems.length
                        ? []
                        : filteredMediaItems.slice(0, 10).map((it) => it.path),
                    )
                  }
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs hover:border-[var(--accent)] cursor-pointer"
                >
                  <CheckSquare className="h-3.5 w-3.5" />
                  {selectedMediaPaths.length > 0
                    ? tr(`已选 ${selectedMediaPaths.length} 项`, `Selected ${selectedMediaPaths.length}`)
                    : tr('全选 (最多10项)', 'Select All (max 10)')}
                </button>
              </div>

              <SegmentedControl<'srt_bilingual' | 'storyboard_analysis'>
                value={analysisMode}
                onChange={setAnalysisMode}
                options={[
                  { id: 'srt_bilingual', label: tr('提取双语字幕 (.srt)', 'Bilingual SRT') },
                  { id: 'storyboard_analysis', label: tr('反推画面提示词', 'Storyboard Prompt') },
                ]}
              />
            </div>

            {filteredMediaItems.length === 0 ? (
              <div className="rounded-2xl bg-[var(--bg-card)] py-14 text-center text-xs text-[var(--text-muted)] shadow-[var(--shadow-card)]">
                {tr('暂无本地素材，请先在「媒体创作」中添加', 'No local media files found')}
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5">
                {filteredMediaItems.map((it) => {
                  const checked = selectedMediaPaths.includes(it.path)
                  return (
                    <button
                      key={it.path}
                      type="button"
                      onClick={() =>
                        setSelectedMediaPaths((prev) =>
                          prev.includes(it.path) ? prev.filter((p) => p !== it.path) : [...prev, it.path].slice(0, 10),
                        )
                      }
                      className={`group relative flex flex-col overflow-hidden rounded-2xl bg-[var(--bg-card)] text-left shadow-[var(--shadow-card)] transition-all cursor-pointer ${
                        checked ? 'ring-2 ring-[var(--accent)]' : 'hover:opacity-95'
                      }`}
                    >
                      <div className="relative h-24 w-full bg-black/15">
                        {it.is_image ? (
                          <img src={it.url} alt={it.filename} className="h-full w-full object-cover" />
                        ) : (
                          <video src={it.url} muted preload="metadata" className="h-full w-full object-cover" />
                        )}
                        <span
                          className={`absolute right-2 top-2 flex h-5 w-5 items-center justify-center rounded-md border text-white ${
                            checked ? 'border-[var(--accent)] bg-[var(--accent)]' : 'border-white/75 bg-black/45'
                          }`}
                        >
                          {checked && <Check className="h-3 w-3" />}
                        </span>
                      </div>
                      <div className="p-2.5">
                        <div className="truncate text-xs font-medium text-[var(--text-primary)]">{it.filename}</div>
                        <div className="mt-0.5 truncate text-[10.5px] text-[var(--text-muted)]">
                          {projectMap[it.project_id || 'proj_default'] || tr('默认项目', 'Default')}
                        </div>
                      </div>
                    </button>
                  )
                })}
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-2xl bg-[var(--bg-card)] p-3.5 shadow-[var(--shadow-card)]">
              <input
                type="text"
                value={analysisExtraPrompt}
                onChange={(e) => setAnalysisExtraPrompt(e.target.value)}
                placeholder={tr('补充说明（可选）', 'Optional note...')}
                className="h-8 min-w-[220px] flex-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs outline-none focus:border-[var(--accent)]"
              />
              <label className="inline-flex items-center gap-1.5 text-xs text-[var(--text-secondary)] cursor-pointer">
                <input
                  type="checkbox"
                  checked={analysisAutoSync}
                  onChange={(e) => setAnalysisAutoSync(e.target.checked)}
                  className="rounded accent-[var(--accent)]"
                />
                <span>{tr('同步云盘', 'Sync Drive')}</span>
              </label>
              <button
                type="button"
                disabled={selectedMediaPaths.length === 0 || analysisBusy}
                onClick={handleStartBatchAnalysis}
                className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-4 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] disabled:opacity-45 cursor-pointer disabled:cursor-not-allowed"
              >
                <Subtitles className="h-3.5 w-3.5" />
                {analysisBusy
                  ? tr('提交中...', 'Submitting...')
                  : tr(`开始处理 (${selectedMediaPaths.length})`, `Process (${selectedMediaPaths.length})`)}
              </button>
            </div>

            {mediaAnalysisTasks.length > 0 && (
              <div className="flex flex-col gap-2 pt-2">
                {mediaAnalysisTasks.map((t) => (
                  <div
                    key={t.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-[var(--bg-card)] px-4 py-3 text-xs shadow-[var(--shadow-card)]"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="truncate font-semibold text-[var(--text-primary)]">{t.title}</span>
                        <Badge tone={t.status === 'completed' ? 'success' : t.status === 'running' ? 'accent' : 'danger'}>
                          {t.status === 'completed' ? tr('已完成', 'Done') : t.status === 'running' ? tr('处理中', 'Running') : tr('失败', 'Failed')}
                        </Badge>
                      </div>
                      {t.step_text && <div className="mt-0.5 text-[11px] text-[var(--text-muted)]">{t.step_text}</div>}
                    </div>
                    <div className="flex items-center gap-1.5">
                      {t.report_markdown && (
                        <>
                          <button
                            type="button"
                            onClick={() => copyToClipboard(t.report_markdown, tr('已复制内容', 'Copied'))}
                            className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] px-2.5 hover:border-[var(--accent)] cursor-pointer"
                          >
                            <Copy className="h-3 w-3" />
                            {tr('复制', 'Copy')}
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              void invokeAction('notebook_add_text_source', {
                                notebook_id: activeNb.id,
                                title: t.title,
                                content: t.report_markdown,
                                kind: 'note',
                              })
                            }
                            className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--accent-soft)] px-2.5 font-medium text-[var(--accent)] cursor-pointer"
                          >
                            <ClipboardCheck className="h-3 w-3" />
                            {tr('导入笔记本', 'Add to Notebook')}
                          </button>
                        </>
                      )}
                      {t.output_path && (
                        <button
                          type="button"
                          onClick={() => invokeAction('reveal_research_file', { path: t.output_path })}
                          className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] px-2.5 hover:border-[var(--accent)] cursor-pointer"
                        >
                          <FolderOpen className="h-3 w-3" />
                          {tr('定位', 'Reveal')}
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Source Preview Modal */}
      {previewSource && (
        <div
          onClick={() => setPreviewSource(null)}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4 backdrop-blur-[2px]"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="anim-dialog flex h-[min(76vh,640px)] w-[min(90vw,740px)] flex-col overflow-hidden rounded-2xl bg-[var(--bg-card)] shadow-[var(--shadow-float)]"
          >
            <div className="flex items-center justify-between border-b border-[var(--border)] px-5 py-3.5">
              <div className="min-w-0 pr-3">
                <div className="truncate text-sm font-semibold text-[var(--text-primary)]">{previewSource.title}</div>
                {previewSource.url && (
                  <div className="truncate font-mono text-[11px] text-[var(--text-muted)]">{previewSource.url}</div>
                )}
              </div>
              <button
                type="button"
                onClick={() => setPreviewSource(null)}
                className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-hover)] cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto p-5">
              {previewSource.error ? (
                <div className="rounded-xl bg-[var(--danger-soft)] px-4 py-3 text-xs text-[var(--danger)]">
                  {previewSource.error}
                </div>
              ) : (
                <pre className="whitespace-pre-wrap break-words font-sans text-xs leading-relaxed text-[var(--text-primary)] selectable">
                  {previewSource.content || tr('正在读取正文...', 'Loading content...')}
                </pre>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Modals */}
      <AddSourceModal
        open={addSourceOpen}
        notebookId={activeNb.id}
        state={state}
        onClose={() => setAddSourceOpen(false)}
        onNeedKey={() => {
          setAddSourceOpen(false)
          requireApiKey()
        }}
      />

      <NotebookStudioViewer
        notebookId={activeNb.id}
        output={viewingOutput}
        isEn={isEn}
        language={state.language}
        onClose={() => setViewingOutputId(null)}
      />
    </div>
  )
}
