import { createTr } from '../i18n'
import React, { useEffect, useId, useMemo, useRef, useState } from 'react'
import {
  ArrowLeft,
  ArrowLeftRight,
  ArrowRight,
  AudioLines,
  Check,
  CheckSquare,
  ChevronDown,
  ChevronRight,
  Clapperboard,
  Clock,
  Download,
  ExternalLink,
  Film,
  FolderKanban,
  FolderOpen,
  FolderPlus,
  Frame,
  Globe,
  Image as ImageIcon,
  Info,
  Layers,
  Maximize2,
  Mic,
  Minimize2,
  Music,
  PanelLeftClose,
  PanelLeftOpen,
  PanelTopClose,
  PanelTopOpen,
  Pencil,
  Play,
  Plus,
  Puzzle,
  RectangleHorizontal,
  RectangleVertical,
  RefreshCw,
  RotateCcw,
  Search,
  Settings,
  SlidersHorizontal,
  Sparkles,
  Square,
  Tag,
  Trash2,
  Upload,
  UserRound,
  Video,
  Volume2,
  X,
} from 'lucide-react'
import { invokeAction, pickLocalDirectory, uploadMediaFile } from '../api'
import { useAppDialog } from '../components/AppDialogProvider'
import { AssetPickerModal, type PickerContext } from '../components/AssetPickerModal'
import { GeminiVoicePickerModal } from '../components/GeminiVoicePickerModal'
import { CloneVoicePickerModal } from '../components/CloneVoicePickerModal'
import { Badge, Select, Stepper, ToggleSwitch } from '../components/UiPrimitives'
import type { AppState, GeminiTtsModel, LocalMediaItem, MediaCategory, SettingsTabId } from '../types'
import { computeCapabilities } from '../utils/capability'
import { useNativeWebEmbed } from '../utils/useNativeWebEmbed'

type StudioView = 'all' | 'video' | 'image' | 'audio' | 'character' | 'scene' | 'uploaded' | 'shared' | 'trash' | `col:${string}`
type GalleryTypeFilter = 'all' | 'image' | 'video' | 'audio'
type AudioSubTab = 'tts' | 'music' | 'sfx'

const VIDEO_DURATIONS = [
  { frames: 96, label: '4s' },
  { frames: 124, label: '5s' },
  { frames: 192, label: '8s' },
  { frames: 240, label: '10s' },
  { frames: 288, label: '12s' },
  { frames: 360, label: '15s' },
]

const MUSIC_DURATIONS = [15, 30, 60, 120, 180]
const SFX_DURATIONS = [5, 8, 10, 15, 30]

const QWEN_TTS_VOICES = [
  'Vivian',
  'Serena',
  'Uncle_Fu',
  'Dylan',
  'Eric',
  'Ryan',
  'Aiden',
  'Ono_Anna',
  'Sohee',
]

const QWEN_TTS_LANGUAGES = [
  { id: 'Auto', zh: '自动识别', en: 'Auto' },
  { id: 'Chinese', zh: '中文', en: 'Chinese' },
  { id: 'English', zh: '英文', en: 'English' },
  { id: 'Japanese', zh: '日文', en: 'Japanese' },
  { id: 'Korean', zh: '韩文', en: 'Korean' },
]

function classifyAudioSubTab(m: { id: string; name: string; repo_id: string }): AudioSubTab {
  const blob = `${m.id} ${m.name} ${m.repo_id}`.toLowerCase()
  if (
    blob.includes('tts') ||
    blob.includes('voice') ||
    blob.includes('cosyvoice') ||
    blob.includes('indextts') ||
    blob.includes('kokoro') ||
    blob.includes('bark') ||
    blob.includes('chatterbox')
  ) {
    return 'tts'
  }
  if (blob.includes('acestep') || blob.includes('ace-step') || blob.includes('music')) {
    return 'music'
  }
  return 'sfx'
}

function formatUsdCost(usd: number): string {
  if (!Number.isFinite(usd) || usd <= 0) return '$0.000'
  if (usd < 0.001) return '<$0.001'
  return `$${usd.toFixed(3)}`
}

function formatCountdownHms(totalSec: number): string {
  const s = Math.max(0, Math.floor(totalSec))
  const hh = String(Math.floor(s / 3600)).padStart(2, '0')
  const mm = String(Math.floor((s % 3600) / 60)).padStart(2, '0')
  const ss = String(s % 60).padStart(2, '0')
  return `${hh}:${mm}:${ss}`
}

function estimateGeminiTtsCost(
  text: string,
  instruct: string,
  model?: GeminiTtsModel,
): { estUsd: number; estSeconds: number } {
  const cleanText = (text || '').trim()
  if (!cleanText) return { estUsd: 0, estSeconds: 0 }
  const cjkChars = (cleanText.match(/[\u4e00-\u9fff]/g) || []).length
  const nonCjkText = cleanText.replace(/[\u4e00-\u9fff]/g, ' ').trim()
  const latinWords = nonCjkText ? nonCjkText.split(/\s+/).filter(Boolean).length : 0
  const estSeconds = Math.max(1, Math.round(cjkChars / 4 + latinWords / 2.5))
  const estInputTokens = Math.max(
    1,
    Math.round((cleanText.length + (instruct || '').trim().length) * 0.7),
  )
  const estOutputTokens = estSeconds * 25
  const inRate = Number(model?.input_usd_per_1m ?? 0.5)
  const outRate = Number(model?.audio_output_usd_per_1m ?? 9.0)
  const estUsd = (estInputTokens * inRate + estOutputTokens * outRate) / 1_000_000
  return { estUsd, estSeconds }
}

function CompactFrameSlot({
  label,
  imageDataUrl,
  onOpenPicker,
  onPickLocal,
  onClear,
  pickLocalTip,
}: {
  label: string
  imageDataUrl: string | null
  onOpenPicker: () => void
  onPickLocal: (dataUrl: string) => void
  onClear: () => void
  pickLocalTip: string
}) {
  const inputRef = useRef<HTMLInputElement>(null)

  const handleFile = (file: File | undefined) => {
    if (!file) return
    const reader = new FileReader()
    reader.onload = () => {
      if (typeof reader.result === 'string') onPickLocal(reader.result)
    }
    reader.readAsDataURL(file)
  }

  return (
    <div
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault()
        handleFile(e.dataTransfer.files?.[0])
      }}
      onClick={onOpenPicker}
      className="group relative flex h-12 w-26 shrink-0 cursor-pointer items-center justify-center overflow-hidden rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-subtle)]/70 transition-colors hover:border-[var(--accent)]"
    >
      <input
        ref={inputRef}
        type="file"
        accept="image/*"
        className="hidden"
        onChange={(e) => {
          handleFile(e.target.files?.[0])
          e.target.value = ''
        }}
      />
      {imageDataUrl ? (
        <>
          <img src={imageDataUrl} alt={label} className="h-full w-full object-cover" />
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation()
              onClear()
            }}
            className="absolute right-1 top-1 flex h-4 w-4 items-center justify-center rounded-full bg-black/70 text-white hover:bg-[var(--danger)] cursor-pointer"
          >
            <X className="h-2.5 w-2.5" />
          </button>
        </>
      ) : (
        <div className="flex w-full items-center justify-between gap-1 px-2 text-[11px] font-medium text-[var(--text-secondary)]">
          <span className="truncate">{label}</span>
          <button
            type="button"
            title={pickLocalTip}
            onClick={(e) => {
              e.stopPropagation()
              inputRef.current?.click()
            }}
            className="flex h-5 w-5 shrink-0 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--accent)] cursor-pointer"
          >
            <Upload className="h-3 w-3" />
          </button>
        </div>
      )}
    </div>
  )
}

export function MediaStudioPage({
  state,
  isActive = true,
  initialProjectId,
  singleProjectMode = false,
  nativeOverlayBlocked = false,
  chromeCollapsed = false,
  onToggleChromeCollapsed,
  onExpandPrompt,
  onOpenSettings,
}: {
  state: AppState
  isActive?: boolean
  initialProjectId?: string
  singleProjectMode?: boolean
  nativeOverlayBlocked?: boolean
  chromeCollapsed?: boolean
  onToggleChromeCollapsed?: (next: boolean) => void
  onExpandPrompt: () => void
  onOpenSettings?: (tab: SettingsTabId) => void
}) {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)
  const { showConfirm } = useAppDialog()

  const fallbackProjectId = initialProjectId || state.active_media_project_id || 'proj_default'
  const [openProjectIds, setOpenProjectIds] = useState<string[]>(() =>
    initialProjectId ? [initialProjectId] : [],
  )
  const [activeSubTab, setActiveSubTab] = useState<'lobby' | 'google_flow' | string>(() =>
    initialProjectId ? initialProjectId : 'lobby',
  )
  const [projectViewSignals, setProjectViewSignals] = useState<
    Record<string, { view: StudioView; seq: number }>
  >({})
  const viewSeqRef = useRef(0)

  const [lobbySearch, setLobbySearch] = useState('')
  const [lobbySort, setLobbySort] = useState<'recent' | 'name' | 'count'>('recent')
  const [projectDialog, setProjectDialog] = useState<{
    mode: 'create' | 'rename'
    projectId?: string
    name: string
    archiveDir: string
    error: string
  } | null>(null)

  const allProjects = useMemo(() => {
    const projectList = state.media_projects || []
    return projectList.length > 0
      ? projectList
      : [{ id: 'proj_default', name: tr('默认创作项目', 'Default Project'), created_ts: 0, updated_ts: 0 }]
  }, [state.media_projects, state.language])

  // If an open project tab was deleted externally, remove it cleanly without disturbing remaining tabs
  useEffect(() => {
    if (singleProjectMode) return
    const validIds = new Set(allProjects.map((p) => p.id))
    setOpenProjectIds((prev) => {
      const next = prev.filter((id) => validIds.has(id))
      return next.length === prev.length ? prev : next
    })
    setActiveSubTab((cur) => {
      if (cur === 'lobby' || cur === 'google_flow' || validIds.has(cur)) return cur
      return 'lobby'
    })
  }, [allProjects, singleProjectMode])

  useEffect(() => {
    if (activeSubTab !== 'google_flow' && chromeCollapsed) {
      onToggleChromeCollapsed?.(false)
    }
  }, [activeSubTab, chromeCollapsed, onToggleChromeCollapsed])

  const activeProjectId = state.active_media_project_id || 'proj_default'
  const activeProject =
    allProjects.find((p) => p.id === activeProjectId) || allProjects[0]

  const sharedItems = useMemo(
    () => state.local_media_items.filter((it) => it.project_id === 'shared'),
    [state.local_media_items],
  )

  const projectCards = useMemo(() => {
    const q = lobbySearch.trim().toLowerCase()
    const enriched = allProjects.map((proj) => {
      const pItems = state.local_media_items.filter(
        (it) => (it.project_id || 'proj_default') === proj.id,
      )
      const latestItem = pItems[0] || null
      const latestTs = Math.max(proj.updated_ts || 0, proj.created_ts || 0, latestItem?.created_ts || 0)
      return {
        ...proj,
        count: pItems.length,
        videoCount: pItems.filter((it) => !it.is_image && !it.is_audio).length,
        imageCount: pItems.filter((it) => it.is_image).length,
        audioCount: pItems.filter((it) => Boolean(it.is_audio)).length,
        coverItem: latestItem,
        latestTs,
      }
    })

    const filtered = q ? enriched.filter((p) => p.name.toLowerCase().includes(q)) : enriched
    return [...filtered].sort((a, b) => {
      if (lobbySort === 'name') return a.name.localeCompare(b.name)
      if (lobbySort === 'count') return b.count - a.count
      return b.latestTs - a.latestTs
    })
  }, [allProjects, state.local_media_items, lobbySearch, lobbySort])

  const enterProjectWorkspace = (projectId: string, initialView?: StudioView) => {
    setOpenProjectIds((prev) => (prev.includes(projectId) ? prev : [...prev, projectId]))
    if (initialView) {
      viewSeqRef.current += 1
      const nextSig = { view: initialView, seq: viewSeqRef.current }
      setProjectViewSignals((prev) => ({ ...prev, [projectId]: nextSig }))
    }
    setActiveSubTab(projectId)
    void invokeAction('select_media_project', { project_id: projectId })
  }

  const closeProjectTab = (projectId: string) => {
    const idx = openProjectIds.indexOf(projectId)
    const next = openProjectIds.filter((id) => id !== projectId)
    setOpenProjectIds(next)
    if (activeSubTab === projectId) {
      const nextTarget = next[Math.max(0, idx - 1)] || 'lobby'
      setActiveSubTab(nextTarget)
      if (nextTarget !== 'lobby') {
        void invokeAction('select_media_project', { project_id: nextTarget })
      }
    }
  }

  const popOutProject = (projectId: string) => {
    void invokeAction('open_workspace_window', { page: 'media_studio', project_id: projectId })
  }

  const submitProjectDialog = async () => {
    if (!projectDialog) return
    const name = projectDialog.name.trim()
    if (!name) {
      setProjectDialog({ ...projectDialog, error: tr('项目名称不能为空', 'Project name required') })
      return
    }
    if (projectDialog.mode === 'create') {
      const resp = await invokeAction<{ ok?: boolean; message?: string; project?: { id: string } }>(
        'create_media_project',
        { name },
      )
      if (resp && resp.ok === false) {
        setProjectDialog({ ...projectDialog, error: resp.message || tr('创建失败', 'Create failed') })
        return
      }
      const createdPid = resp?.project?.id || state.active_media_project_id || 'proj_default'
      if (projectDialog.archiveDir.trim()) {
        await invokeAction('set_media_project_archive_dir', {
          project_id: createdPid,
          archive_dir: projectDialog.archiveDir.trim(),
        })
      }
      setProjectDialog(null)
      enterProjectWorkspace(createdPid, 'all')
      return
    }
    if (projectDialog.projectId) {
      const resp = await invokeAction<{ ok?: boolean; message?: string }>('rename_media_project', {
        project_id: projectDialog.projectId,
        new_name: name,
      })
      if (resp && resp.ok === false) {
        setProjectDialog({ ...projectDialog, error: resp.message || tr('重命名失败', 'Rename failed') })
        return
      }
      const dirResp = await invokeAction<{ ok?: boolean; message?: string }>('set_media_project_archive_dir', {
        project_id: projectDialog.projectId,
        archive_dir: projectDialog.archiveDir.trim(),
      })
      if (dirResp && dirResp.ok === false) {
        setProjectDialog({ ...projectDialog, error: dirResp.message || tr('归档目录无效', 'Invalid archive folder') })
        return
      }
    }
    setProjectDialog(null)
  }

  const projectDialogModal = projectDialog ? (
    <div
      onClick={() => setProjectDialog(null)}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-[2px]"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="anim-dialog flex w-full max-w-md flex-col gap-3 rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] p-4 shadow-2xl"
      >
        <div className="flex items-center justify-between">
          <span className="text-sm font-bold text-[var(--text-primary)]">
            {projectDialog.mode === 'create'
              ? tr('新建创作项目', 'Create New Project')
              : tr('重命名项目', 'Rename Project')}
          </span>
          <button
            type="button"
            onClick={() => setProjectDialog(null)}
            className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <input
          type="text"
          autoFocus
          value={projectDialog.name}
          onChange={(e) => setProjectDialog({ ...projectDialog, name: e.target.value, error: '' })}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              submitProjectDialog()
            }
          }}
          placeholder={tr('输入项目名称（例如：校园青春短剧 EP01）', 'Enter project name...')}
          className="h-9 rounded-xl border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
        />
        <div className="flex flex-col gap-1">
          <label className="text-[11px] font-medium text-[var(--text-secondary)]">
            {tr('归档目录（可选，留空跟随默认）', 'Archive Folder (optional)')}
          </label>
          <div className="flex items-center gap-1.5">
            <input
              type="text"
              value={projectDialog.archiveDir}
              onChange={(e) => setProjectDialog({ ...projectDialog, archiveDir: e.target.value, error: '' })}
              placeholder={tr('例如：D:\\Projects\\Demo\\clips', 'e.g. D:\\Projects\\Demo\\clips')}
              className="h-8 min-w-0 flex-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 font-mono text-[11px] text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
            />
            <button
              type="button"
              onClick={async () => {
                const picked = await pickLocalDirectory()
                if (picked) {
                  setProjectDialog((prev) => (prev ? { ...prev, archiveDir: picked, error: '' } : prev))
                }
              }}
              className="inline-flex h-8 shrink-0 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-[11px] font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
            >
              <FolderOpen className="h-3 w-3" />
              {tr('选取…', 'Choose…')}
            </button>
            {projectDialog.archiveDir && (
              <button
                type="button"
                title={tr('清空（恢复默认）', 'Clear')}
                onClick={() => setProjectDialog({ ...projectDialog, archiveDir: '', error: '' })}
                className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[var(--border)] text-[var(--text-muted)] hover:border-[var(--accent)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <X className="h-3 w-3" />
              </button>
            )}
          </div>
        </div>
        {projectDialog.error && <div className="text-xs text-[var(--danger)]">{projectDialog.error}</div>}
        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={() => setProjectDialog(null)}
            className="h-8 rounded-lg border border-[var(--border)] px-3 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            {tr('取消', 'Cancel')}
          </button>
          <button
            type="button"
            onClick={submitProjectDialog}
            className="h-8 rounded-lg bg-[var(--accent)] px-4 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
          >
            {projectDialog.mode === 'create' ? tr('创建并进入', 'Create & Open') : tr('保存', 'Save')}
          </button>
        </div>
      </div>
    </div>
  ) : null

  if (singleProjectMode) {
    return (
      <div className="flex h-full w-full min-h-0 flex-col overflow-hidden bg-[var(--bg-card)]">
        <MediaProjectWorkspace
          key={fallbackProjectId}
          state={state}
          projectId={fallbackProjectId}
          isActive={isActive}
          singleProjectMode={true}
          onOpenRenameProject={(pid, name) => {
            const p = allProjects.find((x) => x.id === pid)
            setProjectDialog({ mode: 'rename', projectId: pid, name, archiveDir: p?.archive_dir || '', error: '' })
          }}
          onExpandPrompt={onExpandPrompt}
          onOpenSettings={onOpenSettings}
        />
        {projectDialogModal}
      </div>
    )
  }

  return (
    <div className="flex h-full w-full min-h-0 flex-col overflow-hidden bg-[var(--bg-app)]">
      {/* Secondary Multi-Project Tab Strip */}
      {!(chromeCollapsed && activeSubTab === 'google_flow') && (
        <div className="flex h-8 shrink-0 items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--bg-subrail)]/55 px-3">
        <div className="flex min-w-0 flex-1 items-center gap-1 overflow-x-auto py-0.5">
          <button
            type="button"
            onClick={() => setActiveSubTab('lobby')}
            className={`inline-flex h-6 shrink-0 items-center gap-1.5 rounded-md px-2.5 text-[11.5px] transition-all cursor-pointer ${
              activeSubTab === 'lobby'
                ? 'bg-[var(--bg-card)] font-semibold text-[var(--text-primary)] shadow-[var(--shadow-card)]'
                : 'font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
            }`}
          >
            <FolderKanban className={`h-3.5 w-3.5 ${activeSubTab === 'lobby' ? 'text-[var(--accent)]' : 'text-[var(--text-muted)]'}`} />
            <span>{tr('全部项目', 'All Projects')}</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveSubTab('google_flow')}
            className={`inline-flex h-6 shrink-0 items-center gap-1.5 rounded-md px-2.5 text-[11.5px] transition-all cursor-pointer ${
              activeSubTab === 'google_flow'
                ? 'bg-[var(--bg-card)] font-semibold text-[var(--text-primary)] shadow-[var(--shadow-card)]'
                : 'font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
            }`}
          >
            <Globe className={`h-3.5 w-3.5 ${activeSubTab === 'google_flow' ? 'text-[var(--accent)]' : 'text-[var(--text-muted)]'}`} />
            <span>Google Flow</span>
            {(state.flow_archive_status?.active_count || 0) > 0 && (
              <span className="h-1.5 w-1.5 rounded-full bg-[var(--accent)] animate-pulse" />
            )}
          </button>

          {openProjectIds.map((pid) => {
            const proj = allProjects.find((p) => p.id === pid)
            const label = proj?.name || pid
            const isTabActive = activeSubTab === pid
            return (
              <div
                key={pid}
                onClick={() => {
                  setActiveSubTab(pid)
                  void invokeAction('select_media_project', { project_id: pid })
                }}
                role="tab"
                aria-selected={isTabActive}
                className={`group flex h-6 max-w-[200px] shrink-0 items-center gap-1.5 rounded-md px-2 text-[11.5px] transition-all cursor-pointer ${
                  isTabActive
                    ? 'bg-[var(--bg-card)] font-semibold text-[var(--text-primary)] shadow-[var(--shadow-card)]'
                    : 'font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                }`}
              >
                <Film className={`h-3 w-3 shrink-0 ${isTabActive ? 'text-[var(--accent)]' : 'text-[var(--text-muted)]'}`} />
                <span className="truncate">{label}</span>
                <button
                  type="button"
                  title={tr('在独立窗口中打开此项目', 'Pop out project window')}
                  onClick={(e) => {
                    e.stopPropagation()
                    popOutProject(pid)
                  }}
                  className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded text-[var(--text-muted)] opacity-0 transition-opacity hover:bg-[var(--seg-bg)] hover:text-[var(--text-primary)] group-hover:opacity-100 cursor-pointer"
                >
                  <ExternalLink className="h-2.5 w-2.5" />
                </button>
                <button
                  type="button"
                  title={tr('关闭项目页签', 'Close project tab')}
                  onClick={(e) => {
                    e.stopPropagation()
                    closeProjectTab(pid)
                  }}
                  className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded text-[var(--text-muted)] opacity-60 transition-opacity hover:bg-[var(--seg-bg)] hover:text-[var(--text-primary)] group-hover:opacity-100 cursor-pointer"
                >
                  <X className="h-2.5 w-2.5" />
                </button>
              </div>
            )
          })}
        </div>

        <button
          type="button"
          onClick={() => setProjectDialog({ mode: 'create', name: '', archiveDir: '', error: '' })}
          className="inline-flex h-6 shrink-0 items-center gap-1 rounded-md px-2 text-[11px] font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <Plus className="h-3 w-3" />
          <span>{tr('新建项目', 'New Project')}</span>
        </button>
      </div>
      )}

      {/* Lobby View (Kept Alive when hidden) */}
      <div className={activeSubTab === 'lobby' ? 'flex min-h-0 flex-1 flex-col overflow-hidden' : 'hidden'}>
        <header className="glass-topbar flex h-[52px] shrink-0 items-center justify-between gap-3 px-6">
          <div className="flex items-center gap-3">
            <div className="flex items-center gap-2">
              <Film className="h-4 w-4 text-[var(--accent)]" />
              <h1 className="text-[14.5px] font-semibold tracking-tight text-[var(--text-primary)]">
                {tr('媒体创作', 'Media Studio')}
              </h1>
            </div>
            <span className="text-xs text-[var(--text-muted)]">·</span>
            <span className="font-kpi-num text-xs font-medium text-[var(--text-secondary)]">
              {tr(`${projectCards.length} 个项目`, `${projectCards.length} projects`)}
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => enterProjectWorkspace(activeProjectId, 'all')}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
            >
              <Film className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
              <span>{tr(`进入「${activeProject.name}」`, `Open "${activeProject.name}"`)}</span>
            </button>
            <button
              type="button"
              onClick={() => setProjectDialog({ mode: 'create', name: '', archiveDir: '', error: '' })}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>{tr('新建项目', 'New Project')}</span>
            </button>
          </div>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
          <div className="mx-auto flex w-full max-w-[1320px] flex-col gap-5">
            {/* Search, Sort & Shared Library Bar */}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <FolderKanban className="h-4 w-4 text-[var(--accent)]" />
                <span className="text-sm font-semibold text-[var(--text-primary)]">
                  {tr('项目空间', 'Workspaces')}
                </span>
                <button
                  type="button"
                  onClick={() => enterProjectWorkspace(activeProjectId, 'shared')}
                  className="inline-flex h-7 items-center gap-1.5 rounded-full bg-[var(--bg-card)] px-3 text-[11.5px] font-medium text-[var(--text-secondary)] shadow-[var(--shadow-card)] hover:text-[var(--accent)] cursor-pointer"
                >
                  <Globe className="h-3 w-3 text-[var(--accent)]" />
                  <span className="font-kpi-num">
                    {tr(`跨项目公共库 (${sharedItems.length})`, `Shared Library (${sharedItems.length})`)}
                  </span>
                </button>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <div className="relative">
                  <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--text-muted)]" />
                  <input
                    type="text"
                    value={lobbySearch}
                    onChange={(e) => setLobbySearch(e.target.value)}
                    placeholder={tr('搜索项目名称...', 'Search projects...')}
                    className="h-8 w-48 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] pl-8 pr-3 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
                  />
                </div>

                <div className="inline-flex items-center gap-0.5 rounded-lg bg-[var(--seg-bg)] p-0.5 text-[11.5px]">
                  {(
                    [
                      ['recent', tr('最近更新', 'Recent')],
                      ['name', tr('按名称', 'Name')],
                      ['count', tr('素材数', 'Count')],
                    ] as const
                  ).map(([sid, slabel]) => (
                    <button
                      key={sid}
                      type="button"
                      onClick={() => setLobbySort(sid)}
                      className={`rounded-md px-2.5 py-1 cursor-pointer ${
                        lobbySort === sid
                          ? 'bg-[var(--seg-active)] font-semibold text-[var(--text-primary)] shadow-[var(--seg-shadow)]'
                          : 'text-[var(--text-secondary)]'
                      }`}
                    >
                      {slabel}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* Project Cards Grid */}
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
              {projectCards.map((proj) => {
                const isActiveProj = proj.id === activeProjectId
                const coverItem = proj.coverItem
                const coverUrl = coverItem?.url || ''
                return (
                  <div
                    key={proj.id}
                    onClick={() => enterProjectWorkspace(proj.id, 'all')}
                    className={`group relative flex min-h-[210px] flex-col overflow-hidden rounded-2xl bg-[var(--bg-card)] shadow-[var(--shadow-card)] transition-all hover:-translate-y-0.5 hover:ring-1 hover:ring-[var(--accent)]/60 cursor-pointer ${
                      isActiveProj ? 'ring-2 ring-[var(--accent)]/60' : ''
                    }`}
                  >
                    {/* Cover */}
                    <div className="relative h-32 w-full overflow-hidden bg-[var(--bg-subtle)]">
                      {coverItem && coverUrl ? (
                        coverItem.is_image ? (
                          <img
                            src={coverUrl}
                            alt={proj.name}
                            className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-105"
                          />
                        ) : coverItem.is_audio ? (
                          <div className="flex h-full w-full flex-col items-center justify-center gap-1.5 bg-[var(--bg-subtle)] text-[var(--accent)]">
                            <Music className="h-7 w-7" />
                            <span className="max-w-[80%] truncate text-[11px] font-medium text-[var(--text-secondary)]">
                              {coverItem.filename}
                            </span>
                          </div>
                        ) : (
                          <video
                            src={coverUrl}
                            muted
                            preload="metadata"
                            className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-105"
                          />
                        )
                      ) : (
                        <div className="flex h-full w-full flex-col items-center justify-center gap-1.5 bg-[var(--bg-subtle)] text-[var(--text-muted)]">
                          <Film className="h-6 w-6 opacity-50" />
                          <span className="text-[11px]">{tr('暂无内容', 'Empty')}</span>
                        </div>
                      )}

                      {/* Top badges */}
                      <div className="absolute left-2.5 top-2.5 flex items-center gap-1.5">
                        {isActiveProj && (
                          <span className="rounded-md bg-[var(--accent)] px-2 py-0.5 text-[10px] font-semibold text-white shadow-xs">
                            {tr('当前项目', 'Active')}
                          </span>
                        )}
                      </div>

                      {/* Hover actions */}
                      <div
                        onClick={(e) => e.stopPropagation()}
                        className="absolute right-2 top-2 flex items-center gap-1 opacity-0 transition-opacity group-hover:opacity-100"
                      >
                        <button
                          type="button"
                          title={tr('在独立窗口打开此项目', 'Open in standalone window')}
                          onClick={() => popOutProject(proj.id)}
                          className="flex h-7 w-7 items-center justify-center rounded-lg bg-black/65 text-white hover:bg-[var(--accent)] cursor-pointer"
                        >
                          <ExternalLink className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          title={tr('重命名项目', 'Rename Project')}
                          onClick={() =>
                            setProjectDialog({
                              mode: 'rename',
                              projectId: proj.id,
                              name: proj.name,
                              archiveDir: proj.archive_dir || '',
                              error: '',
                            })
                          }
                          className="flex h-7 w-7 items-center justify-center rounded-lg bg-black/65 text-white hover:bg-[var(--accent)] cursor-pointer"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        {proj.id !== 'proj_default' && (
                          <button
                            type="button"
                            title={tr('删除项目（素材将自动转回默认项目）', 'Delete project (media moves to default)')}
                            onClick={async () => {
                              const ok = await showConfirm({
                                tone: 'danger',
                                title: tr('删除项目', 'Delete Project'),
                                message: tr(
                                  `确认删除项目「${proj.name}」？其中的媒体文件不会删除，将归入「默认创作项目」。`,
                                  `Delete "${proj.name}"? Media files stay safe and move to Default Project.`,
                                ),
                                confirmLabel: tr('删除', 'Delete'),
                              })
                              if (ok) {
                                await invokeAction('delete_media_project', { project_id: proj.id })
                              }
                            }}
                            className="flex h-7 w-7 items-center justify-center rounded-lg bg-black/65 text-red-300 hover:bg-[var(--danger)] hover:text-white cursor-pointer"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </div>
                    </div>

                    {/* Card Footer */}
                    <div className="flex flex-1 flex-col justify-between p-3.5">
                      <div>
                        <div className="flex items-center gap-1.5">
                          <span className="truncate text-sm font-semibold text-[var(--text-primary)]">{proj.name}</span>
                          {proj.archive_dir && (
                            <span title={proj.archive_dir} className="shrink-0 text-[var(--accent)]">
                              <FolderOpen className="h-3.5 w-3.5" />
                            </span>
                          )}
                        </div>
                        <div className="font-kpi-num mt-1 flex items-center gap-2 text-[11px] text-[var(--text-secondary)]">
                          <span>{tr(`${proj.videoCount} 视频`, `${proj.videoCount} video`)}</span>
                          <span>·</span>
                          <span>{tr(`${proj.imageCount} 图片`, `${proj.imageCount} image`)}</span>
                          {proj.audioCount > 0 && (
                            <>
                              <span>·</span>
                              <span>{tr(`${proj.audioCount} 音频`, `${proj.audioCount} audio`)}</span>
                            </>
                          )}
                        </div>
                      </div>
                      <div className="font-kpi-num mt-2 flex items-center justify-between text-[10.5px] text-[var(--text-muted)]">
                        <span className="inline-flex items-center gap-1">
                          <Clock className="h-3 w-3" />
                          {proj.latestTs > 0
                            ? new Date(proj.latestTs * 1000).toLocaleDateString()
                            : tr('刚刚创建', 'New')}
                        </span>
                        <span className="font-semibold text-[var(--accent)] group-hover:underline">
                          {tr('进入工作台 →', 'Open →')}
                        </span>
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        </div>
      </div>

      {/* Embedded Google Flow Workspace */}
      <div className={activeSubTab === 'google_flow' ? 'flex min-h-0 flex-1 flex-col overflow-hidden' : 'hidden'}>
        <GoogleFlowWorkspace
          state={state}
          isActive={isActive && activeSubTab === 'google_flow'}
          nativeOverlayBlocked={nativeOverlayBlocked || Boolean(projectDialog)}
          chromeCollapsed={Boolean(chromeCollapsed)}
          onToggleChromeCollapsed={onToggleChromeCollapsed}
          allProjects={allProjects}
          activeProjectId={activeProjectId}
          onJumpToProject={(pid) => enterProjectWorkspace(pid, 'video')}
          onOpenSettings={onOpenSettings}
        />
      </div>

      {/* Keep-Alive Opened Project Workspaces */}
      {openProjectIds.map((pid) => (
        <div
          key={pid}
          className={activeSubTab === pid ? 'flex min-h-0 flex-1 overflow-hidden' : 'hidden'}
        >
          <MediaProjectWorkspace
            state={state}
            projectId={pid}
            isActive={isActive && activeSubTab === pid}
            singleProjectMode={false}
            requestedView={projectViewSignals[pid]}
            onBackToLobby={() => setActiveSubTab('lobby')}
            onOpenRenameProject={(targetPid, name) => {
              const p = allProjects.find((x) => x.id === targetPid)
              setProjectDialog({
                mode: 'rename',
                projectId: targetPid,
                name,
                archiveDir: p?.archive_dir || '',
                error: '',
              })
            }}
            onPopOutProject={popOutProject}
            onExpandPrompt={onExpandPrompt}
            onOpenSettings={onOpenSettings}
          />
        </div>
      ))}

      {projectDialogModal}
    </div>
  )
}

function compactDirLabel(fullPath: string): string {
  const clean = (fullPath || '').replace(/[\\/]+$/, '')
  if (!clean) return ''
  const parts = clean.split(/[\\/]/).filter(Boolean)
  if (parts.length <= 2) return clean
  return `…\\${parts[parts.length - 2]}\\${parts[parts.length - 1]}`
}

function GoogleFlowWorkspace({
  state,
  isActive,
  nativeOverlayBlocked,
  chromeCollapsed,
  onToggleChromeCollapsed,
  allProjects,
  activeProjectId,
  onJumpToProject,
  onOpenSettings,
}: {
  state: AppState
  isActive: boolean
  nativeOverlayBlocked: boolean
  chromeCollapsed: boolean
  onToggleChromeCollapsed?: (next: boolean) => void
  allProjects: Array<{ id: string; name: string; archive_dir?: string }>
  activeProjectId: string
  onJumpToProject: (projectId: string) => void
  onOpenSettings?: (tab: SettingsTabId) => void
}) {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)
  const { showAlert } = useAppDialog()
  const [queueOpen, setQueueOpen] = useState(false)

  const currentProject = allProjects.find((p) => p.id === activeProjectId) || allProjects[0]
  const hasProjectCustomDir = Boolean(currentProject?.archive_dir)
  const effectiveDir = state.effective_flow_archive_dir || state.flow_archive_dir || state.local_media_dir
  const archiveStatus = state.flow_archive_status || {
    active_downloads: [],
    recent_archived: [],
    recent_detected: [],
    total_archived_count: 0,
    active_count: 0,
  }
  const activeDownloads = archiveStatus.active_downloads || []
  const recentArchived = archiveStatus.recent_archived || []
  const recentDetected = archiveStatus.recent_detected || []
  const topDownload = activeDownloads[0] || null
  const autoCaptureOn = state.flow_auto_capture_video !== false

  const shouldShowFlowEmbed = isActive && !nativeOverlayBlocked
  const { hostRef: flowHostRef, syncRect: syncFlowRect } = useNativeWebEmbed({
    actionName: 'embedded_flow_sync',
    supported: Boolean(state.embedded_flow_supported),
    visible: shouldShowFlowEmbed,
  })

  const handleBindProjectDir = async () => {
    const picked = await pickLocalDirectory()
    if (!picked) return
    const res = await invokeAction<{ ok?: boolean; message?: string }>('set_media_project_archive_dir', {
      project_id: activeProjectId,
      archive_dir: picked,
    })
    if (res && res.ok === false) {
      void showAlert({
        tone: 'error',
        title: tr('目录无效', 'Invalid Folder'),
        message: res.message || tr('绑定归档目录失败', 'Failed to link archive folder'),
      })
    }
  }

  const handleResetProjectDir = async () => {
    await invokeAction('set_media_project_archive_dir', {
      project_id: activeProjectId,
      archive_dir: '',
    })
  }

  const queueButtonLabel = topDownload
    ? topDownload.phase === 'probing'
      ? tr('连接中…', 'Connecting…')
      : `${Math.round(topDownload.progress_pct)}% · ${topDownload.speed_mbps.toFixed(1)} MB/s`
    : archiveStatus.total_archived_count > 0
      ? tr(`队列 (${archiveStatus.total_archived_count})`, `Queue (${archiveStatus.total_archived_count})`)
      : tr('队列', 'Queue')

  const autoDownloadCheckbox = (
    <label
      title={tr('开启后，Flow 新生成的视频会自动下载到当前项目目录', 'Auto-download new Flow videos to the active project folder')}
      className={`inline-flex shrink-0 cursor-pointer items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-2 text-[var(--text-primary)] select-none hover:border-[var(--accent)] ${
        chromeCollapsed ? 'h-[22px] text-[11px]' : 'h-7 text-xs font-medium'
      }`}
    >
      <input
        type="checkbox"
        checked={autoCaptureOn}
        onChange={(e) => void invokeAction('set_flow_settings', { auto_capture_video: e.target.checked })}
        className="h-3.5 w-3.5 accent-[var(--accent)] cursor-pointer"
      />
      <span className="whitespace-nowrap">{tr('自动下载', 'Auto-download')}</span>
    </label>
  )

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      {/* Toolbar: 40px normal / 28px focus strip when chromeCollapsed */}
      {chromeCollapsed ? (
        <header className="flex h-7 shrink-0 items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--bg-rail)]/80 px-2.5">
          <div className="flex min-w-0 items-center gap-1.5">
            <Select
              value={activeProjectId}
              onChange={(pid) => void invokeAction('select_media_project', { project_id: String(pid) })}
              options={allProjects.map((p) => ({ value: p.id, label: p.name }))}
              className="h-[22px] min-w-[110px] max-w-[160px] text-[11px]"
            />
            <button
              type="button"
              onClick={handleBindProjectDir}
              title={tr(
                `按当前选中项目独立保存，点击可绑定专属目录\n当前：${effectiveDir}${hasProjectCustomDir ? '' : '（默认）'}`,
                `Saved per project. Click to bind folder.\nCurrent: ${effectiveDir}`,
              )}
              className="inline-flex h-[22px] max-w-[200px] items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--bg-card)] px-2 text-[10.5px] font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
            >
              <FolderOpen className={`h-3 w-3 shrink-0 ${hasProjectCustomDir ? 'text-[var(--accent)]' : 'text-[var(--text-secondary)]'}`} />
              <span className="truncate font-mono">{compactDirLabel(effectiveDir)}</span>
              {!hasProjectCustomDir && (
                <span className="shrink-0 text-[10px] text-[var(--text-muted)]">{tr('默认', 'Def')}</span>
              )}
            </button>
            {autoDownloadCheckbox}
          </div>

          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={() => setQueueOpen((v) => !v)}
              className={`inline-flex h-[22px] items-center gap-1 rounded-md border px-2 text-[11px] font-medium transition-colors cursor-pointer ${
                queueOpen || topDownload
                  ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                  : 'border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-primary)] hover:border-[var(--accent)]'
              }`}
            >
              <Download className="h-3 w-3 shrink-0" />
              <span className="font-kpi-num whitespace-nowrap">{queueButtonLabel}</span>
            </button>
            <button
              type="button"
              onClick={() => onToggleChromeCollapsed?.(false)}
              title={tr('展开顶栏', 'Expand Top Bars')}
              className="inline-flex h-[22px] items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--bg-card)] px-2 text-[11px] font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
            >
              <PanelTopOpen className="h-3 w-3" />
              <span>{tr('展开顶栏', 'Expand')}</span>
            </button>
          </div>
        </header>
      ) : (
        <header className="glass-topbar flex h-10 shrink-0 items-center justify-between gap-2 px-3">
          <div className="flex min-w-0 items-center gap-2">
            <div className="flex shrink-0 items-center gap-1.5">
              <span className="hidden text-[11px] font-medium text-[var(--text-secondary)] sm:inline">
                {tr('项目', 'Project')}
              </span>
              <Select
                value={activeProjectId}
                onChange={(pid) => void invokeAction('select_media_project', { project_id: String(pid) })}
                options={allProjects.map((p) => ({ value: p.id, label: p.name }))}
                className="h-7 min-w-[128px] max-w-[180px]"
              />
            </div>

            <div className="flex min-w-0 items-center gap-1">
              <button
                type="button"
                onClick={handleBindProjectDir}
                title={tr(
                  `按当前选中项目独立保存，点击可绑定专属目录\n当前：${effectiveDir}${hasProjectCustomDir ? '' : '（默认）'}`,
                  `Saved per project. Click to bind folder.\nCurrent: ${effectiveDir}`,
                )}
                className="inline-flex h-7 max-w-[240px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-2 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
              >
                <FolderOpen className={`h-3.5 w-3.5 shrink-0 ${hasProjectCustomDir ? 'text-[var(--accent)]' : 'text-[var(--text-secondary)]'}`} />
                <span className="truncate font-mono text-[11px]">{compactDirLabel(effectiveDir)}</span>
                {!hasProjectCustomDir && (
                  <span className="shrink-0 rounded bg-[var(--bg-subtle)] px-1 py-0 text-[10px] text-[var(--text-muted)]">
                    {tr('默认', 'Default')}
                  </span>
                )}
              </button>
              <button
                type="button"
                onClick={() => invokeAction('open_flow_archive_dir', { project_id: activeProjectId })}
                title={tr('打开当前项目归档目录', 'Open Project Archive Folder')}
                className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <ExternalLink className="h-3.5 w-3.5" />
              </button>
              {hasProjectCustomDir && (
                <button
                  type="button"
                  onClick={handleResetProjectDir}
                  title={tr('恢复跟随默认目录', 'Reset to Default Folder')}
                  className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-1.5">
            {autoDownloadCheckbox}

            <button
              type="button"
              onClick={() => setQueueOpen((v) => !v)}
              title={tr('展开/收起下载队列', 'Toggle Download Queue')}
              className={`inline-flex h-7 items-center gap-1.5 rounded-lg border px-2 text-xs font-medium transition-colors cursor-pointer ${
                queueOpen || topDownload
                  ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                  : 'border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-primary)] hover:border-[var(--accent)]'
              }`}
            >
              <Download className="h-3.5 w-3.5 shrink-0" />
              <span className="font-kpi-num whitespace-nowrap">{queueButtonLabel}</span>
            </button>

            {state.embedded_flow_supported && (
              <button
                type="button"
                onClick={() => syncFlowRect('reload')}
                title={tr('刷新页面', 'Reload')}
                className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <RefreshCw className="h-3.5 w-3.5" />
              </button>
            )}
            <button
              type="button"
              onClick={() => onOpenSettings?.('storage')}
              title={tr('存储与下载设置', 'Flow Storage Settings')}
              className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              <Settings className="h-3.5 w-3.5" />
            </button>
            {onToggleChromeCollapsed && (
              <button
                type="button"
                onClick={() => onToggleChromeCollapsed(true)}
                title={tr('收起顶栏，放大工作区', 'Collapse top bars for more space')}
                className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--bg-card)] text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <PanelTopClose className="h-3.5 w-3.5" />
              </button>
            )}
            <button
              type="button"
              onClick={() => invokeAction('open_flow_window', { url: 'https://flow.google.com/' })}
              title={tr('独立窗口打开', 'Open in Standalone Window')}
              className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--accent)] px-2.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
            >
              <ExternalLink className="h-3.5 w-3.5" />
              <span className="hidden md:inline">{tr('独立窗口', 'Popout')}</span>
            </button>
          </div>
        </header>
      )}

      {/* Main Split Area: Embedded Flow + Optional Collapsible Queue Panel */}
      <div className="flex min-h-0 flex-1 overflow-hidden">
        <div
          ref={flowHostRef}
          data-testid="google-flow-embed-host"
          className="relative flex min-w-0 flex-1 items-center justify-center overflow-hidden bg-[var(--bg-app)]"
        >
          {state.embedded_flow_supported ? (
            <div className="flex flex-col items-center gap-2 text-center text-xs text-[var(--text-muted)]">
              <div className="h-5 w-5 animate-spin rounded-full border-2 border-[var(--accent)] border-t-transparent" />
              <span>{tr('正在加载 Google Flow...', 'Loading Google Flow...')}</span>
            </div>
          ) : (
            <div className="flex max-w-md flex-col items-center gap-3 rounded-2xl bg-[var(--bg-card)] p-6 text-center shadow-[var(--shadow-card)]">
              <Globe className="h-7 w-7 text-[var(--accent)]" />
              <div className="text-[14px] font-semibold text-[var(--text-primary)]">Google Flow</div>
              <div className="flex items-center gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => invokeAction('open_flow_window', { url: 'https://flow.google.com/' })}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[var(--accent)] px-3.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  {tr('打开 Google Flow', 'Open Google Flow')}
                </button>
                <button
                  type="button"
                  onClick={() => invokeAction('open_url', { url: 'https://flow.google.com/' })}
                  className="inline-flex h-8 items-center rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
                >
                  {tr('系统浏览器', 'Browser')}
                </button>
              </div>
            </div>
          )}
        </div>

        {queueOpen && (
          <aside className="anim-slide-right flex w-[280px] shrink-0 flex-col border-l border-[var(--border)] bg-[var(--bg-card)]">
            <div className="flex h-10 shrink-0 items-center justify-between border-b border-[var(--border)] px-3.5">
              <span className="text-xs font-semibold text-[var(--text-primary)]">
                {tr('下载队列', 'Download Queue')}
              </span>
              <button
                type="button"
                onClick={() => setQueueOpen(false)}
                className="rounded-md p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>

            <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-3">
              {/* Active Downloads */}
              <div className="flex flex-col gap-2">
                <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
                  {tr(`正在下载 (${activeDownloads.length})`, `Downloading (${activeDownloads.length})`)}
                </div>
                {activeDownloads.length === 0 ? (
                  <div className="text-[11px] text-[var(--text-muted)]">{tr('暂无活动下载', 'No active downloads')}</div>
                ) : (
                  activeDownloads.map((dl) => (
                    <div
                      key={dl.id}
                      className="flex flex-col gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)]/50 p-2.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="truncate text-[11.5px] font-medium text-[var(--text-primary)]" title={dl.filename}>
                          {dl.filename}
                        </div>
                        <button
                          type="button"
                          onClick={() => void invokeAction('flow_cancel_download', { task_id: dl.id })}
                          className="shrink-0 rounded px-1.5 py-0.5 text-[10px] font-medium text-[var(--danger)] hover:bg-[var(--danger-soft)] cursor-pointer"
                        >
                          {tr('取消', 'Cancel')}
                        </button>
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--seg-bg)]">
                        <div
                          className={`h-full rounded-full bg-[var(--accent)] transition-all ${dl.phase === 'probing' ? 'animate-pulse' : ''}`}
                          style={{ width: `${dl.phase === 'probing' ? 18 : Math.max(4, Math.min(100, dl.progress_pct))}%` }}
                        />
                      </div>
                      <div className="font-kpi-num flex items-center justify-between text-[10.5px] text-[var(--text-muted)]">
                        <span>
                          {dl.phase === 'probing'
                            ? tr('正在连接…', 'Connecting…')
                            : `${dl.downloaded_mb.toFixed(1)}${dl.total_mb > 0 ? ` / ${dl.total_mb.toFixed(1)} MB` : ' MB'}`}
                        </span>
                        <span>
                          {dl.phase === 'probing' ? '' : `${dl.speed_mbps.toFixed(1)} MB/s`}
                        </span>
                      </div>
                    </div>
                  ))
                )}
              </div>

              {/* Recent Archived */}
              <div className="flex flex-col gap-2">
                <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
                  {tr(`最近入库 (${recentArchived.length})`, `Recent Archived (${recentArchived.length})`)}
                </div>
                {recentArchived.length === 0 ? (
                  <div className="text-[11px] text-[var(--text-muted)]">{tr('暂无入库记录', 'No archived items yet')}</div>
                ) : (
                  recentArchived.map((item) => (
                    <div
                      key={item.id}
                      className="flex items-center justify-between gap-2 rounded-xl border border-[var(--border)] px-2.5 py-2"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-[11.5px] font-medium text-[var(--text-primary)]" title={item.path}>
                          {item.filename}
                        </div>
                        <div className="font-kpi-num text-[10.5px] text-[var(--text-muted)]">
                          {item.size_mb.toFixed(1)} MB
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => onJumpToProject(item.project_id || activeProjectId)}
                        className="shrink-0 rounded-md border border-[var(--border)] px-2 py-1 text-[10.5px] font-medium text-[var(--accent)] hover:border-[var(--accent)] cursor-pointer"
                      >
                        {tr('查看', 'View')}
                      </button>
                    </div>
                  ))
                )}
              </div>

              {/* Detected / Historical Candidates */}
              {recentDetected.some((d) => d.status !== 'archived' && d.status !== 'downloading') && (
                <div className="flex flex-col gap-2">
                  <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
                    {tr('页面发现的视频', 'Detected Videos')}
                  </div>
                  {recentDetected
                    .filter((d) => d.status !== 'archived' && d.status !== 'downloading')
                    .slice(0, 8)
                    .map((d) => (
                      <div
                        key={d.key}
                        className="flex items-center justify-between gap-2 rounded-xl border border-[var(--border)] px-2.5 py-2"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="truncate text-[11px] font-medium text-[var(--text-primary)]" title={d.filename}>
                            {d.filename}
                          </div>
                          <div className="font-kpi-num text-[10px] text-[var(--text-muted)]">
                            {d.status === 'baseline'
                              ? tr('历史', 'Existing')
                              : d.status === 'needs_manual'
                                ? tr('需网页下载', 'Manual')
                                : tr('失败', 'Failed')}
                            {d.total_mb > 0 ? ` · ${d.total_mb.toFixed(1)} MB` : ''}
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() =>
                            void invokeAction('flow_download_candidate', {
                              key: d.key,
                              project_id: activeProjectId,
                            })
                          }
                          className="shrink-0 rounded-md bg-[var(--accent)] px-2 py-1 text-[10.5px] font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
                        >
                          {tr('下载', 'Get')}
                        </button>
                      </div>
                    ))}
                </div>
              )}
            </div>
          </aside>
        )}
      </div>
    </div>
  )
}

function MediaProjectWorkspace({
  state,
  projectId,
  isActive,
  singleProjectMode = false,
  requestedView,
  onBackToLobby,
  onOpenRenameProject,
  onPopOutProject,
  onExpandPrompt,
  onOpenSettings,
}: {
  state: AppState
  projectId: string
  isActive: boolean
  singleProjectMode?: boolean
  requestedView?: { view: StudioView; seq: number }
  onBackToLobby?: () => void
  onOpenRenameProject: (projectId: string, name: string) => void
  onPopOutProject?: (projectId: string) => void
  onExpandPrompt: () => void
  onOpenSettings?: (tab: SettingsTabId) => void
}) {
  const isEn = state.language === 'en'
  const tr = createTr(state.language)
  const caps = computeCapabilities(state)
  const { showConfirm } = useAppDialog()

  const [view, setView] = useState<StudioView>(() => requestedView?.view || 'all')
  useEffect(() => {
    if (requestedView?.seq) {
      setView(requestedView.view)
    }
  }, [requestedView?.seq])
  const [searchQuery, setSearchQuery] = useState('')
  const [typeFilter, setTypeFilter] = useState<GalleryTypeFilter>('all')
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [popoverOpen, setPopoverOpen] = useState(false)
  const [showAdvancedParams, setShowAdvancedParams] = useState(false)
  const [audioRowOpen, setAudioRowOpen] = useState(false)
  const [presetOpen, setPresetOpen] = useState(false)
  const [lightboxItem, setLightboxItem] = useState<LocalMediaItem | null>(null)
  const [lightboxMaximized, setLightboxMaximized] = useState(false)
  const [multiSelect, setMultiSelect] = useState(false)
  const [selectedKeys, setSelectedKeys] = useState<string[]>([])
  const [dragPath, setDragPath] = useState<string | null>(null)
  const [dragOverPath, setDragOverPath] = useState<string | null>(null)
  const [renameTarget, setRenameTarget] = useState<LocalMediaItem | null>(null)
  const [renameDraft, setRenameDraft] = useState('')
  const [renameError, setRenameError] = useState('')

  // Collection management modals & card tag menu
  const [collectionDialog, setCollectionDialog] = useState<{
    mode: 'create' | 'rename'
    colId?: string
    name: string
    error: string
  } | null>(null)
  const [metaMenuPath, setMetaMenuPath] = useState<string | null>(null)
  const [batchColOpen, setBatchColOpen] = useState(false)
  const [uploadingAssets, setUploadingAssets] = useState(false)
  const [externalDragOver, setExternalDragOver] = useState(false)

  // Asset Picker Modal & Prompt References
  const [pickerOpen, setPickerOpen] = useState(false)
  const [voicePickerOpen, setVoicePickerOpen] = useState(false)
  const [clonePickerOpen, setClonePickerOpen] = useState(false)
  const [clonePickerDraftAudio, setClonePickerDraftAudio] = useState<{
    path: string
    filename: string
    url: string
  } | null>(null)
  const [pickerContext, setPickerContext] = useState<PickerContext>('ingredients')
  const [refAssetPaths, setRefAssetPaths] = useState<string[]>([])

  const [img1B64, setImg1B64] = useState<string | null>(null)
  const [img2B64, setImg2B64] = useState<string | null>(null)
  const [img1Dims, setImg1Dims] = useState<{ w: number; h: number } | null>(null)
  const [promptDraft, setPromptDraft] = useState<string>(() =>
    isActive && projectId === (state.active_media_project_id || 'proj_default')
      ? state.visual_prompt || ''
      : '',
  )
  const [soundDraft, setSoundDraft] = useState<string>('')
  const [musicDraft, setMusicDraft] = useState<string>('')
  const [audioModeActive, setAudioModeActive] = useState(false)
  const [audioSubTab, setAudioSubTab] = useState<AudioSubTab>('tts')
  const [ttsEngine, setTtsEngine] = useState<'gemini_tts' | 'cloud'>('gemini_tts')
  const [lyricsRowOpen, setLyricsRowOpen] = useState(false)
  const [lyricsDraft, setLyricsDraft] = useState<string>('')
  const [instructDraft, setInstructDraft] = useState<string>('')
  const [refTextDraft, setRefTextDraft] = useState<string>('')
  const [audioRefPath, setAudioRefPath] = useState<string | null>(null)
  const [sfxVideoRefPath, setSfxVideoRefPath] = useState<string | null>(null)

  const prevVisualPromptRef = useRef<string>(state.visual_prompt)
  useEffect(() => {
    if (!isActive) return
    if (state.visual_prompt !== prevVisualPromptRef.current) {
      prevVisualPromptRef.current = state.visual_prompt
      setPromptDraft(state.visual_prompt || '')
    }
  }, [state.visual_prompt, isActive])

  const videoRef = useRef<HTMLVideoElement>(null)
  const lightboxDialogRef = useRef<HTMLDialogElement | null>(null)
  const lightboxPressedOutsideRef = useRef(false)
  const lightboxTitleId = useId()
  const popoverRef = useRef<HTMLDivElement>(null)
  const popoverBtnRef = useRef<HTMLButtonElement>(null)
  const headerUploadRef = useRef<HTMLInputElement>(null)
  const dragDepthRef = useRef(0)

  const videoModels = state.all_models.filter(
    (m) => m.modality === 'video_audio' || m.modality === 'video',
  )
  const imageModels = state.all_models.filter((m) => m.modality === 'image')
  const audioModels = state.all_models.filter((m) => m.modality === 'audio')
  const audioTtsModels = audioModels.filter((m) => classifyAudioSubTab(m) === 'tts')
  const audioMusicModels = audioModels.filter((m) => classifyAudioSubTab(m) === 'music')
  const audioSfxModels = audioModels.filter((m) => classifyAudioSubTab(m) === 'sfx')
  const mediaModels = [...videoModels, ...imageModels, ...audioModels]

  const activeSpec =
    mediaModels.find((m) => m.id === state.selected_model_id) ||
    mediaModels.find((m) => state.loaded_model_ids.includes(m.id)) ||
    videoModels[0] ||
    mediaModels[0]

  const lastSyncedModelIdRef = useRef<string | null>(null)
  useEffect(() => {
    if (lastSyncedModelIdRef.current === state.selected_model_id) return
    const sel = state.all_models.find((m) => m.id === state.selected_model_id)
    if (!sel) return
    lastSyncedModelIdRef.current = state.selected_model_id
    if (sel.modality === 'audio') {
      setAudioModeActive(true)
      const sub = classifyAudioSubTab(sel)
      setAudioSubTab(sub)
      if (sub === 'tts') setTtsEngine('cloud')
    } else if (sel.modality === 'image' || sel.modality === 'video_audio' || sel.modality === 'video') {
      setAudioModeActive(false)
    }
  }, [state.selected_model_id, state.all_models])

  const activeAudioSubModels =
    audioSubTab === 'tts'
      ? audioTtsModels
      : audioSubTab === 'music'
        ? audioMusicModels
        : audioSfxModels

  const activeAudioModel =
    (activeSpec?.modality === 'audio' && classifyAudioSubTab(activeSpec) === audioSubTab
      ? activeSpec
      : activeAudioSubModels.find((m) => state.loaded_model_ids.includes(m.id)) ||
        activeAudioSubModels[0]) || null

  const isAudio = audioModeActive || activeSpec?.modality === 'audio'
  const isUsingGeminiTts = isAudio && audioSubTab === 'tts' && ttsEngine === 'gemini_tts'
  const isChatterboxModel =
    isAudio &&
    audioSubTab === 'tts' &&
    ttsEngine === 'cloud' &&
    (activeAudioModel?.id === 'chatterbox_tts' ||
      (activeAudioModel?.repo_id || '').toLowerCase().includes('chatterbox'))
  const isAudioCloneMode =
    isAudio &&
    audioSubTab === 'tts' &&
    ttsEngine === 'cloud' &&
    (activeAudioModel?.id === 'qwen3_tts_clone' ||
      activeAudioModel?.id === 'chatterbox_tts' ||
      state.task_mode_id === 'tts_clone' ||
      Boolean(activeAudioModel?.modes?.some((md) => md.id === 'tts_clone')))
  const isSfxVideoMode =
    isAudio && audioSubTab === 'sfx' && state.task_mode_id === 'v2a'

  const effectiveAudioDuration =
    state.audio_duration && state.audio_duration > 0
      ? state.audio_duration
      : audioSubTab === 'music'
        ? 30
        : 10

  const isSelectedAudioInVram = activeAudioModel
    ? state.loaded_model_ids.includes(activeAudioModel.id)
    : false
  const isSelectedMediaInVram = isAudio
    ? isUsingGeminiTts
      ? Boolean(state.ai_studio_key_configured)
      : isSelectedAudioInVram
    : activeSpec
      ? state.loaded_model_ids.includes(activeSpec.id)
      : false
  const isRef2vaLoaded = state.loaded_model_ids.includes('minimax_h3_ref2va')
  const isVideoIngredientsReady =
    !isAudio && activeSpec?.modality !== 'image' && state.task_mode_id === 'ref2va'
      ? isRef2vaLoaded
      : isSelectedMediaInVram

  const canGenerateHere = isUsingGeminiTts
    ? !state.is_generating && Boolean(state.ai_studio_key_configured)
    : caps.isOnline && !caps.isPollingOrWaking && !state.is_generating && isVideoIngredientsReady

  const generateDisabledTip = isUsingGeminiTts
    ? !state.ai_studio_key_configured
      ? tr('请先在「设置 -> 密钥与工具」填写 Gemini API Key', 'Configure Gemini API Key in Settings first')
      : state.is_generating
        ? tr('正在生成中...', 'Generating...')
        : ''
    : !caps.isOnline
      ? tr('需先连接云端 GPU 实例', 'Connect a GPU runtime first')
      : caps.isPollingOrWaking
        ? tr('正在轮询抢卡中，暂不可生成', 'Polling in progress')
        : !isVideoIngredientsReady
          ? !isAudio && activeSpec?.modality !== 'image' && state.task_mode_id === 'ref2va'
            ? tr('「素材」模式需先在算力与模型页加载 MiniMax-H3 Ref2VA (33B · 多素材)', 'Load MiniMax-H3 Ref2VA in Cloud & Models first')
            : tr('当前创作模型尚未加载到 GPU，请先去算力与模型页加载', 'Load selected model onto GPU first')
          : state.is_generating
            ? tr('正在生成中...', 'Generating...')
            : ''

  useEffect(() => {
    if (!img1B64) {
      setImg1Dims(null)
      return
    }
    let cancelled = false
    const probe = new Image()
    probe.onload = () => {
      if (!cancelled && probe.naturalWidth > 0 && probe.naturalHeight > 0) {
        setImg1Dims({ w: probe.naturalWidth, h: probe.naturalHeight })
      }
    }
    probe.onerror = () => {
      if (!cancelled) setImg1Dims(null)
    }
    probe.src = img1B64
    return () => {
      cancelled = true
    }
  }, [img1B64])

  useEffect(() => {
    if (activeSpec && activeSpec.id !== state.selected_model_id) {
      invokeAction('select_studio_model', { model_id: activeSpec.id }).catch(() => undefined)
    }
  }, [activeSpec?.id, state.selected_model_id])

  // Prune deleted/trashed items from refAssetPaths automatically
  useEffect(() => {
    const valid = new Set(state.local_media_items.map((it) => it.path))
    setRefAssetPaths((prev) => {
      const next = prev.filter((p) => valid.has(p))
      return next.length === prev.length ? prev : next
    })
  }, [state.local_media_items])

  useEffect(() => {
    if (!isActive || !popoverOpen) return
    const handleOutside = (ev: MouseEvent) => {
      const target = ev.target as Node
      if (popoverBtnRef.current && popoverBtnRef.current.contains(target)) {
        return
      }
      if (popoverRef.current && !popoverRef.current.contains(target)) {
        setPopoverOpen(false)
      }
    }
    const handleKey = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') setPopoverOpen(false)
    }
    document.addEventListener('mousedown', handleOutside)
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('mousedown', handleOutside)
      document.removeEventListener('keydown', handleKey)
    }
  }, [popoverOpen, isActive])

  useEffect(() => {
    if (!isActive || !metaMenuPath) return
    const close = () => setMetaMenuPath(null)
    document.addEventListener('click', close)
    return () => document.removeEventListener('click', close)
  }, [metaMenuPath, isActive])

  const activeLightboxItem = useMemo(() => {
    if (!lightboxItem) return null
    return state.local_media_items.find((it) => it.path === lightboxItem.path) || lightboxItem
  }, [lightboxItem, state.local_media_items])

  const closeLightbox = () => {
    if (videoRef.current) {
      videoRef.current.pause()
    }
    setLightboxItem(null)
    setLightboxMaximized(false)
  }

  useEffect(() => {
    if (!isActive && videoRef.current && !videoRef.current.paused) {
      videoRef.current.pause()
    }
    if (!isActive) {
      setVoicePickerOpen(false)
      setClonePickerOpen(false)
    }
  }, [isActive])

  useEffect(() => {
    const dlg = lightboxDialogRef.current
    if (!dlg) return
    if (activeLightboxItem && isActive && !dlg.open) {
      dlg.showModal()
    } else if ((!activeLightboxItem || !isActive) && dlg.open) {
      dlg.close()
    }
  }, [activeLightboxItem, isActive])

  useEffect(() => {
    if (!isActive) return
    const onFullscreenChange = () => {
      const fsEl = document.fullscreenElement
      if (fsEl && videoRef.current && (fsEl === videoRef.current || videoRef.current.contains(fsEl))) {
        document.exitFullscreen().catch(() => undefined)
        setLightboxMaximized(true)
      }
    }
    document.addEventListener('fullscreenchange', onFullscreenChange)
    return () => document.removeEventListener('fullscreenchange', onFullscreenChange)
  }, [isActive])

  const modality = activeSpec?.modality || 'video_audio'
  const isImage = !isAudio && modality === 'image'
  const isVideo = !isAudio && !isImage
  const isIngredientsMode = isVideo && state.task_mode_id === 'ref2va'
  const isFramesMode = isVideo && state.task_mode_id !== 'ref2va'

  const promptVal = promptDraft
  const soundVal = soundDraft
  const musicVal = musicDraft
  const lyricsVal = lyricsDraft
  const instructVal = instructDraft
  const refTextVal = refTextDraft

  const audioRefItem = useMemo(
    () => (audioRefPath ? state.local_media_items.find((it) => it.path === audioRefPath) || null : null),
    [audioRefPath, state.local_media_items],
  )
  const sfxVideoRefItem = useMemo(
    () => (sfxVideoRefPath ? state.local_media_items.find((it) => it.path === sfxVideoRefPath) || null : null),
    [sfxVideoRefPath, state.local_media_items],
  )

  const stripDataUrl = (url: string | null) => {
    if (!url) return null
    const idx = url.indexOf(',')
    return idx >= 0 ? url.slice(idx + 1) : url
  }

  const refAssets = useMemo(
    () =>
      refAssetPaths
        .map((p) => state.local_media_items.find((it) => it.path === p))
        .filter((it): it is LocalMediaItem => Boolean(it)),
    [refAssetPaths, state.local_media_items],
  )

  const handleGenerate = async () => {
    if (isUsingGeminiTts) {
      await invokeAction('set_audio_params', {
        audio_gemini_model: state.audio_gemini_model || 'gemini-3.8-flash-tts',
        audio_gemini_voice: state.audio_gemini_voice || 'Kore',
        audio_instruct: instructVal,
        active_gemini_custom_voice_id: state.active_gemini_custom_voice_id || '',
      })
      const resp = await invokeAction<{ ok?: boolean; started?: boolean }>('start_generation', {
        visual_prompt: promptVal,
        audio_engine_override: 'gemini_tts',
        project_id: projectId,
      })
      if (resp?.started) {
        setPromptDraft('')
      }
      return
    }
    if (isAudio) {
      if (activeAudioModel && activeAudioModel.id !== state.selected_model_id) {
        await invokeAction('select_studio_model', { model_id: activeAudioModel.id })
      }
      if (audioSubTab === 'sfx') {
        await invokeAction('set_task_mode', { mode_id: isSfxVideoMode ? 'v2a' : 't2a' })
      } else if (audioSubTab === 'music') {
        await invokeAction('set_task_mode', { mode_id: 't2m' })
      } else if (isAudioCloneMode) {
        await invokeAction('set_task_mode', { mode_id: 'tts_clone' })
      } else {
        await invokeAction('set_task_mode', { mode_id: 'tts_custom' })
      }
      await invokeAction('set_audio_params', {
        audio_duration: effectiveAudioDuration,
        audio_lyrics: lyricsVal,
        audio_voice: state.audio_voice || 'Vivian',
        audio_language: state.audio_language || 'Auto',
        audio_instruct: instructVal,
        audio_ref_text: refTextVal,
        audio_exaggeration: state.audio_exaggeration ?? 0.5,
        audio_pace_cfg: state.audio_pace_cfg ?? 0.5,
      })
      const effectiveCloneRefPath = audioRefPath || activeCloneVoice?.ref_audio_path || ''
      const refMediaPaths = isAudioCloneMode
        ? (effectiveCloneRefPath ? [effectiveCloneRefPath] : [])
        : isSfxVideoMode
          ? (sfxVideoRefPath ? [sfxVideoRefPath] : [])
          : []
      const resp = await invokeAction<{ ok?: boolean; started?: boolean }>('start_generation', {
        visual_prompt: promptVal,
        reference_media_paths: refMediaPaths,
        project_id: projectId,
      })
      if (resp?.started) {
        setPromptDraft('')
        setLyricsDraft('')
        setInstructDraft('')
        setRefTextDraft('')
      }
      return
    }
    if (activeSpec && activeSpec.id !== state.selected_model_id) {
      await invokeAction('select_studio_model', { model_id: activeSpec.id })
    }
    const resp = await invokeAction<{ ok?: boolean; started?: boolean }>('start_generation', {
      visual_prompt: promptVal,
      soundscape_prompt: soundVal,
      music_prompt: musicVal,
      first_frame_b64: stripDataUrl(img1B64),
      last_frame_b64: stripDataUrl(img2B64),
      reference_media_paths: isIngredientsMode ? refAssetPaths : [],
      project_id: projectId,
    })
    if (resp?.started) {
      setPromptDraft('')
      setSoundDraft('')
      setMusicDraft('')
      setImg1B64(null)
      setImg2B64(null)
      setImg1Dims(null)
      if (isIngredientsMode) setRefAssetPaths([])
    }
  }

  const collections = state.media_collections || []
  const activeProjectId = projectId
  const activeProject =
    (state.media_projects || []).find((p) => p.id === activeProjectId) || {
      id: activeProjectId,
      name: tr('默认创作项目', 'Default Project'),
      created_ts: 0,
      updated_ts: 0,
    }
  const sharedItems = useMemo(
    () => state.local_media_items.filter((it) => it.project_id === 'shared'),
    [state.local_media_items],
  )
  const scopedProjectItems = useMemo(
    () =>
      state.local_media_items.filter(
        (it) => (it.project_id || 'proj_default') === activeProjectId,
      ),
    [state.local_media_items, activeProjectId],
  )
  const videoItems = scopedProjectItems.filter((it) => !it.is_image && !it.is_audio)
  const imageItems = scopedProjectItems.filter((it) => it.is_image)
  const audioItems = scopedProjectItems.filter((it) => Boolean(it.is_audio))
  const characterItems = scopedProjectItems.filter((it) => it.category === 'character')
  const sceneItems = scopedProjectItems.filter((it) => it.category === 'scene')
  const uploadedItems = scopedProjectItems.filter((it) => it.is_uploaded)

  const baseViewItems = useMemo(() => {
    if (view === 'video') return videoItems
    if (view === 'image') return imageItems
    if (view === 'audio') return audioItems
    if (view === 'character') return characterItems
    if (view === 'scene') return sceneItems
    if (view === 'uploaded') return uploadedItems
    if (view === 'shared') return sharedItems
    if (view.startsWith('col:')) {
      const colId = view.slice(4)
      return scopedProjectItems.filter((it) => it.collections?.includes(colId))
    }
    return scopedProjectItems
  }, [view, scopedProjectItems, sharedItems, videoItems, imageItems, audioItems, characterItems, sceneItems, uploadedItems])

  const visibleItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    return baseViewItems.filter((it) => {
      if (view !== 'video' && view !== 'image' && view !== 'audio') {
        if (typeFilter === 'image' && !it.is_image) return false
        if (typeFilter === 'video' && (it.is_image || Boolean(it.is_audio))) return false
        if (typeFilter === 'audio' && !it.is_audio) return false
      }
      if (q && !it.filename.toLowerCase().includes(q)) return false
      return true
    })
  }, [baseViewItems, view, typeFilter, searchQuery])

  const mediaPresets = state.preset_templates.filter(
    (t) => t.modality === 'video_audio' || t.modality === 'video' || t.modality === 'image',
  )

  const activeResLabel = isImage
    ? state.image_resolutions.find((r) => r.id === state.selected_image_res_id)?.label || '1:1'
    : state.video_resolutions.find((r) => r.id === state.selected_video_res_id)?.label || '720p'
  const activeVideoRes =
    state.video_resolutions.find((r) => r.id === state.selected_video_res_id) ||
    state.video_resolutions[0]

  type VideoAspect = '16:9' | '9:16' | '1:1'
  type VideoQuality = '480p' | '720p' | '1080p'

  const getVideoAspect = (r?: { width: number; height: number }): VideoAspect => {
    if (!r) return '16:9'
    if (r.width === r.height) return '1:1'
    return r.width > r.height ? '16:9' : '9:16'
  }

  const getVideoQuality = (r?: { width: number; height: number }): VideoQuality => {
    if (!r) return '480p'
    const longSide = Math.max(r.width, r.height)
    const shortSide = Math.min(r.width, r.height)
    if (longSide >= 1600 || (r.width === r.height && longSide >= 1024)) return '1080p'
    if (shortSide >= 720 || (r.width === r.height && longSide >= 900)) return '720p'
    return '480p'
  }

  const VIDEO_RES_TABLE: Record<VideoAspect, Record<VideoQuality, string>> = {
    '16:9': { '480p': 'v_832_480', '720p': 'v_1280_720', '1080p': 'v_1920_1088' },
    '9:16': { '480p': 'v_480_832', '720p': 'v_720_1280', '1080p': 'v_1088_1920' },
    '1:1': { '480p': 'v_640_640', '720p': 'v_960_960', '1080p': 'v_1024_1024' },
  }

  const currentAspect: VideoAspect = getVideoAspect(activeVideoRes)
  const currentQuality: VideoQuality = getVideoQuality(activeVideoRes)

  const selectVideoAspectQuality = (aspect: VideoAspect, quality: VideoQuality) => {
    const targetId = VIDEO_RES_TABLE[aspect][quality]
    const matched = state.video_resolutions.find((r) => r.id === targetId)
    if (matched) {
      invokeAction('set_video_res', { res_id: matched.id })
    }
  }

  const shortRes = isImage
    ? activeResLabel.split(' ')[0] || activeResLabel
    : `${currentAspect} · ${currentQuality.toUpperCase()}`
  const durationSecLabel = `~${Math.round(state.num_frames / 24)}s`

  const showFrameSlots =
    (isVideo && isFramesMode) || (isImage && state.task_mode_id === 'i2i_edit')

  const activeVideoResLookup = state.video_resolutions.find((r) => r.id === state.selected_video_res_id)
  const suggestedVideoRes = (() => {
    if (!isVideo || !isFramesMode || !img1Dims || !activeVideoResLookup) return null
    const imgPortrait = img1Dims.h > img1Dims.w * 1.1
    const imgLandscape = img1Dims.w > img1Dims.h * 1.1
    const resLandscape = activeVideoResLookup.width > activeVideoResLookup.height
    const resPortrait = activeVideoResLookup.height > activeVideoResLookup.width
    if (imgPortrait && resLandscape) {
      return (
        state.video_resolutions.find(
          (r) => r.height > r.width && r.width === activeVideoResLookup.height && r.height === activeVideoResLookup.width,
        ) || state.video_resolutions.find((r) => r.height > r.width) || null
      )
    }
    if (imgLandscape && resPortrait) {
      return (
        state.video_resolutions.find(
          (r) => r.width > r.height && r.width === activeVideoResLookup.height && r.height === activeVideoResLookup.width,
        ) || state.video_resolutions.find((r) => r.width > r.height) || null
      )
    }
    return null
  })()

  // Quality presets per model (supports clicking presets + manual number editing)
  const qualityPresets = useMemo(() => {
    const mid = activeSpec?.id || ''
    if (mid === 'minimax_h3' || mid === 'minimax_h3_ref2va') {
      return [
        { label: tr('快速', 'Fast'), steps: 25 },
        { label: tr('标准', 'Balanced'), steps: 35 },
        { label: tr('精修', 'Fine'), steps: 50 },
      ]
    }
    if (mid === 'qwen_image_21') {
      return [
        { label: tr('快速', 'Fast'), steps: 25 },
        { label: tr('标准', 'Balanced'), steps: 40 },
        { label: tr('精修', 'Fine'), steps: 50 },
      ]
    }
    if (mid === 'z_image_turbo') {
      return [
        { label: tr('极速', 'Turbo'), steps: 8 },
        { label: tr('标准', 'Balanced'), steps: 12 },
        { label: tr('精修', 'Fine'), steps: 16 },
      ]
    }
    const defSteps = Math.max(8, Math.min(50, activeSpec?.default_steps || 25))
    return [
      { label: tr('快速', 'Fast'), steps: Math.max(8, Math.round(defSteps * 0.7)) },
      { label: tr('标准', 'Balanced'), steps: defSteps },
      { label: tr('精修', 'Fine'), steps: 50 },
    ]
  }, [activeSpec?.id, activeSpec?.default_steps, state.language])

  const trashItems = state.trash_media_items || []
  const selectedKeySet = new Set(selectedKeys)

  const switchStudioView = (nextView: StudioView) => {
    setView(nextView)
    setMultiSelect(false)
    setSelectedKeys([])
    setBatchColOpen(false)
  }

  const toggleSelectKey = (key: string) => {
    setSelectedKeys((prev) => (prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]))
  }

  const openRenameDialog = (item: LocalMediaItem) => {
    const dotIdx = item.filename.lastIndexOf('.')
    setRenameTarget(item)
    setRenameDraft(dotIdx > 0 ? item.filename.slice(0, dotIdx) : item.filename)
    setRenameError('')
  }

  const submitRename = async () => {
    if (!renameTarget) return
    const resp = await invokeAction<{ ok?: boolean; message?: string }>('rename_local_media', {
      path: renameTarget.path,
      new_name: renameDraft,
    })
    if (resp && resp.ok === false) {
      setRenameError(resp.message || tr('重命名失败', 'Rename failed'))
      return
    }
    setRenameTarget(null)
    setRenameError('')
  }

  const submitCollectionDialog = async () => {
    if (!collectionDialog) return
    const name = collectionDialog.name.trim()
    if (!name) {
      setCollectionDialog({ ...collectionDialog, error: tr('请输入库名称', 'Please enter a name') })
      return
    }
    if (collectionDialog.mode === 'create') {
      const resp = await invokeAction<{ ok?: boolean; message?: string; collection?: { id: string } }>(
        'create_media_collection',
        { name },
      )
      if (resp && resp.ok === false) {
        setCollectionDialog({ ...collectionDialog, error: resp.message || tr('创建失败', 'Create failed') })
        return
      }
      if (resp?.collection?.id) {
        switchStudioView(`col:${resp.collection.id}`)
      }
    } else if (collectionDialog.colId) {
      const resp = await invokeAction<{ ok?: boolean; message?: string }>('rename_media_collection', {
        collection_id: collectionDialog.colId,
        new_name: name,
      })
      if (resp && resp.ok === false) {
        setCollectionDialog({ ...collectionDialog, error: resp.message || tr('重命名失败', 'Rename failed') })
        return
      }
    }
    setCollectionDialog(null)
  }

  const handleHeaderUpload = async (files: FileList | null) => {
    if (!files || files.length === 0) return
    setUploadingAssets(true)
    const cat: MediaCategory = view === 'character' || view === 'scene' ? view : 'none'
    const colId = view.startsWith('col:') ? view.slice(4) : ''
    const targetProjectId = view === 'shared' ? 'shared' : activeProjectId
    try {
      for (const f of Array.from(files)) {
        await uploadMediaFile(f, { category: cat, collection_id: colId, project_id: targetProjectId })
      }
    } finally {
      setUploadingAssets(false)
    }
  }

  const loadImageItemToSlot = async (slot: 'start' | 'end', item: LocalMediaItem, capturedDataUrl?: string) => {
    if (capturedDataUrl) {
      if (slot === 'start') setImg1B64(capturedDataUrl)
      else setImg2B64(capturedDataUrl)
      return
    }
    if (!item.is_image) return
    const resp = await invokeAction<{ ok?: boolean; data_url?: string }>('read_media_base64', {
      path: item.path,
    })
    if (resp?.ok && resp.data_url) {
      if (slot === 'start') setImg1B64(resp.data_url)
      else setImg2B64(resp.data_url)
    }
  }

  const addItemToPromptOrSlot = async (item: LocalMediaItem) => {
    if (isAudio) {
      if (audioSubTab === 'tts' && ttsEngine === 'cloud' && item.is_audio) {
        setAudioRefPath(item.path)
        return
      }
      if (audioSubTab === 'sfx' && !item.is_image && !item.is_audio) {
        setSfxVideoRefPath(item.path)
        await invokeAction('set_task_mode', { mode_id: 'v2a' })
        return
      }
    }
    if (isIngredientsMode) {
      setRefAssetPaths((prev) => {
        if (prev.includes(item.path) || prev.length >= 9) return prev
        return [...prev, item.path]
      })
      return
    }
    if (isImage && state.task_mode_id !== 'i2i_edit') {
      await invokeAction('set_task_mode', { mode_id: 'i2i_edit' })
    }
    if (!item.is_image) return
    if (!img1B64) {
      await loadImageItemToSlot('start', item)
    } else if (!img2B64) {
      await loadImageItemToSlot('end', item)
    } else {
      await loadImageItemToSlot('start', item)
    }
  }

  const openPickerForContext = (ctx: PickerContext) => {
    setPickerContext(ctx)
    setPickerOpen(true)
  }

  const handleDropReorder = (targetPath: string) => {
    if (!dragPath || dragPath === targetPath) {
      setDragPath(null)
      setDragOverPath(null)
      return
    }
    const allPaths = state.local_media_items.map((it) => it.path)
    const fromIdx = allPaths.indexOf(dragPath)
    const toIdx = allPaths.indexOf(targetPath)
    if (fromIdx >= 0 && toIdx >= 0 && fromIdx !== toIdx) {
      const next = [...allPaths]
      const [moved] = next.splice(fromIdx, 1)
      next.splice(toIdx, 0, moved)
      invokeAction('reorder_local_media', { ordered_paths: next })
    }
    setDragPath(null)
    setDragOverPath(null)
  }

  const activeLibraryItem =
    visibleItems.find((it) => it.path === state.current_media_path) || null

  const currentViewTitle = (() => {
    if (view === 'trash') return tr('回收站', 'Trash')
    if (view === 'video') return tr('视频作品', 'Videos')
    if (view === 'image') return tr('图片作品', 'Images')
    if (view === 'audio') return tr('音频作品', 'Audio')
    if (view === 'character') return tr('角色素材', 'Characters')
    if (view === 'scene') return tr('场景素材', 'Scenes')
    if (view === 'uploaded') return tr('上传的内容', 'Uploads')
    if (view === 'shared') return tr('跨项目公共库', 'Shared Library')
    if (view.startsWith('col:')) {
      const col = collections.find((c) => c.id === view.slice(4))
      return col ? col.name : tr('自定义库', 'Collection')
    }
    return tr('所有媒体', 'All Media')
  })()

  const geminiVoices = state.gemini_tts_voices || []
  const geminiCustomVoices = state.gemini_custom_voices || []
  const cloneVoicePresets = state.clone_voice_presets || []
  const activeCloneVoice = useMemo(
    () =>
      state.active_clone_voice_id
        ? cloneVoicePresets.find((c) => c.id === state.active_clone_voice_id) || null
        : null,
    [cloneVoicePresets, state.active_clone_voice_id],
  )
  const activeGeminiCustomVoice = useMemo(
    () =>
      state.active_gemini_custom_voice_id
        ? geminiCustomVoices.find((c) => c.id === state.active_gemini_custom_voice_id) || null
        : null,
    [geminiCustomVoices, state.active_gemini_custom_voice_id],
  )
  const activeGeminiVoiceSpec = useMemo(
    () => geminiVoices.find((v) => v.id === (state.audio_gemini_voice || 'Kore')) || geminiVoices[0],
    [geminiVoices, state.audio_gemini_voice],
  )
  const geminiModels = state.gemini_tts_models || []
  const activeGeminiModelId = state.audio_gemini_model || 'gemini-3.8-flash-tts'
  const activeGeminiModelSpec = useMemo(
    () => geminiModels.find((m) => m.id === activeGeminiModelId) || geminiModels[0],
    [geminiModels, activeGeminiModelId],
  )
  const geminiUsage = state.gemini_tts_usage
  const rateLimitResetTs = Number(geminiUsage?.rate_limit_reset_ts || 0)
  const [countdownNowSec, setCountdownNowSec] = useState(() => Date.now() / 1000)

  useEffect(() => {
    if (!isActive || !isUsingGeminiTts || rateLimitResetTs <= Date.now() / 1000) return
    setCountdownNowSec(Date.now() / 1000)
    const timer = window.setInterval(() => {
      const now = Date.now() / 1000
      setCountdownNowSec(now)
      if (now >= rateLimitResetTs) {
        window.clearInterval(timer)
      }
    }, 1000)
    return () => window.clearInterval(timer)
  }, [isActive, isUsingGeminiTts, rateLimitResetTs])

  const rateLimitRemainingSec =
    isUsingGeminiTts && rateLimitResetTs > countdownNowSec
      ? Math.max(0, Math.ceil(rateLimitResetTs - countdownNowSec))
      : 0

  const geminiCostEstimate = useMemo(
    () =>
      isUsingGeminiTts
        ? estimateGeminiTtsCost(promptVal, instructVal, activeGeminiModelSpec)
        : { estUsd: 0, estSeconds: 0 },
    [isUsingGeminiTts, promptVal, instructVal, activeGeminiModelSpec],
  )

  const summaryPillLabel = (() => {
    if (isAudio) {
      const subLabel =
        audioSubTab === 'tts'
          ? tr('配音', 'Speech')
          : audioSubTab === 'music'
            ? tr('音乐', 'Music')
            : tr('音效', 'SFX')
      if (isUsingGeminiTts) {
        const displayVoice = activeGeminiCustomVoice
          ? activeGeminiCustomVoice.name
          : `Gemini (${state.audio_gemini_voice || 'Kore'})`
        return `${tr('音频', 'Audio')} · ${subLabel} · ${displayVoice}`
      }
      if (audioSubTab === 'tts') {
        const cloneLabel = activeCloneVoice ? activeCloneVoice.name : tr('克隆', 'Clone')
        return `${tr('音频', 'Audio')} · ${subLabel} · ${isAudioCloneMode ? cloneLabel : (state.audio_voice || 'Vivian')}`
      }
      if (audioSubTab === 'music') {
        return `${tr('音频', 'Audio')} · ${subLabel} · ${Math.round(effectiveAudioDuration)}s · x${state.batch_count}`
      }
      return `${tr('音频', 'Audio')} · ${subLabel} · ${isSfxVideoMode ? tr('视频配音', 'Video-to-SFX') : tr('文字', 'Text')} · ${Math.round(effectiveAudioDuration)}s`
    }
    if (isImage) {
      return `${tr('图片', 'Image')} · ${shortRes} · x${state.batch_count}`
    }
    const modeLabel = isIngredientsMode
      ? refAssets.length > 0
        ? `${tr('素材', 'Ingredients')}(${refAssets.length})`
        : tr('素材', 'Ingredients')
      : tr('帧', 'Frames')
    return `${tr('视频', 'Video')} · ${modeLabel} · ${shortRes} · ${durationSecLabel} · x${state.batch_count}`
  })()

  return (
    <div className="flex h-full w-full min-h-0 overflow-hidden bg-[var(--bg-card)]">
      {/* ── LEFT FLOW-STYLE NARROW RAIL ── */}
      <aside
        className={`flex shrink-0 flex-col justify-between border-r border-[var(--border)] bg-[var(--bg-subrail)]/65 transition-all ${
          sidebarCollapsed ? 'w-14' : 'w-48'
        }`}
      >
        <div className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto p-2.5">
          {/* Back to Project Lobby + Current Project Header */}
          <div className="mb-1.5 border-b border-[var(--border)] pb-2">
            {!singleProjectMode && (
              <div className="flex items-center justify-between gap-1">
                <button
                  type="button"
                  onClick={() => onBackToLobby?.()}
                  title={tr('返回全部项目', 'Back to Projects')}
                  className={`flex h-8 min-w-0 flex-1 items-center gap-1.5 rounded-xl px-2 text-xs font-semibold text-[var(--accent)] hover:bg-[var(--accent-soft)] cursor-pointer ${
                    sidebarCollapsed ? 'justify-center px-0' : ''
                  }`}
                >
                  <ArrowLeft className="h-3.5 w-3.5 shrink-0" />
                  {!sidebarCollapsed && <span className="truncate">{tr('返回全部项目', 'All Projects')}</span>}
                </button>
                {!sidebarCollapsed && (
                  <button
                    type="button"
                    title={tr('收起侧栏', 'Collapse')}
                    onClick={() => setSidebarCollapsed(true)}
                    className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
                  >
                    <PanelLeftClose className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            )}
            {!sidebarCollapsed && (
              <div className="mt-1 flex items-center justify-between gap-1 px-2">
                <span className="truncate text-[11.5px] font-bold text-[var(--text-primary)]" title={activeProject.name}>
                  {activeProject.name}
                </span>
                <div className="flex shrink-0 items-center gap-0.5">
                  {onPopOutProject && !singleProjectMode && (
                    <button
                      type="button"
                      title={tr('在独立窗口中打开', 'Open in standalone window')}
                      onClick={() => onPopOutProject(activeProject.id)}
                      className="shrink-0 rounded p-0.5 text-[var(--text-muted)] hover:text-[var(--accent)] cursor-pointer"
                    >
                      <ExternalLink className="h-3 w-3" />
                    </button>
                  )}
                  <button
                    type="button"
                    title={tr('重命名当前项目', 'Rename Project')}
                    onClick={() => onOpenRenameProject(activeProject.id, activeProject.name)}
                    className="shrink-0 rounded p-0.5 text-[var(--text-muted)] hover:text-[var(--accent)] cursor-pointer"
                  >
                    <Pencil className="h-3 w-3" />
                  </button>
                </div>
              </div>
            )}
          </div>

          {!sidebarCollapsed && (
            <div className="px-2 py-1 text-[10.5px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
              {tr('项目媒体与素材', 'Project Assets')}
            </div>
          )}

          {(
            [
              {
                id: 'all' as StudioView,
                label: tr('所有媒体', 'All Media'),
                count: scopedProjectItems.length,
                icon: <Layers className="h-4 w-4 shrink-0" />,
              },
              {
                id: 'image' as StudioView,
                label: tr('图片', 'Images'),
                count: imageItems.length,
                icon: <ImageIcon className="h-4 w-4 shrink-0" />,
              },
              {
                id: 'video' as StudioView,
                label: tr('视频', 'Videos'),
                count: videoItems.length,
                icon: <Film className="h-4 w-4 shrink-0" />,
              },
              {
                id: 'audio' as StudioView,
                label: tr('音频', 'Audio'),
                count: audioItems.length,
                icon: <Music className="h-4 w-4 shrink-0" />,
              },
              {
                id: 'character' as StudioView,
                label: tr('角色', 'Characters'),
                count: characterItems.length,
                icon: <UserRound className="h-4 w-4 shrink-0" />,
              },
              {
                id: 'scene' as StudioView,
                label: tr('场景', 'Scenes'),
                count: sceneItems.length,
                icon: <Clapperboard className="h-4 w-4 shrink-0" />,
              },
              {
                id: 'uploaded' as StudioView,
                label: tr('上传的内容', 'Uploads'),
                count: uploadedItems.length,
                icon: <Upload className="h-4 w-4 shrink-0" />,
              },
              {
                id: 'shared' as StudioView,
                label: tr('跨项目公共库', 'Shared Library'),
                count: sharedItems.length,
                icon: <Globe className="h-4 w-4 shrink-0" />,
              },
            ] as const
          ).map((item) => {
            const active = view === item.id
            return (
              <button
                key={item.id}
                type="button"
                title={item.label}
                onClick={() => switchStudioView(item.id)}
                className={`flex h-8.5 shrink-0 items-center justify-between rounded-xl px-2.5 text-xs transition-colors cursor-pointer ${
                  active
                    ? 'bg-[var(--bg-nav-active)] font-semibold text-[var(--accent)]'
                    : 'font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                }`}
              >
                <span className="flex min-w-0 items-center gap-2">
                  {item.icon}
                  {!sidebarCollapsed && <span className="truncate">{item.label}</span>}
                </span>
                {!sidebarCollapsed && (
                  <span className="font-mono text-[11px] text-[var(--text-muted)]">{item.count}</span>
                )}
              </button>
            )
          })}

          {/* Custom Collections Section */}
          <div className="my-1.5 border-t border-[var(--border)] pt-2">
            {!sidebarCollapsed ? (
              <div className="mb-1 flex items-center justify-between px-2">
                <span className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  {tr('库', 'Collections')}
                </span>
                <button
                  type="button"
                  title={tr('新建素材库', 'New Collection')}
                  onClick={() => setCollectionDialog({ mode: 'create', name: '', error: '' })}
                  className="flex h-5 w-5 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--accent)] cursor-pointer"
                >
                  <Plus className="h-3.5 w-3.5" />
                </button>
              </div>
            ) : (
              <button
                type="button"
                title={tr('新建素材库', 'New Collection')}
                onClick={() => setCollectionDialog({ mode: 'create', name: '', error: '' })}
                className="flex h-8 w-full items-center justify-center rounded-xl text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--accent)] cursor-pointer"
              >
                <FolderPlus className="h-4 w-4" />
              </button>
            )}

            {collections.map((col) => {
              const colView: StudioView = `col:${col.id}`
              const active = view === colView
              const count = state.local_media_items.filter((it) => it.collections?.includes(col.id)).length
              return (
                <div
                  key={col.id}
                  onClick={() => switchStudioView(colView)}
                  title={col.name}
                  className={`group flex h-8 items-center justify-between rounded-xl px-2.5 text-xs transition-colors cursor-pointer ${
                    active
                      ? 'bg-[var(--bg-nav-active)] font-semibold text-[var(--accent)]'
                      : 'font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  <span className="flex min-w-0 items-center gap-2">
                    <FolderOpen className="h-3.5 w-3.5 shrink-0" />
                    {!sidebarCollapsed && <span className="truncate">{col.name}</span>}
                  </span>
                  {!sidebarCollapsed && (
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        title={tr('重命名', 'Rename')}
                        onClick={(e) => {
                          e.stopPropagation()
                          setCollectionDialog({ mode: 'rename', colId: col.id, name: col.name, error: '' })
                        }}
                        className="hidden h-5 w-5 items-center justify-center rounded text-[var(--text-muted)] hover:text-[var(--accent)] group-hover:flex cursor-pointer"
                      >
                        <Pencil className="h-2.5 w-2.5" />
                      </button>
                      <button
                        type="button"
                        title={tr('删除库', 'Delete Collection')}
                        onClick={async (e) => {
                          e.stopPropagation()
                          const ok = await showConfirm({
                            tone: 'danger',
                            title: tr('删除素材库', 'Delete Collection'),
                            message: tr(
                              `确认删除素材库「${col.name}」？（仅移除分组，不会删除媒体文件）`,
                              `Delete collection '${col.name}'? (Media files are preserved.)`,
                            ),
                            confirmLabel: tr('删除', 'Delete'),
                          })
                          if (ok) {
                            void invokeAction('delete_media_collection', { collection_id: col.id })
                            if (view === colView) switchStudioView('all')
                          }
                        }}
                        className="hidden h-5 w-5 items-center justify-center rounded text-[var(--text-muted)] hover:text-[var(--danger)] group-hover:flex cursor-pointer"
                      >
                        <X className="h-3 w-3" />
                      </button>
                      <span className="font-mono text-[11px] text-[var(--text-muted)] group-hover:hidden">
                        {count}
                      </span>
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </div>

        <div className="flex flex-col gap-1 border-t border-[var(--border)] p-2.5">
          <button
            type="button"
            title={tr('回收站', 'Trash')}
            onClick={() => switchStudioView('trash')}
            className={`flex h-8.5 items-center justify-between rounded-xl px-2.5 text-xs transition-colors cursor-pointer ${
              view === 'trash'
                ? 'bg-[var(--bg-nav-active)] font-semibold text-[var(--accent)]'
                : 'font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)]'
            }`}
          >
            <span className="flex min-w-0 items-center gap-2">
              <Trash2 className="h-4 w-4 shrink-0" />
              {!sidebarCollapsed && <span className="truncate">{tr('回收站', 'Trash')}</span>}
            </span>
            {!sidebarCollapsed && (
              <span className="font-mono text-[11px] text-[var(--text-muted)]">{trashItems.length}</span>
            )}
          </button>

          <button
            type="button"
            title={tr('打开本地输出目录', 'Open Output Folder')}
            onClick={() => invokeAction('open_output_dir')}
            className="flex h-8 items-center gap-2 rounded-xl px-2.5 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
          >
            <FolderOpen className="h-4 w-4 shrink-0" />
            {!sidebarCollapsed && <span className="truncate">{tr('输出目录', 'Output Dir')}</span>}
          </button>
        </div>
      </aside>

      {/* ── MAIN WORKSPACE STAGE ── */}
      <div
        onDragEnter={(e) => {
          if (view === 'trash' || dragPath || !Array.from(e.dataTransfer.types).includes('Files')) return
          e.preventDefault()
          dragDepthRef.current += 1
          setExternalDragOver(true)
        }}
        onDragOver={(e) => {
          if (view === 'trash' || dragPath || !Array.from(e.dataTransfer.types).includes('Files')) return
          e.preventDefault()
          e.dataTransfer.dropEffect = 'copy'
        }}
        onDragLeave={(e) => {
          if (view === 'trash' || dragPath || !Array.from(e.dataTransfer.types).includes('Files')) return
          e.preventDefault()
          dragDepthRef.current = Math.max(0, dragDepthRef.current - 1)
          if (dragDepthRef.current === 0) setExternalDragOver(false)
        }}
        onDrop={(e) => {
          if (view === 'trash' || dragPath || !Array.from(e.dataTransfer.types).includes('Files')) return
          e.preventDefault()
          dragDepthRef.current = 0
          setExternalDragOver(false)
          handleHeaderUpload(e.dataTransfer.files)
        }}
        className="relative flex min-w-0 flex-1 flex-col overflow-hidden bg-[var(--bg-app)]/45"
      >
        {externalDragOver && (
          <div className="pointer-events-none absolute inset-3 z-40 flex flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed border-[var(--accent)] bg-[var(--accent-soft)]/85 backdrop-blur-xs">
            <Upload className="h-9 w-9 text-[var(--accent)]" />
            <div className="text-sm font-bold text-[var(--accent)]">
              {tr(`松开鼠标，上传素材至「${currentViewTitle}」`, `Drop files to upload to ${currentViewTitle}`)}
            </div>
          </div>
        )}
        {/* Top Strip + Search + Asset Actions */}
        <header className="glass-topbar flex h-[52px] shrink-0 items-center justify-between gap-2.5 px-4">
          <div className="flex min-w-0 items-center gap-2">
            {sidebarCollapsed && (
              <button
                type="button"
                title={tr('展开侧栏', 'Expand')}
                onClick={() => setSidebarCollapsed(false)}
                className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <PanelLeftOpen className="h-4 w-4" />
              </button>
            )}
            <span className="truncate text-xs font-bold text-[var(--text-primary)]">
              {currentViewTitle}
            </span>
            {view !== 'trash' && (
              <>
                <span className="text-[11px] text-[var(--text-muted)]">·</span>
                <span className="hidden truncate text-xs text-[var(--text-secondary)] md:inline">
                  {isUsingGeminiTts
                    ? tr('Gemini 语音（免开 GPU）', 'Gemini TTS (No GPU)')
                    : isAudio
                      ? activeAudioModel?.name || tr('未选择音频模型', 'No Audio Model')
                      : activeSpec?.name}
                </span>
                <Badge tone={isSelectedMediaInVram ? 'success' : 'warning'}>
                  {isUsingGeminiTts
                    ? state.ai_studio_key_configured
                      ? tr('免卡就绪', 'Ready')
                      : tr('需填 API Key', 'Key Needed')
                    : isSelectedMediaInVram
                      ? tr('GPU 就绪', 'GPU Ready')
                      : tr('未加载', 'Not Loaded')}
                </Badge>
                {!isSelectedMediaInVram && (
                  <button
                    type="button"
                    onClick={async () => {
                      if (isUsingGeminiTts) {
                        if (onOpenSettings) {
                          onOpenSettings('keys_tools')
                        } else {
                          await invokeAction('set_nav_page', { page: 'settings' })
                        }
                        return
                      }
                      await invokeAction('set_model_filter', { filter: isAudio ? 'audio' : 'media' })
                      await invokeAction('set_nav_page', { page: 'cloud_models' })
                    }}
                    className="shrink-0 text-xs font-semibold text-[var(--accent)] hover:underline cursor-pointer"
                  >
                    {isUsingGeminiTts ? tr('去填写 Key →', 'Set API Key →') : tr('去加载 →', 'Load →')}
                  </button>
                )}
              </>
            )}
          </div>

          {/* Search & Type Filter (non-trash) */}
          {view !== 'trash' && (
            <div className="hidden max-w-xs flex-1 items-center gap-1.5 lg:flex">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--text-muted)]" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder={tr('搜索作品或素材...', 'Search media & assets...')}
                  className="h-7.5 w-full rounded-full border border-[var(--border)] bg-[var(--bg-input)] pl-8 pr-6 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
                />
                {searchQuery && (
                  <button
                    type="button"
                    onClick={() => setSearchQuery('')}
                    className="absolute right-2 top-1/2 -translate-y-1/2 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                  >
                    <X className="h-3 w-3" />
                  </button>
                )}
              </div>
              {view !== 'image' && view !== 'video' && view !== 'audio' && (
                <select
                  value={typeFilter}
                  onChange={(e) => setTypeFilter(e.target.value as GalleryTypeFilter)}
                  className="h-7.5 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2 text-[11px] font-medium text-[var(--text-secondary)] outline-none cursor-pointer"
                >
                  <option value="all">{tr('全部类型', 'All')}</option>
                  <option value="image">{tr('图片', 'Images')}</option>
                  <option value="video">{tr('视频', 'Videos')}</option>
                  <option value="audio">{tr('音频', 'Audio')}</option>
                </select>
              )}
            </div>
          )}

          <div className="flex shrink-0 items-center gap-1.5">
            {view === 'trash' ? (
              <>
                {trashItems.length > 0 && (
                  <>
                    <button
                      type="button"
                      onClick={() => {
                        setMultiSelect(!multiSelect)
                        setSelectedKeys([])
                      }}
                      className={`inline-flex h-7 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium cursor-pointer ${
                        multiSelect
                          ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                          : 'border-[var(--border)] bg-[var(--bg-input)] text-[var(--text-primary)] hover:border-[var(--accent)]'
                      }`}
                    >
                      <CheckSquare className="h-3.5 w-3.5" />
                      {multiSelect ? tr('取消多选', 'Done') : tr('多选', 'Select')}
                    </button>
                    {multiSelect && (
                      <>
                        <button
                          type="button"
                          onClick={() =>
                            setSelectedKeys(
                              selectedKeys.length === trashItems.length
                                ? []
                                : trashItems.map((t) => t.trash_id),
                            )
                          }
                          className="inline-flex h-7 items-center rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs font-medium text-[var(--text-secondary)] hover:border-[var(--accent)] cursor-pointer"
                        >
                          {selectedKeys.length === trashItems.length
                            ? tr('取消全选', 'Unselect')
                            : tr('全选', 'Select All')}
                        </button>
                        <button
                          type="button"
                          disabled={selectedKeys.length === 0}
                          onClick={async () => {
                            await invokeAction('restore_trash_media', { trash_ids: selectedKeys })
                            setSelectedKeys([])
                          }}
                          className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--accent)] px-2.5 text-xs font-semibold text-white disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
                        >
                          <RotateCcw className="h-3 w-3" />
                          {tr(`还原 (${selectedKeys.length})`, `Restore (${selectedKeys.length})`)}
                        </button>
                        <button
                          type="button"
                          disabled={selectedKeys.length === 0}
                          onClick={async () => {
                            const ok = await showConfirm({
                              tone: 'danger',
                              title: tr('彻底删除', 'Delete Permanently'),
                              message: tr(
                                `确认彻底删除选中的 ${selectedKeys.length} 项文件？删除后不可恢复。`,
                                `Permanently delete ${selectedKeys.length} item(s)? This cannot be undone.`,
                              ),
                              confirmLabel: tr('删除', 'Delete'),
                            })
                            if (ok) {
                              await invokeAction('delete_trash_permanently', { trash_ids: selectedKeys })
                              setSelectedKeys([])
                            }
                          }}
                          className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--danger)] px-2.5 text-xs font-semibold text-white disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
                        >
                          <Trash2 className="h-3 w-3" />
                          {tr(`彻底删除 (${selectedKeys.length})`, `Delete (${selectedKeys.length})`)}
                        </button>
                      </>
                    )}
                    <button
                      type="button"
                      onClick={async () => {
                        const ok = await showConfirm({
                          tone: 'danger',
                          title: tr('清空回收站', 'Empty Trash'),
                          message: tr(
                            `确认清空回收站中的全部 ${trashItems.length} 项文件？删除后不可恢复。`,
                            `Empty all ${trashItems.length} item(s) in Trash? This cannot be undone.`,
                          ),
                          confirmLabel: tr('清空', 'Empty'),
                        })
                        if (ok) {
                          void invokeAction('empty_trash')
                          setSelectedKeys([])
                          setMultiSelect(false)
                        }
                      }}
                      className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--danger)]/40 bg-[var(--danger-soft)] px-2.5 text-xs font-semibold text-[var(--danger)] hover:bg-[var(--danger)] hover:text-white cursor-pointer"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      {tr('清空回收站', 'Empty Trash')}
                    </button>
                  </>
                )}
              </>
            ) : (
              <>
                <input
                  ref={headerUploadRef}
                  type="file"
                  accept="image/*,video/mp4,video/webm,video/quicktime,.wav,.mp3,.flac,.m4a,.ogg,audio/*"
                  multiple
                  className="hidden"
                  onChange={(e) => {
                    handleHeaderUpload(e.target.files)
                    e.target.value = ''
                  }}
                />
                <button
                  type="button"
                  disabled={uploadingAssets}
                  onClick={() => headerUploadRef.current?.click()}
                  className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--accent)]/45 bg-[var(--accent-soft)] px-2.5 text-xs font-semibold text-[var(--accent)] hover:bg-[var(--accent)] hover:text-white disabled:opacity-50 cursor-pointer"
                >
                  <Upload className="h-3.5 w-3.5" />
                  <span>{uploadingAssets ? tr('上传中...', 'Uploading...') : tr('上传素材', 'Upload')}</span>
                </button>

                {visibleItems.length > 0 && (
                  <>
                    {!multiSelect && activeLibraryItem && (
                      <>
                        <button
                          type="button"
                          onClick={() => openRenameDialog(activeLibraryItem)}
                          className="hidden h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] xl:inline-flex cursor-pointer"
                        >
                          <Pencil className="h-3 w-3" />
                          {tr('重命名', 'Rename')}
                        </button>
                      </>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        setMultiSelect(!multiSelect)
                        setSelectedKeys([])
                        setBatchColOpen(false)
                      }}
                      className={`inline-flex h-7 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium cursor-pointer ${
                        multiSelect
                          ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                          : 'border-[var(--border)] bg-[var(--bg-input)] text-[var(--text-primary)] hover:border-[var(--accent)]'
                      }`}
                    >
                      <CheckSquare className="h-3.5 w-3.5" />
                      {multiSelect ? tr('完成', 'Done') : tr('多选', 'Select')}
                    </button>
                    {multiSelect && (
                      <>
                        <button
                          type="button"
                          onClick={() =>
                            setSelectedKeys(
                              selectedKeys.length === visibleItems.length
                                ? []
                                : visibleItems.map((it) => it.path),
                            )
                          }
                          className="inline-flex h-7 items-center rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2 text-xs font-medium text-[var(--text-secondary)] hover:border-[var(--accent)] cursor-pointer"
                        >
                          {selectedKeys.length === visibleItems.length
                            ? tr('取消全选', 'Unselect')
                            : tr('全选', 'All')}
                        </button>
                        <button
                          type="button"
                          disabled={selectedKeys.length === 0}
                          onClick={() =>
                            invokeAction('update_media_meta', { paths: selectedKeys, category: 'character' })
                          }
                          className="inline-flex h-7 items-center rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] disabled:opacity-40 cursor-pointer"
                        >
                          {tr('设为角色', 'Char')}
                        </button>
                        <button
                          type="button"
                          disabled={selectedKeys.length === 0}
                          onClick={() =>
                            invokeAction('update_media_meta', { paths: selectedKeys, category: 'scene' })
                          }
                          className="inline-flex h-7 items-center rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] disabled:opacity-40 cursor-pointer"
                        >
                          {tr('设为场景', 'Scene')}
                        </button>
                        {collections.length > 0 && (
                          <div className="relative">
                            <button
                              type="button"
                              disabled={selectedKeys.length === 0}
                              onClick={() => setBatchColOpen(!batchColOpen)}
                              className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] disabled:opacity-40 cursor-pointer"
                            >
                              {tr('加入库', 'Add to')}
                              <ChevronDown className="h-3 w-3" />
                            </button>
                            {batchColOpen && (
                              <div className="absolute right-0 top-8 z-30 w-44 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-1 shadow-xl">
                                {collections.map((c) => (
                                  <button
                                    key={c.id}
                                    type="button"
                                    onClick={async () => {
                                      await invokeAction('update_media_meta', {
                                        paths: selectedKeys,
                                        add_collection_id: c.id,
                                      })
                                      setBatchColOpen(false)
                                    }}
                                    className="block w-full truncate rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--text-primary)] hover:bg-[var(--accent-soft)] hover:text-[var(--accent)] cursor-pointer"
                                  >
                                    {c.name}
                                  </button>
                                ))}
                              </div>
                            )}
                          </div>
                        )}
                        <button
                          type="button"
                          disabled={selectedKeys.length === 0}
                          onClick={() =>
                            invokeAction('update_media_meta', {
                              paths: selectedKeys,
                              project_id: view === 'shared' ? activeProjectId : 'shared',
                            })
                          }
                          className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] disabled:opacity-40 cursor-pointer"
                        >
                          <Globe className="h-3 w-3 text-[var(--accent)]" />
                          {view === 'shared' ? tr('移入当前项目', 'Move to Project') : tr('设为公共', 'Share')}
                        </button>
                        <button
                          type="button"
                          disabled={selectedKeys.length === 0}
                          onClick={async () => {
                            await invokeAction('trash_local_media', { paths: selectedKeys })
                            setSelectedKeys([])
                            setMultiSelect(false)
                          }}
                          className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--danger)] px-2.5 text-xs font-semibold text-white disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
                        >
                          <Trash2 className="h-3 w-3" />
                          {tr(`删除 (${selectedKeys.length})`, `Trash (${selectedKeys.length})`)}
                        </button>
                      </>
                    )}
                  </>
                )}

                <div className="relative shrink-0">
                  <button
                    type="button"
                    onClick={() => setPresetOpen(!presetOpen)}
                    className="inline-flex h-7 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
                  >
                    <Sparkles className="h-3.5 w-3.5 text-[var(--accent)]" />
                    {tr('示例模板', 'Presets')}
                    <ChevronDown className="h-3 w-3 text-[var(--text-muted)]" />
                  </button>
                  {presetOpen && (
                    <div
                      onMouseLeave={() => setPresetOpen(false)}
                      className="absolute right-0 top-8 z-30 w-64 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-1.5 shadow-xl"
                    >
                      {mediaPresets.map((tpl) => (
                        <button
                          key={tpl.id}
                          type="button"
                          onClick={() => {
                            setPromptDraft(tpl.visual || '')
                            setSoundDraft(tpl.soundscape || '')
                            setMusicDraft(tpl.music || '')
                            invokeAction('apply_preset', { preset_id: tpl.id })
                            setPresetOpen(false)
                          }}
                          className="block w-full rounded-lg px-2.5 py-1.5 text-left text-xs text-[var(--text-primary)] hover:bg-[var(--accent-soft)] hover:text-[var(--accent)] cursor-pointer"
                        >
                          {tpl.title}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </>
            )}
          </div>
        </header>

        {/* Immersive Flow Media Grid */}
        <div className="min-h-0 flex-1 overflow-y-auto p-4 pb-52">
          {view === 'trash' ? (
            trashItems.length === 0 ? (
              <div className="flex h-full min-h-[280px] flex-col items-center justify-center gap-2.5 text-center">
                <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--bg-subtle)] text-[var(--text-muted)]">
                  <Trash2 className="h-6 w-6" />
                </div>
                <div className="text-sm font-bold text-[var(--text-primary)]">
                  {tr('回收站为空', 'Trash is Empty')}
                </div>
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-3.5 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 2xl:grid-cols-7">
                {trashItems.map((item) => {
                  const checked = selectedKeySet.has(item.trash_id)
                  return (
                    <div
                      key={item.trash_id}
                      onClick={() => {
                        if (multiSelect) toggleSelectKey(item.trash_id)
                      }}
                      className={`group relative flex aspect-[4/5] flex-col overflow-hidden rounded-2xl border bg-[var(--bg-card)] text-left transition-all ${
                        checked
                          ? 'border-[var(--accent)] ring-2 ring-[var(--accent)]/30'
                          : 'border-[var(--border)]'
                      } ${multiSelect ? 'cursor-pointer' : ''}`}
                    >
                      <div className="relative min-h-0 flex-1 w-full overflow-hidden bg-slate-900">
                        {item.is_image ? (
                          <img src={item.url} alt={item.filename} className="h-full w-full object-cover opacity-85" />
                        ) : item.is_audio ? (
                          <div className="flex h-full w-full flex-col items-center justify-center gap-2 bg-[var(--bg-subtle)] p-3 text-[var(--accent)]">
                            <Music className="h-8 w-8 opacity-85" />
                            <span className="rounded-md bg-[var(--bg-card)] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[var(--text-secondary)]">
                              {(item.filename.split('.').pop() || 'AUDIO').toUpperCase()}
                            </span>
                          </div>
                        ) : (
                          <>
                            <video
                              src={item.url}
                              muted
                              preload="metadata"
                              className="h-full w-full object-cover opacity-85"
                            />
                          </>
                        )}
                        {multiSelect ? (
                          <span
                            className={`absolute left-2 top-2 flex h-5 w-5 items-center justify-center rounded-md border ${
                              checked
                                ? 'border-[var(--accent)] bg-[var(--accent)] text-white'
                                : 'border-white/70 bg-black/45 text-transparent'
                            }`}
                          >
                            <Check className="h-3.5 w-3.5" />
                          </span>
                        ) : (
                          <div className="absolute right-2 bottom-2 flex items-center gap-1 opacity-0 transition-opacity group-hover:opacity-100">
                            <button
                              type="button"
                              title={tr('还原', 'Restore')}
                              onClick={(e) => {
                                e.stopPropagation()
                                invokeAction('restore_trash_media', { trash_ids: [item.trash_id] })
                              }}
                              className="flex h-7 items-center gap-1 rounded-lg bg-[var(--accent)] px-2 text-[11px] font-semibold text-white shadow hover:bg-[var(--accent-hover)] cursor-pointer"
                            >
                              <RotateCcw className="h-3 w-3" />
                              {tr('还原', 'Restore')}
                            </button>
                            <button
                              type="button"
                              title={tr('彻底删除', 'Delete Permanently')}
                              onClick={async (e) => {
                                e.stopPropagation()
                                const ok = await showConfirm({
                                  tone: 'danger',
                                  title: tr('彻底删除', 'Delete Permanently'),
                                  message: tr(
                                    `确认彻底删除「${item.filename}」？`,
                                    `Permanently delete '${item.filename}'?`,
                                  ),
                                  confirmLabel: tr('删除', 'Delete'),
                                })
                                if (ok) {
                                  void invokeAction('delete_trash_permanently', {
                                    trash_ids: [item.trash_id],
                                  })
                                }
                              }}
                              className="flex h-7 w-7 items-center justify-center rounded-lg bg-black/75 text-red-400 hover:bg-[var(--danger)] hover:text-white cursor-pointer"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        )}
                      </div>
                      <div className="flex shrink-0 items-center justify-between gap-1.5 border-t border-[var(--border)] bg-[var(--bg-card)] px-2.5 py-2">
                        <span className="truncate text-[11px] font-medium text-[var(--text-primary)]">
                          {item.filename}
                        </span>
                        <span className="shrink-0 font-mono text-[10px] text-[var(--text-muted)]">
                          {item.size_mb.toFixed(1)}M
                        </span>
                      </div>
                    </div>
                  )
                })}
              </div>
            )
          ) : visibleItems.length === 0 && !state.is_generating ? (
            <div className="flex h-full min-h-[280px] flex-col items-center justify-center">
              {searchQuery.trim() ? (
                <div className="text-xs font-medium text-[var(--text-muted)]">
                  {tr('未找到匹配的媒体或素材', 'No matching media or assets')}
                </div>
              ) : (
                <div
                  onClick={() => headerUploadRef.current?.click()}
                  className="flex cursor-pointer flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed border-[var(--border-strong)] bg-[var(--bg-card)]/65 px-10 py-9 text-center transition-colors hover:border-[var(--accent)] hover:bg-[var(--accent-soft)]/35"
                >
                  <button
                    type="button"
                    disabled={uploadingAssets}
                    onClick={(e) => {
                      e.stopPropagation()
                      headerUploadRef.current?.click()
                    }}
                    className="inline-flex h-11 items-center gap-2 rounded-xl bg-[var(--accent)] px-6 text-sm font-semibold text-white shadow-md transition-colors hover:bg-[var(--accent-hover)] disabled:opacity-50 cursor-pointer"
                  >
                    <Upload className="h-4.5 w-4.5" />
                    <span>{uploadingAssets ? tr('正在上传...', 'Uploading...') : tr('上传素材', 'Upload Assets')}</span>
                  </button>
                  <div className="text-xs text-[var(--text-muted)]">
                    {tr('拖拽图片、视频或音频至此处', 'Drop images, videos, or audio here')}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3.5 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 2xl:grid-cols-7">
              {state.is_generating && (
                <div className="flex aspect-[4/5] flex-col items-center justify-center gap-2.5 rounded-2xl border border-[var(--accent)]/45 bg-[var(--accent-soft)]/70 p-4 text-center">
                  <Sparkles className="h-6 w-6 animate-pulse text-[var(--accent)]" />
                  <div className="font-mono text-sm font-bold text-[var(--accent)]">
                    {Math.round(state.progress_value * 100)}%
                  </div>
                  <div className="text-[11px] text-[var(--text-secondary)]">
                    {tr('云端渲染中', 'Rendering')} · {state.current_job_elapsed.toFixed(1)}s
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-card)]">
                    <div
                      className="h-full bg-[var(--accent)] transition-all"
                      style={{ width: `${Math.max(6, Math.round(state.progress_value * 100))}%` }}
                    />
                  </div>
                </div>
              )}

              {visibleItems.map((item) => {
                const selected = item.path === state.current_media_path
                const checked = selectedKeySet.has(item.path)
                const isDragTarget = dragOverPath === item.path && dragPath !== item.path
                const isMenuOpen = metaMenuPath === item.path
                return (
                  <div
                    key={item.path}
                    role="button"
                    tabIndex={0}
                    draggable={!multiSelect}
                    onDragStart={(e) => {
                      if (multiSelect) return
                      setDragPath(item.path)
                      e.dataTransfer.effectAllowed = 'move'
                      e.dataTransfer.setData('text/plain', item.path)
                    }}
                    onDragOver={(e) => {
                      if (multiSelect || !dragPath) return
                      e.preventDefault()
                      e.dataTransfer.dropEffect = 'move'
                      if (dragOverPath !== item.path) setDragOverPath(item.path)
                    }}
                    onDragLeave={() => {
                      if (dragOverPath === item.path) setDragOverPath(null)
                    }}
                    onDrop={(e) => {
                      if (multiSelect || !dragPath) return
                      e.preventDefault()
                      handleDropReorder(item.path)
                    }}
                    onDragEnd={() => {
                      setDragPath(null)
                      setDragOverPath(null)
                    }}
                    onClick={() => {
                      if (multiSelect) {
                        toggleSelectKey(item.path)
                        return
                      }
                      invokeAction('select_local_media', { path: item.path })
                      setLightboxItem(item)
                    }}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        if (multiSelect) {
                          toggleSelectKey(item.path)
                        } else {
                          invokeAction('select_local_media', { path: item.path })
                          setLightboxItem(item)
                        }
                      }
                    }}
                    className={`group relative flex aspect-[4/5] flex-col overflow-visible rounded-2xl bg-[var(--bg-card)] text-left shadow-[var(--shadow-card)] transition-all duration-150 hover:-translate-y-0.5 hover:shadow-[var(--shadow-card-hover)] cursor-pointer ${
                      isDragTarget
                        ? 'ring-2 ring-[var(--accent)] scale-[1.02] shadow-[var(--shadow-card-hover)]'
                        : (multiSelect ? checked : selected)
                          ? 'ring-2 ring-[var(--accent)] shadow-[var(--shadow-card-hover)]'
                          : ''
                    }`}
                  >
                    <div className="relative min-h-0 flex-1 w-full overflow-hidden rounded-t-2xl bg-slate-900">
                      {item.is_image ? (
                        <img
                          src={item.url}
                          alt={item.filename}
                          draggable={false}
                          className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.03]"
                        />
                      ) : item.is_audio ? (
                        <div className="flex h-full w-full flex-col items-center justify-center gap-3 bg-[var(--bg-subtle)] p-3 text-center">
                          <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] text-[var(--accent)] shadow-xs">
                            <Music className="h-6 w-6" />
                          </div>
                          <div
                            onClick={(e) => e.stopPropagation()}
                            className="w-full"
                          >
                            <audio
                              src={item.url}
                              controls
                              preload="metadata"
                              className="h-7 w-full"
                            />
                          </div>
                        </div>
                      ) : (
                        <>
                          <video
                            src={item.url}
                            muted
                            preload="metadata"
                            onMouseEnter={(e) => {
                              e.currentTarget.play().catch(() => undefined)
                            }}
                            onMouseLeave={(e) => {
                              e.currentTarget.pause()
                              e.currentTarget.currentTime = 0
                            }}
                            className="h-full w-full object-cover"
                          />
                          <span className="absolute left-2 top-2 flex h-6 w-6 items-center justify-center rounded-full bg-black/55 text-white backdrop-blur-xs">
                            <Play className="h-3 w-3 fill-current" />
                          </span>
                        </>
                      )}

                      {/* Category / Upload Badge */}
                      {(item.category !== 'none' || item.is_uploaded) && (
                        <div className={`absolute ${item.is_image || item.is_audio ? 'left-2 top-2' : 'left-9 top-2'} flex items-center gap-1`}>
                          {item.category === 'character' && (
                            <span className="rounded-md bg-[var(--accent)]/90 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                              {tr('角色', 'Char')}
                            </span>
                          )}
                          {item.category === 'scene' && (
                            <span className="rounded-md bg-[var(--success)]/90 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                              {tr('场景', 'Scene')}
                            </span>
                          )}
                          {item.is_uploaded && item.category === 'none' && (
                            <span className="rounded-md bg-black/60 px-1.5 py-0.5 text-[10px] font-medium text-white">
                              {tr('上传', 'Upload')}
                            </span>
                          )}
                        </div>
                      )}

                      {multiSelect ? (
                        <span
                          className={`absolute left-2 bottom-2 flex h-5 w-5 items-center justify-center rounded-md border ${
                            checked
                              ? 'border-[var(--accent)] bg-[var(--accent)] text-white'
                              : 'border-white/80 bg-black/45 text-transparent'
                          }`}
                        >
                          <Check className="h-3.5 w-3.5" />
                        </span>
                      ) : (
                        <div className="absolute inset-x-1.5 bottom-1.5 flex flex-wrap items-center justify-end gap-1 opacity-0 transition-opacity group-hover:opacity-100">
                          <button
                            type="button"
                            title={
                              isIngredientsMode
                                ? tr('添加到提示素材', 'Add to Prompt')
                                : tr('设为首帧 / 参考图', 'Use as Start Frame / Ref')
                            }
                            onClick={(e) => {
                              e.stopPropagation()
                              addItemToPromptOrSlot(item)
                            }}
                            className="flex h-6.5 items-center gap-0.5 rounded-lg bg-[var(--accent)]/90 px-1.5 text-[10px] font-semibold text-white hover:bg-[var(--accent)] cursor-pointer"
                          >
                            <Plus className="h-3 w-3" />
                            <span>{tr('提示', 'Use')}</span>
                          </button>
                          <button
                            type="button"
                            title={tr('打开目录', 'Open Folder')}
                            aria-label={tr('打开目录', 'Open Folder')}
                            onClick={(e) => {
                              e.stopPropagation()
                              invokeAction('reveal_file', { path: item.path })
                            }}
                            className="flex h-6.5 w-6.5 items-center justify-center rounded-lg bg-black/75 text-white hover:bg-[var(--accent)] cursor-pointer"
                          >
                            <FolderOpen className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            title={tr('分类与加入库', 'Tag & Collections')}
                            onClick={(e) => {
                              e.stopPropagation()
                              setMetaMenuPath(isMenuOpen ? null : item.path)
                            }}
                            className="flex h-6.5 w-6.5 items-center justify-center rounded-lg bg-black/75 text-white hover:bg-[var(--accent)] cursor-pointer"
                          >
                            <Tag className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            title={tr('重命名', 'Rename')}
                            onClick={(e) => {
                              e.stopPropagation()
                              invokeAction('select_local_media', { path: item.path })
                              openRenameDialog(item)
                            }}
                            className="flex h-6.5 w-6.5 items-center justify-center rounded-lg bg-black/75 text-white hover:bg-[var(--accent)] cursor-pointer"
                          >
                            <Pencil className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            title={tr('移入回收站', 'Move to Trash')}
                            onClick={(e) => {
                              e.stopPropagation()
                              invokeAction('trash_local_media', { paths: [item.path] })
                            }}
                            className="flex h-6.5 w-6.5 items-center justify-center rounded-lg bg-black/75 text-red-300 hover:bg-[var(--danger)] hover:text-white cursor-pointer"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      )}
                    </div>

                    {/* Card Tag & Collection Quick Menu */}
                    {isMenuOpen && (
                      <div
                        onClick={(e) => e.stopPropagation()}
                        className="absolute right-2 bottom-9 z-30 w-44 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-1.5 shadow-2xl"
                      >
                        <div className="px-2 py-1 text-[10px] font-semibold uppercase text-[var(--text-muted)]">
                          {tr('素材分类', 'Category')}
                        </div>
                        {(
                          [
                            { id: 'character', label: tr('角色', 'Character') },
                            { id: 'scene', label: tr('场景', 'Scene') },
                            { id: 'none', label: tr('未分类', 'None') },
                          ] as const
                        ).map((opt) => (
                          <button
                            key={opt.id}
                            type="button"
                            onClick={() => {
                              invokeAction('update_media_meta', { paths: [item.path], category: opt.id })
                              setMetaMenuPath(null)
                            }}
                            className="flex w-full items-center justify-between rounded-lg px-2 py-1 text-xs text-[var(--text-primary)] hover:bg-[var(--accent-soft)] cursor-pointer"
                          >
                            <span>{opt.label}</span>
                            {item.category === opt.id && <Check className="h-3 w-3 text-[var(--accent)]" />}
                          </button>
                        ))}
                        <div className="my-1 border-t border-[var(--border)]" />
                        <button
                          type="button"
                          onClick={() => {
                            invokeAction('update_media_meta', {
                              paths: [item.path],
                              project_id: item.project_id === 'shared' ? activeProjectId : 'shared',
                            })
                            setMetaMenuPath(null)
                          }}
                          className="flex w-full items-center justify-between rounded-lg px-2 py-1 text-xs font-medium text-[var(--accent)] hover:bg-[var(--accent-soft)] cursor-pointer"
                        >
                          <span>
                            {item.project_id === 'shared'
                              ? tr('移入当前项目', 'Move to Current Project')
                              : tr('设为跨项目公共素材', 'Share Across Projects')}
                          </span>
                          <Globe className="h-3 w-3" />
                        </button>
                        {collections.length > 0 && (
                          <>
                            <div className="my-1 border-t border-[var(--border)]" />
                            <div className="px-2 py-1 text-[10px] font-semibold uppercase text-[var(--text-muted)]">
                              {tr('所属库', 'Collections')}
                            </div>
                            {collections.map((c) => {
                              const inCol = item.collections?.includes(c.id)
                              return (
                                <button
                                  key={c.id}
                                  type="button"
                                  onClick={() => {
                                    invokeAction('update_media_meta', {
                                      paths: [item.path],
                                      ...(inCol ? { remove_collection_id: c.id } : { add_collection_id: c.id }),
                                    })
                                    setMetaMenuPath(null)
                                  }}
                                  className="flex w-full items-center justify-between rounded-lg px-2 py-1 text-xs text-[var(--text-primary)] hover:bg-[var(--accent-soft)] cursor-pointer"
                                >
                                  <span className="truncate">{c.name}</span>
                                  {inCol && <Check className="h-3 w-3 text-[var(--accent)]" />}
                                </button>
                              )
                            })}
                          </>
                        )}
                      </div>
                    )}

                    <div className="flex shrink-0 items-center justify-between gap-1.5 rounded-b-2xl border-t border-[var(--border)] bg-[var(--bg-card)] px-2.5 py-2">
                      <span className="truncate text-[11px] font-medium text-[var(--text-primary)]">
                        {item.filename}
                      </span>
                      {item.elapsed_seconds !== null && (
                        <span className="shrink-0 font-mono text-[10px] text-[var(--text-muted)]">
                          {item.elapsed_seconds.toFixed(1)}s
                        </span>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>

        {/* ── FLOW FLOATING COMPOSER DOCK + POPOVER SETTINGS ── */}
        {view !== 'trash' && (
          <>
            {popoverOpen && (
              <div
                onClick={() => setPopoverOpen(false)}
                className="fixed inset-0 z-20"
              />
            )}
            <div className="pointer-events-none absolute inset-x-0 bottom-3 z-30 flex justify-center px-4">
              <div className="pointer-events-auto relative w-full max-w-2xl rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-card)]/95 p-3 shadow-2xl backdrop-blur-md">
                {/* Upward Flow Settings Popover */}
                {popoverOpen && (
                  <div
                    ref={popoverRef}
                    className={`anim-pop-up absolute bottom-[calc(100%+10px)] right-0 z-40 rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] p-4 shadow-2xl ${
                      isUsingGeminiTts ? 'w-[420px] max-w-[92vw]' : 'w-full max-w-md'
                    }`}
                  >
                    <div className="flex flex-col gap-3">
                      {/* 1. Image vs Video vs Audio Switch */}
                      <div className="grid grid-cols-3 gap-1.5 rounded-xl bg-[var(--bg-subtle)] p-1">
                        <button
                          type="button"
                          onClick={() => {
                            setAudioModeActive(false)
                            if (imageModels[0]) {
                              invokeAction('select_studio_model', { model_id: imageModels[0].id })
                            }
                          }}
                          className={`flex h-8 items-center justify-center gap-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                            isImage
                              ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                              : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                          }`}
                        >
                          <ImageIcon className="h-3.5 w-3.5" />
                          {tr('图片', 'Image')}
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setAudioModeActive(false)
                            if (videoModels[0]) {
                              invokeAction('select_studio_model', { model_id: videoModels[0].id })
                            }
                          }}
                          className={`flex h-8 items-center justify-center gap-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                            isVideo
                              ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                              : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                          }`}
                        >
                          <Video className="h-3.5 w-3.5" />
                          {tr('视频', 'Video')}
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setAudioModeActive(true)
                          }}
                          className={`flex h-8 items-center justify-center gap-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                            isAudio
                              ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                              : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                          }`}
                        >
                          <Music className="h-3.5 w-3.5" />
                          {tr('音频', 'Audio')}
                        </button>
                      </div>

                      {isAudio ? (
                        <>
                          {/* Audio Sub-type Switch */}
                          <div className="grid grid-cols-3 gap-1.5 rounded-xl bg-[var(--bg-subtle)] p-1">
                            {(
                              [
                                { id: 'tts' as AudioSubTab, label: tr('语音配音', 'Speech'), icon: <Mic className="h-3.5 w-3.5" /> },
                                { id: 'music' as AudioSubTab, label: tr('音乐配乐', 'Music'), icon: <Music className="h-3.5 w-3.5" /> },
                                { id: 'sfx' as AudioSubTab, label: tr('环境音效', 'SFX'), icon: <Volume2 className="h-3.5 w-3.5" /> },
                              ] as const
                            ).map((tab) => (
                              <button
                                key={tab.id}
                                type="button"
                                onClick={() => {
                                  setAudioSubTab(tab.id)
                                  const pool =
                                    tab.id === 'tts'
                                      ? audioTtsModels
                                      : tab.id === 'music'
                                        ? audioMusicModels
                                        : audioSfxModels
                                  const preferred =
                                    pool.find((m) => state.loaded_model_ids.includes(m.id)) || pool[0]
                                  if (preferred && (tab.id !== 'tts' || ttsEngine === 'cloud')) {
                                    invokeAction('select_studio_model', { model_id: preferred.id })
                                  }
                                }}
                                className={`flex h-8 items-center justify-center gap-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                                  audioSubTab === tab.id
                                    ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                                    : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                                }`}
                              >
                                {tab.icon}
                                <span>{tab.label}</span>
                              </button>
                            ))}
                          </div>

                          {audioSubTab === 'tts' && (
                            <>
                              <div className="grid grid-cols-2 gap-1.5 rounded-xl bg-[var(--bg-subtle)] p-1">
                                <button
                                  type="button"
                                  onClick={() => setTtsEngine('gemini_tts')}
                                  className={`flex h-8 items-center justify-center rounded-lg px-2 text-xs font-semibold cursor-pointer ${
                                    ttsEngine === 'gemini_tts'
                                      ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                                      : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                                  }`}
                                >
                                  {tr('Gemini 语音（免开 GPU）', 'Gemini TTS (No GPU)')}
                                </button>
                                <button
                                  type="button"
                                  onClick={() => {
                                    setTtsEngine('cloud')
                                    const pref =
                                      audioTtsModels.find((m) => state.loaded_model_ids.includes(m.id)) ||
                                      audioTtsModels[0]
                                    if (pref) invokeAction('select_studio_model', { model_id: pref.id })
                                  }}
                                  className={`flex h-8 items-center justify-center rounded-lg px-2 text-xs font-semibold cursor-pointer ${
                                    ttsEngine === 'cloud'
                                      ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                                      : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                                  }`}
                                >
                                  {tr('云端音色 / 克隆', 'Cloud / Clone')}
                                </button>
                              </div>

                              {ttsEngine === 'gemini_tts' ? (
                                <div className="flex flex-col gap-2.5">
                                  <div>
                                    <div className="mb-1 text-[11px] font-medium text-[var(--text-muted)]">
                                      {tr('语音模型', 'Speech Model')}
                                    </div>
                                    <Select
                                      value={state.audio_gemini_model || 'gemini-3.8-flash-tts'}
                                      onChange={(val) =>
                                        invokeAction('set_audio_params', { audio_gemini_model: val })
                                      }
                                      options={(state.gemini_tts_models || []).map((m) => ({
                                        value: m.id,
                                        label: tr(m.label_zh || '', m.label_en || ''),
                                      }))}
                                    />
                                  </div>
                                  <div>
                                    <div className="mb-1 flex items-center justify-between">
                                      <span className="text-[11px] font-medium text-[var(--text-muted)]">
                                        {tr('音色选择', 'Voice')}
                                      </span>
                                      <span className="text-[10.5px] text-[var(--text-muted)]">
                                        {geminiCustomVoices.length > 0
                                          ? tr(
                                              `${geminiCustomVoices.length} 个预设 · ${geminiVoices.length} 个官方音色`,
                                              `${geminiCustomVoices.length} presets · ${geminiVoices.length} voices`,
                                            )
                                          : tr(
                                              `共 ${geminiVoices.length} 个官方音色`,
                                              `${geminiVoices.length} official voices`,
                                            )}
                                      </span>
                                    </div>
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setPopoverOpen(false)
                                        setVoicePickerOpen(true)
                                      }}
                                      className="flex w-full items-center gap-2.5 rounded-xl border border-[var(--border)] bg-[var(--bg-input)] px-3 py-2 text-left transition-colors hover:border-[var(--accent)] cursor-pointer"
                                    >
                                      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[var(--accent-soft)] text-[var(--accent)]">
                                        <AudioLines className="h-4 w-4" />
                                      </div>
                                      <div className="min-w-0 flex-1">
                                        <div className="flex items-center gap-1.5">
                                          <span className="truncate text-xs font-semibold text-[var(--text-primary)]">
                                            {activeGeminiCustomVoice
                                              ? activeGeminiCustomVoice.name
                                              : state.audio_gemini_voice || 'Kore'}
                                          </span>
                                          {activeGeminiCustomVoice && (
                                            <span className="shrink-0 rounded-full bg-[var(--seg-bg)] px-1.5 py-0.2 text-[10px] font-medium text-[var(--text-secondary)]">
                                              {activeGeminiCustomVoice.base_voice}
                                            </span>
                                          )}
                                          {activeGeminiCustomVoice?.cloud_voice_id && (
                                            <span className="shrink-0 rounded-full bg-[var(--accent-soft)] px-1.5 py-0.2 text-[10px] font-semibold text-[var(--accent)]">
                                              {tr('云端专属', 'Cloud')}
                                            </span>
                                          )}
                                        </div>
                                        <div className="truncate text-[11px] text-[var(--text-muted)]">
                                          {activeGeminiCustomVoice && activeGeminiCustomVoice.style_instruct.trim()
                                            ? activeGeminiCustomVoice.style_instruct.trim()
                                            : activeGeminiVoiceSpec
                                              ? tr(activeGeminiVoiceSpec.label_zh || '', activeGeminiVoiceSpec.label_en || '')
                                              : tr('点击打开音色面板与试听', 'Click to browse & preview voices')}
                                        </div>
                                      </div>
                                      <span className="flex shrink-0 items-center gap-0.5 text-[11px] font-medium text-[var(--text-secondary)]">
                                        {tr('试听与全部', 'Browse')}
                                        <ChevronRight className="h-3.5 w-3.5" />
                                      </span>
                                    </button>
                                  </div>
                                  <div>
                                    <div className="mb-1 flex items-center justify-between gap-2">
                                      <span className="text-[11px] font-medium text-[var(--text-muted)]">
                                        {tr('语气与节奏说明（选填）', 'Tone & Pacing (Optional)')}
                                      </span>
                                      <div className="flex items-center gap-2">
                                        <span className="font-mono text-[10px] text-[var(--text-muted)]">
                                          {instructVal.length} / 2000
                                        </span>
                                        <button
                                          type="button"
                                          onClick={() => {
                                            setPopoverOpen(false)
                                            setVoicePickerOpen(true)
                                          }}
                                          className="text-[10.5px] font-medium text-[var(--accent)] hover:underline cursor-pointer"
                                        >
                                          {tr('试听 / 存预设', 'Preview / Save')}
                                        </button>
                                      </div>
                                    </div>
                                    <textarea
                                      rows={4}
                                      maxLength={2000}
                                      value={instructVal}
                                      onChange={(e) => setInstructDraft(e.target.value)}
                                      onBlur={() => {
                                        invokeAction('set_audio_params', { audio_instruct: instructDraft })
                                      }}
                                      placeholder={tr(
                                        '请描述语气、情绪、语速和停顿节奏，例如：温柔沉稳的纪录片旁白，语速偏慢，关键结论处略作停顿，整体自然克制…',
                                        'Describe tone, pacing, warmth, pauses, or narrative delivery…',
                                      )}
                                      className="min-h-[96px] w-full resize-y rounded-xl border border-[var(--border)] bg-[var(--bg-input)] px-3 py-2 text-xs leading-relaxed outline-none focus:border-[var(--accent)]"
                                    />
                                  </div>
                                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)]/80 px-3 py-1.5 text-[11px] text-[var(--text-secondary)]">
                                    <span className="truncate">
                                      {tr(
                                        `本机今日 ${geminiUsage?.day_requests || 0} 次`,
                                        `Today: ${geminiUsage?.day_requests || 0} req`,
                                      )}
                                      {(geminiUsage?.month_cost_usd || 0) > 0 &&
                                        tr(
                                          ` · 本月约 ${formatUsdCost(geminiUsage?.month_cost_usd || 0)}`,
                                          ` · Month ~${formatUsdCost(geminiUsage?.month_cost_usd || 0)}`,
                                        )}
                                      {rateLimitRemainingSec > 0 &&
                                        tr(
                                          ` · 重置 ${formatCountdownHms(rateLimitRemainingSec)}`,
                                          ` · Reset ${formatCountdownHms(rateLimitRemainingSec)}`,
                                        )}
                                    </span>
                                    <button
                                      type="button"
                                      onClick={() =>
                                        invokeAction('open_url', { url: 'https://aistudio.google.com/billing' })
                                      }
                                      className="inline-flex shrink-0 items-center gap-0.5 font-medium text-[var(--accent)] hover:underline cursor-pointer"
                                    >
                                      <span>{tr('配额与账单', 'Quota & Billing')}</span>
                                      <ExternalLink className="h-3 w-3" />
                                    </button>
                                  </div>
                                  {!state.ai_studio_key_configured && (
                                    <div className="flex items-center justify-between rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)] px-3 py-2 text-[11px] text-[var(--text-secondary)]">
                                      <span>{tr('需先填写 Gemini API Key 才可直接使用', 'Gemini API Key required')}</span>
                                      <button
                                        type="button"
                                        onClick={() => {
                                          setPopoverOpen(false)
                                          if (onOpenSettings) onOpenSettings('keys_tools')
                                          else invokeAction('set_nav_page', { page: 'settings' })
                                        }}
                                        className="font-semibold text-[var(--accent)] hover:underline cursor-pointer"
                                      >
                                        {tr('去填写 →', 'Set Key →')}
                                      </button>
                                    </div>
                                  )}
                                </div>
                              ) : (
                                <div className="flex flex-col gap-2">
                                  <div>
                                    <div className="mb-1 text-[11px] font-medium text-[var(--text-muted)]">
                                      {tr('云端语音模型', 'Cloud Speech Model')}
                                    </div>
                                    <Select
                                      value={activeAudioModel?.id || ''}
                                      onChange={(val) => invokeAction('select_studio_model', { model_id: val })}
                                      options={audioTtsModels.map((m) => ({
                                        value: m.id,
                                        label: state.loaded_model_ids.includes(m.id)
                                          ? `${m.name} · ${tr('GPU 就绪', 'GPU Ready')}`
                                          : m.name,
                                      }))}
                                    />
                                  </div>
                                  {isAudioCloneMode && (
                                    <div>
                                      <div className="mb-1 flex items-center justify-between gap-2">
                                        <span className="text-[11px] font-medium text-[var(--text-muted)]">
                                          {tr('我的克隆音色', 'My Clone Voices')}
                                        </span>
                                        <span className="text-[10.5px] text-[var(--text-muted)]">
                                          {cloneVoicePresets.length > 0
                                            ? tr(`${cloneVoicePresets.length} 个已存音色`, `${cloneVoicePresets.length} saved`)
                                            : tr('点击保存常用音色', 'Save reusable voices')}
                                        </span>
                                      </div>
                                      <button
                                        type="button"
                                        onClick={() => {
                                          setPopoverOpen(false)
                                          setClonePickerDraftAudio(null)
                                          setClonePickerOpen(true)
                                        }}
                                        className="flex w-full items-center gap-2.5 rounded-xl border border-[var(--border)] bg-[var(--bg-input)] px-3 py-2 text-left transition-colors hover:border-[var(--accent)] cursor-pointer"
                                      >
                                        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[var(--accent-soft)] text-[var(--accent)]">
                                          <AudioLines className="h-4 w-4" />
                                        </div>
                                        <div className="min-w-0 flex-1">
                                          <div className="flex items-center gap-1.5">
                                            <span className="truncate text-xs font-semibold text-[var(--text-primary)]">
                                              {activeCloneVoice
                                                ? activeCloneVoice.name
                                                : tr('未选择克隆音色', 'No clone voice selected')}
                                            </span>
                                            {activeCloneVoice && (
                                              <span className="shrink-0 rounded-full bg-[var(--seg-bg)] px-1.5 py-0.2 text-[10px] font-medium text-[var(--text-secondary)]">
                                                {tr('已保存', 'Saved')}
                                              </span>
                                            )}
                                          </div>
                                          <div className="truncate text-[11px] text-[var(--text-muted)]">
                                            {activeCloneVoice
                                              ? activeCloneVoice.notes.trim() || activeCloneVoice.ref_filename
                                              : tr('点击打开面板选取或上传参考样音', 'Browse, upload, or save clone voices')}
                                          </div>
                                        </div>
                                        <span className="flex shrink-0 items-center gap-0.5 text-[11px] font-medium text-[var(--text-secondary)]">
                                          {tr('管理与全部', 'Manage')}
                                          <ChevronRight className="h-3.5 w-3.5" />
                                        </span>
                                      </button>
                                    </div>
                                  )}
                                  {isChatterboxModel ? (
                                    <div className="grid grid-cols-2 gap-3 pt-0.5">
                                      <div>
                                        <div className="mb-1 flex items-center justify-between text-[11px] font-medium text-[var(--text-muted)]">
                                          <span>{tr('情绪张力', 'Expressiveness')}</span>
                                          <span className="font-mono text-[var(--text-primary)]">
                                            {(state.audio_exaggeration ?? 0.5).toFixed(2)}
                                          </span>
                                        </div>
                                        <input
                                          type="range"
                                          min={0}
                                          max={1.5}
                                          step={0.05}
                                          value={state.audio_exaggeration ?? 0.5}
                                          onChange={(e) =>
                                            invokeAction('set_audio_params', {
                                              audio_exaggeration: Number(e.target.value),
                                            })
                                          }
                                          className="h-1.5 w-full cursor-pointer accent-[var(--accent)]"
                                        />
                                      </div>
                                      <div>
                                        <div className="mb-1 flex items-center justify-between text-[11px] font-medium text-[var(--text-muted)]">
                                          <span>{tr('节奏控制', 'Pace (CFG)')}</span>
                                          <span className="font-mono text-[var(--text-primary)]">
                                            {(state.audio_pace_cfg ?? 0.5).toFixed(2)}
                                          </span>
                                        </div>
                                        <input
                                          type="range"
                                          min={0.1}
                                          max={1.0}
                                          step={0.05}
                                          value={state.audio_pace_cfg ?? 0.5}
                                          onChange={(e) =>
                                            invokeAction('set_audio_params', {
                                              audio_pace_cfg: Number(e.target.value),
                                            })
                                          }
                                          className="h-1.5 w-full cursor-pointer accent-[var(--accent)]"
                                        />
                                        <div className="mt-1 text-[10.5px] leading-tight text-[var(--text-muted)]">
                                          {tr('数值越高越贴合原声韵律（推荐 0.50）', 'Higher follows sample cadence closely (~0.50)')}
                                        </div>
                                      </div>
                                    </div>
                                  ) : (
                                    <>
                                      <div className="grid grid-cols-2 gap-2">
                                        <div>
                                          <div className="mb-1 text-[11px] font-medium text-[var(--text-muted)]">
                                            {tr('语种', 'Language')}
                                          </div>
                                          <Select
                                            value={state.audio_language || 'Auto'}
                                            onChange={(val) =>
                                              invokeAction('set_audio_params', { audio_language: val })
                                            }
                                            options={QWEN_TTS_LANGUAGES.map((l) => ({
                                              value: l.id,
                                              label: tr(l.zh, l.en),
                                            }))}
                                          />
                                        </div>
                                        {!isAudioCloneMode && (
                                          <div>
                                            <div className="mb-1 text-[11px] font-medium text-[var(--text-muted)]">
                                              {tr('预置音色', 'Speaker')}
                                            </div>
                                            <Select
                                              value={state.audio_voice || 'Vivian'}
                                              onChange={(val) =>
                                                invokeAction('set_audio_params', { audio_voice: val })
                                              }
                                              options={QWEN_TTS_VOICES.map((v) => ({ value: v, label: v }))}
                                            />
                                          </div>
                                        )}
                                      </div>
                                      <div>
                                        <div className="mb-1 text-[11px] font-medium text-[var(--text-muted)]">
                                          {isAudioCloneMode
                                            ? tr('参考音频里的原台词（选填，填写更稳）', 'Reference Audio Transcript (Optional)')
                                            : tr('语气指令（选填，例如：开心轻快）', 'Style Instruction (Optional)')}
                                        </div>
                                        {isAudioCloneMode ? (
                                          <input
                                            type="text"
                                            value={refTextVal}
                                            onChange={(e) => setRefTextDraft(e.target.value)}
                                            onBlur={() => {
                                              invokeAction('set_audio_params', { audio_ref_text: refTextDraft })
                                            }}
                                            placeholder={tr('填写参考音频原本说的那句话（留空也可克隆）', 'Transcript of reference clip (optional)')}
                                            className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs outline-none focus:border-[var(--accent)]"
                                          />
                                        ) : (
                                          <input
                                            type="text"
                                            value={instructVal}
                                            onChange={(e) => setInstructDraft(e.target.value)}
                                            onBlur={() => {
                                              invokeAction('set_audio_params', { audio_instruct: instructDraft })
                                            }}
                                            placeholder={tr('例如：情绪饱满、低沉有磁性', 'e.g., Cheerful, energetic tone')}
                                            className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs outline-none focus:border-[var(--accent)]"
                                          />
                                        )}
                                      </div>
                                    </>
                                  )}
                                  <div className="flex items-center justify-between gap-2 border-t border-[var(--border)] pt-2">
                                    <div className="grid grid-cols-4 gap-1 rounded-xl bg-[var(--bg-subtle)] p-1">
                                      {[1, 2, 3, 4].map((n) => (
                                        <button
                                          key={n}
                                          type="button"
                                          onClick={() => invokeAction('set_batch_count', { count: n })}
                                          className={`h-7 w-10 rounded-lg font-mono text-xs font-semibold cursor-pointer ${
                                            state.batch_count === n
                                              ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                                              : 'text-[var(--text-secondary)]'
                                          }`}
                                        >
                                          x{n}
                                        </button>
                                      ))}
                                    </div>
                                    <ToggleSwitch
                                      checked={state.randomize_seed}
                                      label={tr('随机种子', 'Random Seed')}
                                      onChange={(v) => invokeAction('set_randomize_seed', { value: v })}
                                    />
                                  </div>
                                </div>
                              )}
                            </>
                          )}

                          {(audioSubTab === 'music' || audioSubTab === 'sfx') && (
                            <div className="flex flex-col gap-2.5">
                              {audioSubTab === 'sfx' && (
                                <div className="grid grid-cols-2 gap-1.5 rounded-xl bg-[var(--bg-subtle)] p-1">
                                  <button
                                    type="button"
                                    onClick={() => invokeAction('set_task_mode', { mode_id: 't2a' })}
                                    className={`flex h-8 items-center justify-center rounded-lg text-xs font-semibold cursor-pointer ${
                                      !isSfxVideoMode
                                        ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                                        : 'text-[var(--text-secondary)]'
                                    }`}
                                  >
                                    {tr('文字生成音效', 'Text-to-SFX')}
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => invokeAction('set_task_mode', { mode_id: 'v2a' })}
                                    className={`flex h-8 items-center justify-center rounded-lg text-xs font-semibold cursor-pointer ${
                                      isSfxVideoMode
                                        ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                                        : 'text-[var(--text-secondary)]'
                                    }`}
                                  >
                                    {tr('视频画面配音', 'Video-to-SFX')}
                                  </button>
                                </div>
                              )}

                              <div>
                                <div className="mb-1 text-[11px] font-medium text-[var(--text-muted)]">
                                  {tr('生成模型', 'Model')}
                                </div>
                                <Select
                                  value={activeAudioModel?.id || ''}
                                  onChange={(val) => invokeAction('select_studio_model', { model_id: val })}
                                  options={activeAudioSubModels.map((m) => ({
                                    value: m.id,
                                    label: state.loaded_model_ids.includes(m.id)
                                      ? `${m.name} · ${tr('GPU 就绪', 'GPU Ready')}`
                                      : m.name,
                                  }))}
                                />
                              </div>

                              <div className="flex flex-col gap-1.5">
                                <div className="flex items-center justify-between text-xs">
                                  <span className="font-medium text-[var(--text-secondary)]">
                                    {tr('音频时长', 'Duration')}
                                  </span>
                                  <span className="font-mono font-semibold text-[var(--accent)]">
                                    {Math.round(effectiveAudioDuration)}s
                                  </span>
                                </div>
                                <div className="grid grid-cols-5 gap-1">
                                  {(audioSubTab === 'music' ? MUSIC_DURATIONS : SFX_DURATIONS).map((sec) => {
                                    const active = Math.round(effectiveAudioDuration) === sec
                                    return (
                                      <button
                                        key={sec}
                                        type="button"
                                        onClick={() =>
                                          invokeAction('set_audio_params', { audio_duration: sec })
                                        }
                                        className={`h-7 rounded-lg text-[11px] font-medium cursor-pointer ${
                                          active
                                            ? 'bg-[var(--accent)] text-white'
                                            : 'border border-[var(--border)] bg-[var(--bg-input)] text-[var(--text-secondary)]'
                                        }`}
                                      >
                                        {sec}s
                                      </button>
                                    )
                                  })}
                                </div>
                              </div>

                              <div className="flex items-center justify-between gap-2 border-t border-[var(--border)] pt-2.5">
                                <div className="grid grid-cols-4 gap-1 rounded-xl bg-[var(--bg-subtle)] p-1">
                                  {[1, 2, 3, 4].map((n) => (
                                    <button
                                      key={n}
                                      type="button"
                                      onClick={() => invokeAction('set_batch_count', { count: n })}
                                      className={`h-7 w-10 rounded-lg font-mono text-xs font-semibold cursor-pointer ${
                                        state.batch_count === n
                                          ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                                          : 'text-[var(--text-secondary)]'
                                      }`}
                                    >
                                      x{n}
                                    </button>
                                  ))}
                                </div>
                                <button
                                  type="button"
                                  onClick={() => setShowAdvancedParams((v) => !v)}
                                  className="inline-flex items-center gap-1 text-[11.5px] font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                                >
                                  <span>{showAdvancedParams ? '▾' : '▸'}</span>
                                  <span>{tr('高级参数', 'Advanced')}</span>
                                </button>
                              </div>

                              {showAdvancedParams && (
                                <div className="flex flex-col gap-2.5 border-t border-[var(--border)] pt-2.5">
                                  <div className="flex items-center justify-between gap-2">
                                    <span className="text-xs font-medium text-[var(--text-secondary)]">
                                      {tr('生成步数', 'Steps')}
                                    </span>
                                    <Stepper
                                      value={state.inference_steps}
                                      min={4}
                                      max={60}
                                      step={1}
                                      widthClass="w-14"
                                      onChange={(v) => invokeAction('set_steps', { steps: v })}
                                    />
                                  </div>
                                  <ToggleSwitch
                                    checked={state.randomize_seed}
                                    label={tr('随机种子', 'Random Seed')}
                                    onChange={(v) => invokeAction('set_randomize_seed', { value: v })}
                                  />
                                </div>
                              )}
                            </div>
                          )}
                        </>
                      ) : (
                        <>

                      {/* 2. Mode Switch (Frames vs Ingredients / Image Modes) */}
                      {activeSpec && activeSpec.modes.length > 0 && (
                        <div className="grid grid-cols-2 gap-1.5 rounded-xl bg-[var(--bg-subtle)] p-1">
                          {activeSpec.modes.map((mode) => {
                            const active = state.task_mode_id === mode.id
                            return (
                              <button
                                key={mode.id}
                                type="button"
                                title={mode.subtitle}
                                onClick={async () => {
                                  if (mode.id === 'ref2va' && isRef2vaLoaded && activeSpec?.id !== 'minimax_h3_ref2va') {
                                    await invokeAction('select_studio_model', { model_id: 'minimax_h3_ref2va' })
                                    return
                                  }
                                  if (mode.id === 'fl2va' && state.loaded_model_ids.includes('minimax_h3') && activeSpec?.id !== 'minimax_h3') {
                                    await invokeAction('select_studio_model', { model_id: 'minimax_h3' })
                                  }
                                  await invokeAction('set_task_mode', { mode_id: mode.id })
                                }}
                                className={`flex h-8 items-center justify-center gap-1.5 rounded-lg px-2 text-xs font-semibold cursor-pointer ${
                                  active
                                    ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                                    : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                                }`}
                              >
                                {mode.id === 'fl2va' && <Frame className="h-3.5 w-3.5" />}
                                {mode.id === 'ref2va' && <Puzzle className="h-3.5 w-3.5" />}
                                <span>{mode.title}</span>
                              </button>
                            )
                          })}
                        </div>
                      )}

                      {/* 3. Aspect Ratio & Quality Selector */}
                      {isImage ? (
                        <div>
                          <div className="mb-1.5 text-[11px] font-medium text-[var(--text-muted)]">
                            {tr('图像分辨率', 'Image Resolution')}
                          </div>
                          <Select
                            value={state.selected_image_res_id}
                            onChange={(val) => invokeAction('set_image_res', { res_id: val })}
                            options={state.image_resolutions.map((r) => ({
                              value: r.id,
                              label: r.label,
                            }))}
                          />
                        </div>
                      ) : (
                        <div className="flex flex-col gap-2">
                          <div className="flex items-center justify-between text-[11px]">
                            <span className="font-medium text-[var(--text-muted)]">
                              {tr('画面比例', 'Aspect Ratio')}
                            </span>
                            {activeVideoRes && (
                              <span className="font-mono text-[10.5px] text-[var(--text-muted)]">
                                {activeVideoRes.width} × {activeVideoRes.height}
                              </span>
                            )}
                          </div>
                          <div className="grid grid-cols-3 gap-1.5 rounded-xl bg-[var(--bg-subtle)] p-1">
                            {(
                              [
                                { id: '16:9' as VideoAspect, icon: <RectangleHorizontal className="h-3.5 w-3.5" />, label: '16:9' },
                                { id: '9:16' as VideoAspect, icon: <RectangleVertical className="h-3.5 w-3.5" />, label: '9:16' },
                                { id: '1:1' as VideoAspect, icon: <Square className="h-3 w-3" />, label: '1:1' },
                              ] as const
                            ).map((opt) => (
                              <button
                                key={opt.id}
                                type="button"
                                onClick={() => selectVideoAspectQuality(opt.id, currentQuality)}
                                className={`flex h-8 items-center justify-center gap-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                                  currentAspect === opt.id
                                    ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                                    : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                                }`}
                              >
                                {opt.icon}
                                <span>{opt.label}</span>
                              </button>
                            ))}
                          </div>

                          <div className="grid grid-cols-3 gap-1.5 rounded-xl bg-[var(--bg-subtle)] p-1">
                            {(
                              [
                                { id: '480p' as VideoQuality, label: '480P' },
                                { id: '720p' as VideoQuality, label: '720P' },
                                { id: '1080p' as VideoQuality, label: '1080P', tip: true },
                              ] as const
                            ).map((q) => (
                              <button
                                key={q.id}
                                type="button"
                                title={
                                  'tip' in q && q.tip
                                    ? tr(
                                        '超高清分辨率，耗时与显存占用较高（建议短时长）',
                                        'Full HD resolution; higher VRAM & generation time',
                                      )
                                    : undefined
                                }
                                onClick={() => selectVideoAspectQuality(currentAspect, q.id)}
                                className={`flex h-8 items-center justify-center gap-1 rounded-lg font-mono text-xs font-semibold cursor-pointer ${
                                  currentQuality === q.id
                                    ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                                    : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                                }`}
                              >
                                <span>{q.label}</span>
                                {'tip' in q && q.tip && <Info className="h-3 w-3 opacity-70" />}
                              </button>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* 4. Model Picker (Video or Image only) */}
                      <div>
                        <div className="mb-1.5 text-[11px] font-medium text-[var(--text-muted)]">
                          {tr('生成模型', 'Model')}
                        </div>
                        <Select
                          value={activeSpec?.id || ''}
                          onChange={(val) => invokeAction('select_studio_model', { model_id: val })}
                          options={(isImage ? imageModels : videoModels).map((m) => {
                            const loaded = state.loaded_model_ids.includes(m.id)
                            return {
                              value: m.id,
                              label: loaded ? `${m.name} · ${tr('GPU 就绪', 'GPU Ready')}` : m.name,
                            }
                          })}
                        />
                      </div>

                      {/* 5. Duration / Denoising */}
                      {isVideo ? (
                        <div className="flex flex-col gap-1.5">
                          <div className="flex items-center justify-between text-xs">
                            <span className="font-medium text-[var(--text-secondary)]">
                              {tr('视频时长', 'Duration')}
                            </span>
                            <span className="font-mono font-semibold text-[var(--accent)]">
                              {state.num_frames}f · {durationSecLabel}
                            </span>
                          </div>
                          <div className="grid grid-cols-6 gap-1">
                            {VIDEO_DURATIONS.map((d) => {
                              const active = Math.abs(state.num_frames - d.frames) <= 8
                              return (
                                <button
                                  key={d.label}
                                  type="button"
                                  onClick={() => invokeAction('set_num_frames', { frames: d.frames })}
                                  className={`h-7 rounded-lg text-[11px] font-medium cursor-pointer ${
                                    active
                                      ? 'bg-[var(--accent)] text-white'
                                      : 'border border-[var(--border)] bg-[var(--bg-input)] text-[var(--text-secondary)]'
                                  }`}
                                >
                                  {d.label}
                                </button>
                              )
                            })}
                          </div>
                        </div>
                      ) : state.task_mode_id === 'i2i_edit' ? (
                        <div className="flex flex-col gap-1">
                          <div className="flex items-center justify-between text-xs">
                            <span className="font-medium text-[var(--text-secondary)]">
                              {tr('重绘强度', 'Denoising')}
                            </span>
                            <span className="font-mono font-semibold text-[var(--accent)]">
                              {state.denoising_strength.toFixed(2)}
                            </span>
                          </div>
                          <input
                            type="range"
                            min={0.1}
                            max={1.0}
                            step={0.05}
                            value={state.denoising_strength}
                            onChange={(e) =>
                              invokeAction('set_denoising', { value: Number(e.target.value) })
                            }
                          />
                        </div>
                      ) : null}

                      {/* 6. Generation Quality (Presets + Direct Manual Stepper) */}
                      {activeSpec?.id === 'minimax_h3_image' ? (
                        <div className="flex items-center justify-between gap-2 text-xs">
                          <span className="font-medium text-[var(--text-secondary)]">
                            {tr('生成质量', 'Quality')}
                          </span>
                          <span className="rounded-lg bg-[var(--bg-subtle)] px-2.5 py-1 text-[11px] font-medium text-[var(--text-muted)]">
                            {tr('极速 6 步', 'Fast 6 steps')}
                          </span>
                        </div>
                      ) : (
                        <div className="flex flex-col gap-1.5">
                          <span className="text-xs font-medium text-[var(--text-secondary)]">
                            {tr('生成质量', 'Quality')}
                          </span>
                          <div className="grid grid-cols-3 gap-1.5 rounded-xl bg-[var(--bg-subtle)] p-1">
                            {qualityPresets.map((q) => {
                              const active = state.inference_steps === q.steps
                              return (
                                <button
                                  key={q.label}
                                  type="button"
                                  onClick={() => invokeAction('set_steps', { steps: q.steps })}
                                  className={`h-7 rounded-lg text-[11px] font-semibold cursor-pointer ${
                                    active
                                      ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                                      : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                                  }`}
                                >
                                  {q.label}
                                </button>
                              )
                            })}
                          </div>
                        </div>
                      )}

                      {/* 7. Batch Count & Collapsible Advanced Params */}
                      <div className="flex items-center justify-between gap-2 border-t border-[var(--border)] pt-2.5">
                        <div className="grid grid-cols-4 gap-1 rounded-xl bg-[var(--bg-subtle)] p-1">
                          {[1, 2, 3, 4].map((n) => (
                            <button
                              key={n}
                              type="button"
                              onClick={() => invokeAction('set_batch_count', { count: n })}
                              className={`h-7 w-10 rounded-lg font-mono text-xs font-semibold cursor-pointer ${
                                state.batch_count === n
                                  ? 'bg-[var(--bg-card)] text-[var(--accent)] shadow-xs'
                                  : 'text-[var(--text-secondary)]'
                              }`}
                            >
                              x{n}
                            </button>
                          ))}
                        </div>
                        <button
                          type="button"
                          onClick={() => setShowAdvancedParams((v) => !v)}
                          className="inline-flex items-center gap-1 text-[11.5px] font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
                        >
                          <span>{showAdvancedParams ? '▾' : '▸'}</span>
                          <span>{tr('高级参数', 'Advanced')}</span>
                        </button>
                      </div>

                      {showAdvancedParams && (
                        <div className="flex flex-col gap-2.5 border-t border-[var(--border)] pt-2.5">
                          {activeSpec?.id !== 'minimax_h3_image' && (
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-xs font-medium text-[var(--text-secondary)]">
                                {tr('生成步数', 'Steps')}
                              </span>
                              <Stepper
                                value={state.inference_steps}
                                min={4}
                                max={60}
                                step={1}
                                widthClass="w-14"
                                onChange={(v) => invokeAction('set_steps', { steps: v })}
                              />
                            </div>
                          )}
                          <ToggleSwitch
                            checked={state.randomize_seed}
                            label={tr('随机种子', 'Random Seed')}
                            onChange={(v) => invokeAction('set_randomize_seed', { value: v })}
                          />
                        </div>
                      )}
                        </>
                      )}
                    </div>
                  </div>
                )}

                {/* Audio Clone Reference Clip Bar */}
                {isAudioCloneMode && (
                  <div className="mb-2 flex flex-wrap items-center gap-2">
                    {audioRefItem ? (
                      <>
                        <div className="inline-flex h-9 max-w-full items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)] pl-2.5 pr-1.5 text-[11px]">
                          <Music className="h-3.5 w-3.5 shrink-0 text-[var(--accent)]" />
                          <span className="max-w-[180px] truncate font-medium text-[var(--text-primary)]">
                            {audioRefItem.filename}
                          </span>
                          <audio src={audioRefItem.url} controls className="h-6 w-40" />
                          <button
                            type="button"
                            onClick={() => setAudioRefPath(null)}
                            className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-[var(--text-muted)] hover:bg-[var(--danger)] hover:text-white cursor-pointer"
                          >
                            <X className="h-2.5 w-2.5" />
                          </button>
                        </div>
                        <button
                          type="button"
                          onClick={() => {
                            setClonePickerDraftAudio({
                              path: audioRefItem.path,
                              filename: audioRefItem.filename,
                              url: audioRefItem.url,
                            })
                            setClonePickerOpen(true)
                          }}
                          className="inline-flex h-9 items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-2.5 text-[11px] font-medium text-[var(--accent)] hover:border-[var(--accent)] cursor-pointer"
                        >
                          <span>{tr('存为克隆音色', 'Save as Clone Voice')}</span>
                        </button>
                      </>
                    ) : activeCloneVoice ? (
                      <div className="inline-flex h-9 max-w-full items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)] pl-2.5 pr-1.5 text-[11px]">
                        <AudioLines className="h-3.5 w-3.5 shrink-0 text-[var(--accent)]" />
                        <span className="max-w-[180px] truncate font-semibold text-[var(--text-primary)]">
                          {activeCloneVoice.name}
                        </span>
                        {activeCloneVoice.audio_url && (
                          <audio src={activeCloneVoice.audio_url} controls className="h-6 w-40" />
                        )}
                        <button
                          type="button"
                          onClick={() => {
                            setClonePickerDraftAudio(null)
                            setClonePickerOpen(true)
                          }}
                          className="rounded-md px-1.5 py-0.5 text-[10.5px] font-medium text-[var(--accent)] hover:bg-[var(--bg-hover)] cursor-pointer"
                        >
                          {tr('切换', 'Switch')}
                        </button>
                        <button
                          type="button"
                          title={tr('取消使用此克隆音色', 'Clear clone voice')}
                          onClick={() => void invokeAction('select_clone_voice_preset', { preset_id: '' })}
                          className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-[var(--text-muted)] hover:bg-[var(--danger)] hover:text-white cursor-pointer"
                        >
                          <X className="h-2.5 w-2.5" />
                        </button>
                      </div>
                    ) : (
                      <div className="flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => {
                            setClonePickerDraftAudio(null)
                            setClonePickerOpen(true)
                          }}
                          className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-subtle)]/60 px-3 text-[11px] font-medium text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
                        >
                          <AudioLines className="h-3.5 w-3.5" />
                          <span>{tr('选择我的克隆音色', 'Pick Saved Clone Voice')}</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => openPickerForContext('audio_ref')}
                          className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-subtle)]/60 px-3 text-[11px] font-medium text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
                        >
                          <Plus className="h-3.5 w-3.5" />
                          <span>{tr('临时选参考音频', 'Pick Temp Audio')}</span>
                        </button>
                      </div>
                    )}
                  </div>
                )}

                {/* Gemini Free-Tier 429 Reset Countdown Banner */}
                {isUsingGeminiTts && rateLimitRemainingSec > 0 && (
                  <div className="mb-2 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)] px-3 py-1.5 text-[11px] text-[var(--text-secondary)]">
                    <div className="flex min-w-0 items-center gap-1.5">
                      <Clock className="h-3.5 w-3.5 shrink-0 text-[var(--warning)]" />
                      <span className="truncate">
                        {tr(
                          `免费额度已达上限，距重置还剩 ${formatCountdownHms(rateLimitRemainingSec)}（可绑定付费账单或切云端配音）`,
                          `Free quota limit reached · Resets in ${formatCountdownHms(rateLimitRemainingSec)} (enable billing or use Cloud TTS)`,
                        )}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        invokeAction('open_url', { url: 'https://aistudio.google.com/rate-limit' })
                      }
                      className="inline-flex shrink-0 items-center gap-0.5 font-medium text-[var(--accent)] hover:underline cursor-pointer"
                    >
                      <span>{tr('查看配额与账单', 'Quota & Billing')}</span>
                      <ExternalLink className="h-3 w-3" />
                    </button>
                  </div>
                )}

                {/* SFX Video Reference Bar */}
                {isSfxVideoMode && (
                  <div className="mb-2 flex flex-wrap items-center gap-2">
                    {sfxVideoRefItem ? (
                      <div className="inline-flex h-9 max-w-[260px] items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)] pl-1 pr-2 text-[11px]">
                        <div className="h-7 w-7 shrink-0 overflow-hidden rounded-lg bg-slate-900">
                          <video src={sfxVideoRefItem.url} muted preload="metadata" className="h-full w-full object-cover" />
                        </div>
                        <span className="truncate font-medium text-[var(--text-primary)]">{sfxVideoRefItem.filename}</span>
                        <button
                          type="button"
                          onClick={() => setSfxVideoRefPath(null)}
                          className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-[var(--text-muted)] hover:bg-[var(--danger)] hover:text-white cursor-pointer"
                        >
                          <X className="h-2.5 w-2.5" />
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => openPickerForContext('sfx_video_ref')}
                        className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-subtle)]/60 px-3 text-[11px] font-medium text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
                      >
                        <Plus className="h-3.5 w-3.5" />
                        <span>{tr('从媒体库选择需要配音的视频', 'Pick a video to add SFX')}</span>
                      </button>
                    )}
                  </div>
                )}

                {/* Frame / Reference Slots (Frames mode or Image Edit) */}
                {showFrameSlots && (
                  <div className="mb-2 flex flex-wrap items-center gap-2">
                    <CompactFrameSlot
                      label={isVideo ? tr('首帧(选)', 'Start') : tr('参考图 1', 'Ref 1')}
                      imageDataUrl={img1B64}
                      pickLocalTip={tr('从本地电脑选择图片', 'Pick local file')}
                      onOpenPicker={() => openPickerForContext(isVideo ? 'start_frame' : 'image_ref')}
                      onPickLocal={setImg1B64}
                      onClear={() => setImg1B64(null)}
                    />
                    {isVideo && (
                      <ArrowLeftRight className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)]" />
                    )}
                    <CompactFrameSlot
                      label={isVideo ? tr('尾帧(选)', 'End') : tr('参考图 2', 'Ref 2')}
                      imageDataUrl={img2B64}
                      pickLocalTip={tr('从本地电脑选择图片', 'Pick local file')}
                      onOpenPicker={() => openPickerForContext(isVideo ? 'end_frame' : 'image_ref')}
                      onPickLocal={setImg2B64}
                      onClear={() => setImg2B64(null)}
                    />
                    {suggestedVideoRes && (
                      <button
                        type="button"
                        onClick={() => invokeAction('set_video_res', { res_id: suggestedVideoRes.id })}
                        className="inline-flex h-8 items-center gap-1.5 rounded-xl border border-[var(--warning)]/40 bg-[var(--warning-soft)] px-2.5 text-[11px] font-semibold text-[var(--warning)] hover:opacity-90 cursor-pointer"
                      >
                        <span>
                          {suggestedVideoRes.height > suggestedVideoRes.width
                            ? tr('首帧为竖屏，点此切换 9:16 竖屏', 'Portrait frame: switch to 9:16')
                            : tr('首帧为横屏，点此切换 16:9 横屏', 'Landscape frame: switch to 16:9')}
                        </span>
                      </button>
                    )}
                  </div>
                )}

                {/* Selected Ingredients Strip (Video Ingredients Mode) */}
                {isIngredientsMode && (
                  <div className="mb-2 flex flex-wrap items-center gap-1.5">
                    {refAssets.map((asset) => (
                      <div
                        key={asset.path}
                        className="inline-flex h-9 max-w-[170px] items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--bg-subtle)] pl-1 pr-1.5 text-[11px]"
                      >
                        <div className="h-7 w-7 shrink-0 overflow-hidden rounded-lg bg-slate-900">
                          {asset.is_image ? (
                            <img src={asset.url} alt={asset.filename} className="h-full w-full object-cover" />
                          ) : (
                            <video src={asset.url} muted preload="metadata" className="h-full w-full object-cover" />
                          )}
                        </div>
                        <span className="truncate font-medium text-[var(--text-primary)]">{asset.filename}</span>
                        <button
                          type="button"
                          onClick={() => setRefAssetPaths((prev) => prev.filter((p) => p !== asset.path))}
                          className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-[var(--text-muted)] hover:bg-[var(--danger)] hover:text-white cursor-pointer"
                        >
                          <X className="h-2.5 w-2.5" />
                        </button>
                      </div>
                    ))}
                    <button
                      type="button"
                      onClick={() => openPickerForContext('ingredients')}
                      className="inline-flex h-9 items-center gap-1 rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-subtle)]/60 px-2.5 text-[11px] font-medium text-[var(--text-secondary)] hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
                    >
                      <Plus className="h-3.5 w-3.5" />
                      <span>
                        {refAssets.length === 0
                          ? tr('从素材库添加角色 / 场景 / 视频', 'Add Character / Scene / Video')
                          : tr('继续添加素材', 'Add More')}
                      </span>
                    </button>
                    {isRef2vaLoaded ? (
                      <Badge tone="success">{tr('Ref2VA 就绪', 'Ref2VA Ready')}</Badge>
                    ) : (
                      <button
                        type="button"
                        onClick={async () => {
                          await invokeAction('select_model', { model_id: 'minimax_h3_ref2va' })
                          await invokeAction('set_model_filter', { filter: 'image_video' })
                          await invokeAction('set_nav_page', { page: 'cloud_models' })
                        }}
                        className="text-[11px] font-semibold text-[var(--accent)] hover:underline cursor-pointer"
                      >
                        {tr('去加载 Ref2VA (多素材引擎) →', 'Load Ref2VA →')}
                      </button>
                    )}
                  </div>
                )}

                {/* Main Prompt Textarea with Left Flow '+' Asset Picker Button */}
                <div className="flex items-start gap-2">
                  {(!isAudio || isAudioCloneMode || isSfxVideoMode) && (
                    <button
                      type="button"
                      title={
                        isAudioCloneMode
                          ? tr('选择参考音频', 'Pick Reference Audio')
                          : isSfxVideoMode
                            ? tr('选择参考视频', 'Pick Reference Video')
                            : tr('从素材库添加图片或视频', 'Add from Asset Library')
                      }
                      onClick={() => {
                        if (pickerOpen) {
                          setPickerOpen(false)
                          return
                        }
                        if (isAudioCloneMode) {
                          openPickerForContext('audio_ref')
                        } else if (isSfxVideoMode) {
                          openPickerForContext('sfx_video_ref')
                        } else if (isIngredientsMode) {
                          openPickerForContext('ingredients')
                        } else if (isVideo) {
                          openPickerForContext('start_frame')
                        } else {
                          if (state.task_mode_id !== 'i2i_edit') {
                            invokeAction('set_task_mode', { mode_id: 'i2i_edit' })
                          }
                          openPickerForContext('image_ref')
                        }
                      }}
                      className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border transition-colors cursor-pointer ${
                        pickerOpen
                          ? 'border-[var(--accent)] bg-[var(--accent)] text-white'
                          : 'border-[var(--border-strong)] bg-[var(--bg-subtle)] text-[var(--text-primary)] hover:border-[var(--accent)] hover:text-[var(--accent)]'
                      }`}
                    >
                      {pickerOpen ? <X className="h-4 w-4" /> : <Plus className="h-4 w-4" />}
                    </button>
                  )}
                  <textarea
                    rows={2}
                    value={promptVal}
                    onChange={(e) => setPromptDraft(e.target.value)}
                    onBlur={() => {
                      invokeAction('set_prompts', { visual: promptDraft })
                    }}
                    onKeyDown={(e) => {
                      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && canGenerateHere) {
                        e.preventDefault()
                        handleGenerate()
                      }
                    }}
                    placeholder={
                      isAudio
                        ? audioSubTab === 'tts'
                          ? tr('输入需要合成语音的台词文案 (Ctrl+Enter 生成)', 'Enter speech script to synthesize (Ctrl+Enter)')
                          : audioSubTab === 'music'
                            ? tr('描述曲风、节奏、主奏乐器与情绪，如：轻快城市民谣、木吉他与温暖女声 (Ctrl+Enter)', 'Describe music genre, mood & instruments (Ctrl+Enter)')
                            : isSfxVideoMode
                              ? tr('补充希望强化的画面音效，如：海浪拍岸、木门吱呀声 (Ctrl+Enter)', 'Describe sound effects to match the video (Ctrl+Enter)')
                              : tr('描述您希望生成的环境音或拟音，如：夏夜微风吹过树叶与远处蝉鸣 (Ctrl+Enter)', 'Describe sound effects or ambience (Ctrl+Enter)')
                        : isIngredientsMode
                          ? tr(
                              '描述选中角色与场景的互动画面和声音 (Ctrl+Enter 生成)',
                              'Describe how your selected ingredients interact (Ctrl+Enter)',
                            )
                          : tr('您希望创作什么？(Ctrl+Enter 生成)', 'What do you want to create? (Ctrl+Enter)')
                    }
                    className="min-w-0 flex-1 resize-none bg-transparent text-xs leading-relaxed text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
                  />
                  <button
                    type="button"
                    title={tr('全屏展开编辑', 'Expand prompt editor')}
                    onClick={onExpandPrompt}
                    className="mt-0.5 rounded-lg p-1.5 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--accent)] cursor-pointer"
                  >
                    <Maximize2 className="h-3.5 w-3.5" />
                  </button>
                </div>

                {/* Optional Audio / BGM Row for Video */}
                {isVideo && audioRowOpen && (
                  <div className="mt-2 grid grid-cols-1 gap-2 border-t border-[var(--border)] pt-2 sm:grid-cols-2">
                    <input
                      type="text"
                      value={soundVal}
                      onChange={(e) => setSoundDraft(e.target.value)}
                      onBlur={() => {
                        invokeAction('set_prompts', { soundscape: soundDraft })
                      }}
                      placeholder={tr('环境音效提示词', 'Sound Effects Prompt')}
                      className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs outline-none focus:border-[var(--accent)]"
                    />
                    <input
                      type="text"
                      value={musicVal}
                      onChange={(e) => setMusicDraft(e.target.value)}
                      onBlur={() => {
                        invokeAction('set_prompts', { music: musicDraft })
                      }}
                      placeholder={tr('背景配乐风格提示词', 'Music Prompt')}
                      className="h-8 rounded-lg border border-[var(--border)] bg-[var(--bg-input)] px-2.5 text-xs outline-none focus:border-[var(--accent)]"
                    />
                  </div>
                )}

                {/* Optional Lyrics Row for Music */}
                {isAudio && audioSubTab === 'music' && lyricsRowOpen && (
                  <div className="mt-2 border-t border-[var(--border)] pt-2">
                    <textarea
                      rows={3}
                      value={lyricsVal}
                      onChange={(e) => setLyricsDraft(e.target.value)}
                      onBlur={() => {
                        invokeAction('set_audio_params', { audio_lyrics: lyricsDraft })
                      }}
                      placeholder={tr(
                        '填写歌词（支持 [Verse] / [Chorus] 结构标记），留空则生成纯音乐配乐',
                        'Optional lyrics (supports [Verse] / [Chorus]); leave blank for instrumental',
                      )}
                      className="w-full resize-none rounded-lg border border-[var(--border)] bg-[var(--bg-input)] p-2 text-xs outline-none focus:border-[var(--accent)]"
                    />
                  </div>
                )}

                {/* Bottom Controls Row: Audio Toggle | Flow Summary Pill + Send/Stop */}
                <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5">
                    {isVideo && (
                      <button
                        type="button"
                        onClick={() => setAudioRowOpen(!audioRowOpen)}
                        className={`inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-[11px] font-medium cursor-pointer ${
                          audioRowOpen || soundVal || musicVal
                            ? 'border-[var(--accent)]/40 bg-[var(--accent-soft)] text-[var(--accent)]'
                            : 'border-[var(--border)] bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:border-[var(--accent)]'
                        }`}
                      >
                        <Music className="h-3 w-3" />
                        {tr('音效与配乐', 'Audio')}
                      </button>
                    )}
                    {isAudio && audioSubTab === 'music' && (
                      <button
                        type="button"
                        onClick={() => setLyricsRowOpen(!lyricsRowOpen)}
                        className={`inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-[11px] font-medium cursor-pointer ${
                          lyricsRowOpen || lyricsVal
                            ? 'border-[var(--accent)]/40 bg-[var(--accent-soft)] text-[var(--accent)]'
                            : 'border-[var(--border)] bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:border-[var(--accent)]'
                        }`}
                      >
                        <Music className="h-3 w-3" />
                        {tr('歌词', 'Lyrics')}
                      </button>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    {isUsingGeminiTts && promptVal.trim().length > 0 && (
                      <span
                        title={tr(
                          `按约 ${geminiCostEstimate.estSeconds} 秒语音估算，实际费用按生成结果核算`,
                          `Estimated for ~${geminiCostEstimate.estSeconds}s speech; actual cost calculated after generation`,
                        )}
                        className="inline-flex rounded-full border border-[var(--border)] bg-[var(--bg-subtle)] px-2.5 py-0.5 text-[10.5px] font-medium text-[var(--text-secondary)]"
                      >
                        {tr(
                          `预估约 ${formatUsdCost(geminiCostEstimate.estUsd)}`,
                          `Est. ~${formatUsdCost(geminiCostEstimate.estUsd)}`,
                        )}
                      </span>
                    )}
                    <span className="hidden rounded-full bg-[var(--bg-subtle)] px-2.5 py-0.5 text-[10.5px] font-medium text-[var(--text-secondary)] sm:inline-flex">
                      {tr(`归档至：${activeProject.name}`, `Save to: ${activeProject.name}`)}
                    </span>
                    <button
                      ref={popoverBtnRef}
                      type="button"
                      onClick={() => setPopoverOpen(!popoverOpen)}
                      className={`inline-flex h-8 items-center gap-1.5 rounded-full border px-3 text-[11px] font-medium transition-colors cursor-pointer ${
                        popoverOpen
                          ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                          : 'border-[var(--border)] bg-[var(--bg-subtle)] text-[var(--text-primary)] hover:border-[var(--accent)]'
                      }`}
                    >
                      <SlidersHorizontal className="h-3 w-3 text-[var(--accent)]" />
                      <span>{summaryPillLabel}</span>
                      <ChevronDown className="h-3 w-3 text-[var(--text-muted)]" />
                    </button>

                    {state.is_generating ? (
                      <button
                        type="button"
                        title={tr('停止生成', 'Stop')}
                        onClick={() => invokeAction('cancel_generation')}
                        className="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--danger)] text-white shadow-sm hover:opacity-90 cursor-pointer"
                      >
                        <Square className="h-3.5 w-3.5 fill-current" />
                      </button>
                    ) : (
                      <button
                        type="button"
                        disabled={!canGenerateHere}
                        title={generateDisabledTip}
                        onClick={handleGenerate}
                        className="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--accent)] text-white shadow-sm transition-colors hover:bg-[var(--accent-hover)] disabled:opacity-40 cursor-pointer disabled:cursor-not-allowed"
                      >
                        <ArrowRight className="h-4 w-4" />
                      </button>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </>
        )}
      </div>

      {/* ── FLOW 2-COLUMN CLONE VOICE PICKER MODAL ── */}
      <CloneVoicePickerModal
        open={clonePickerOpen}
        onClose={() => {
          setClonePickerOpen(false)
          setClonePickerDraftAudio(null)
        }}
        presets={cloneVoicePresets}
        activePresetId={state.active_clone_voice_id || ''}
        mediaItems={state.local_media_items}
        initialDraftAudio={clonePickerDraftAudio}
        language={state.language}
        onApplied={() => {
          setAudioRefPath(null)
        }}
      />

      {/* ── FLOW 2-COLUMN GEMINI VOICE PICKER MODAL ── */}
      <GeminiVoicePickerModal
        open={voicePickerOpen}
        onClose={() => setVoicePickerOpen(false)}
        voices={geminiVoices}
        customVoices={geminiCustomVoices}
        models={state.gemini_tts_models || []}
        selectedModelId={state.audio_gemini_model || 'gemini-3.8-flash-tts'}
        onChangeModel={(mid) => void invokeAction('set_audio_params', { audio_gemini_model: mid })}
        selectedBaseVoice={state.audio_gemini_voice || 'Kore'}
        selectedCustomVoiceId={state.active_gemini_custom_voice_id || ''}
        initialStyleInstruct={instructVal}
        apiKeyConfigured={Boolean(state.ai_studio_key_configured)}
        language={state.language}
        onOpenSettings={onOpenSettings}
        onApply={({ baseVoice, styleInstruct, customVoiceId }) => {
          setInstructDraft(styleInstruct)
          void invokeAction('set_audio_params', {
            audio_gemini_voice: baseVoice,
            audio_instruct: styleInstruct,
            active_gemini_custom_voice_id: customVoiceId,
          })
        }}
      />

      {/* ── FLOW 3-COLUMN ASSET PICKER MODAL ── */}
      <AssetPickerModal
        open={pickerOpen}
        onClose={() => setPickerOpen(false)}
        items={state.local_media_items}
        collections={collections}
        activeProjectId={activeProjectId}
        language={state.language}
        pickerContext={pickerContext}
        selectedPaths={
          isAudioCloneMode
            ? (audioRefPath ? [audioRefPath] : [])
            : isSfxVideoMode
              ? (sfxVideoRefPath ? [sfxVideoRefPath] : [])
              : refAssetPaths
        }
        onAddToPrompt={(item) => addItemToPromptOrSlot(item)}
        onRemoveFromPrompt={(path) => {
          if (isAudioCloneMode && audioRefPath === path) setAudioRefPath(null)
          else if (isSfxVideoMode && sfxVideoRefPath === path) setSfxVideoRefPath(null)
          else setRefAssetPaths((prev) => prev.filter((p) => p !== path))
        }}
        onPickFrame={(slot, item, capturedDataUrl) => loadImageItemToSlot(slot, item, capturedDataUrl)}
      />

      {/* ── MEDIA LIGHTBOX MODAL ── */}
      <dialog
        ref={lightboxDialogRef}
        {...({ closedby: 'any' } as Record<string, string>)}
        aria-labelledby={lightboxTitleId}
        onClose={closeLightbox}
        onPointerDown={(e) => {
          const dlg = lightboxDialogRef.current
          if (!dlg) return
          const r = dlg.getBoundingClientRect()
          lightboxPressedOutsideRef.current =
            e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom
        }}
        onPointerUp={(e) => {
          const dlg = lightboxDialogRef.current
          if (!dlg) return
          const r = dlg.getBoundingClientRect()
          const outside =
            e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom
          if (lightboxPressedOutsideRef.current && outside) {
            lightboxPressedOutsideRef.current = false
            closeLightbox()
            return
          }
          lightboxPressedOutsideRef.current = false
        }}
        className={
          lightboxMaximized
            ? 'm-auto h-[calc(100vh-2rem)] w-[calc(100vw-2rem)] max-w-none overflow-hidden rounded-2xl border-2 border-[var(--border-strong)] bg-[var(--bg-card)] p-0 text-[var(--text-primary)] shadow-2xl'
            : 'm-auto max-h-[88vh] w-[min(92vw,56rem)] max-w-none overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] p-0 text-[var(--text-primary)] shadow-2xl'
        }
      >
        {activeLightboxItem && (
          <div className={lightboxMaximized ? 'flex h-full min-h-0 flex-col' : 'flex max-h-[88vh] min-h-0 flex-col'}>
            <div className="flex min-h-12 shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--bg-card)] px-4 py-1.5">
              <div className="flex min-w-0 items-center gap-2">
                {!activeLightboxItem.is_image && (
                  <span className="inline-flex shrink-0 items-center gap-1 rounded-md bg-[var(--accent-soft)] px-1.5 py-0.5 text-[10.5px] font-semibold text-[var(--accent)]">
                    {activeLightboxItem.is_audio ? <Music className="h-3 w-3" /> : <Video className="h-3 w-3" />}
                    {activeLightboxItem.is_audio ? tr('音频播放', 'Audio Player') : tr('视频播放', 'Video Player')}
                  </span>
                )}
                <h1 id={lightboxTitleId} className="truncate text-xs font-bold text-[var(--text-primary)]">
                  {activeLightboxItem.filename}
                </h1>
                {activeLightboxItem.elapsed_seconds !== null && (
                  <Badge tone="neutral">{activeLightboxItem.elapsed_seconds.toFixed(1)}s</Badge>
                )}
              </div>
              <div className="flex shrink-0 flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => {
                    const target = activeLightboxItem
                    addItemToPromptOrSlot(target)
                    closeLightbox()
                  }}
                  className="inline-flex h-8 items-center gap-1 rounded-lg bg-[var(--accent)] px-2.5 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
                >
                  <Plus className="h-3.5 w-3.5" />
                  {isIngredientsMode ? tr('添加到提示', 'Add to Prompt') : tr('设为参考帧', 'Use in Prompt')}
                </button>
                <button
                  type="button"
                  onClick={() =>
                    invokeAction('update_media_meta', {
                      paths: [activeLightboxItem.path],
                      category: activeLightboxItem.category === 'character' ? 'none' : 'character',
                    })
                  }
                  className={`inline-flex h-8 items-center gap-1 rounded-lg border px-2 text-xs font-medium cursor-pointer ${
                    activeLightboxItem.category === 'character'
                      ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                      : 'border-[var(--border)] hover:border-[var(--accent)]'
                  }`}
                >
                  <UserRound className="h-3 w-3" />
                  {tr('角色', 'Char')}
                </button>
                <button
                  type="button"
                  onClick={() =>
                    invokeAction('update_media_meta', {
                      paths: [activeLightboxItem.path],
                      category: activeLightboxItem.category === 'scene' ? 'none' : 'scene',
                    })
                  }
                  className={`inline-flex h-8 items-center gap-1 rounded-lg border px-2 text-xs font-medium cursor-pointer ${
                    activeLightboxItem.category === 'scene'
                      ? 'border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]'
                      : 'border-[var(--border)] hover:border-[var(--accent)]'
                  }`}
                >
                  <Clapperboard className="h-3 w-3" />
                  {tr('场景', 'Scene')}
                </button>
                {!activeLightboxItem.is_image && !activeLightboxItem.is_audio && (
                  <button
                    type="button"
                    onClick={() => {
                      if (videoRef.current) {
                        videoRef.current.currentTime = 0
                        videoRef.current.play().catch(() => undefined)
                      }
                    }}
                    className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] px-2 text-xs font-medium hover:border-[var(--accent)] cursor-pointer"
                  >
                    <Play className="h-3 w-3" />
                    {tr('重播', 'Replay')}
                  </button>
                )}
                <button
                  type="button"
                  title={tr('打开当前文件所在目录', 'Open containing folder')}
                  onClick={() => invokeAction('reveal_file', { path: activeLightboxItem.path })}
                  className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] px-2 text-xs font-medium hover:border-[var(--accent)] cursor-pointer"
                >
                  <FolderOpen className="h-3.5 w-3.5" />
                  {tr('打开目录', 'Open Folder')}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    const target = activeLightboxItem
                    closeLightbox()
                    openRenameDialog(target)
                  }}
                  className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] px-2 text-xs font-medium hover:border-[var(--accent)] cursor-pointer"
                >
                  <Pencil className="h-3 w-3" />
                  {tr('重命名', 'Rename')}
                </button>
                <button
                  type="button"
                  title={tr('移入回收站', 'Move to Trash')}
                  aria-label={tr('移入回收站', 'Move to Trash')}
                  onClick={() => {
                    const target = activeLightboxItem
                    closeLightbox()
                    invokeAction('trash_local_media', { paths: [target.path] })
                  }}
                  className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--danger)]/35 bg-[var(--danger-soft)] px-2 text-xs font-medium text-[var(--danger)] hover:bg-[var(--danger)] hover:text-white cursor-pointer"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>

                <span className="mx-0.5 h-5 w-px bg-[var(--border)]" aria-hidden="true" />

                <button
                  type="button"
                  title={lightboxMaximized ? tr('还原窗口大小', 'Restore Size') : tr('最大化播放', 'Maximize Player')}
                  onClick={() => setLightboxMaximized((prev) => !prev)}
                  className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--bg-subtle)] px-2.5 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent)] cursor-pointer"
                >
                  {lightboxMaximized ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
                  <span>{lightboxMaximized ? tr('还原', 'Restore') : tr('最大化', 'Maximize')}</span>
                </button>
                <button
                  type="button"
                  aria-label={
                    activeLightboxItem.is_image || activeLightboxItem.is_audio
                      ? tr('关闭预览', 'Close Preview')
                      : tr('关闭视频', 'Close Video')
                  }
                  onClick={closeLightbox}
                  className="inline-flex h-8 items-center gap-1 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-subtle)] px-2.5 text-xs font-semibold text-[var(--text-primary)] hover:border-[var(--danger)] hover:bg-[var(--danger)] hover:text-white cursor-pointer"
                >
                  <X className="h-3.5 w-3.5" />
                  <span>
                    {activeLightboxItem.is_image || activeLightboxItem.is_audio
                      ? tr('关闭预览', 'Close')
                      : tr('关闭视频', 'Close Video')}
                  </span>
                </button>
              </div>
            </div>

            <div className="flex min-h-0 flex-1 items-center justify-center bg-slate-950 p-3">
              {activeLightboxItem.is_image ? (
                <img
                  src={activeLightboxItem.url}
                  alt={activeLightboxItem.filename}
                  onDoubleClick={() => setLightboxMaximized((prev) => !prev)}
                  className={lightboxMaximized ? 'h-full w-full max-h-full object-contain' : 'max-h-[74vh] max-w-full object-contain'}
                />
              ) : activeLightboxItem.is_audio ? (
                <div className="flex w-full max-w-lg flex-col items-center gap-5 rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] px-8 py-10 text-center shadow-xl">
                  <div className="flex h-20 w-20 items-center justify-center rounded-3xl bg-[var(--accent-soft)] text-[var(--accent)]">
                    <Music className="h-10 w-10" />
                  </div>
                  <div className="w-full truncate text-sm font-semibold text-[var(--text-primary)]">
                    {activeLightboxItem.filename}
                  </div>
                  <audio src={activeLightboxItem.url} controls autoPlay className="w-full" />
                </div>
              ) : (
                <video
                  ref={videoRef}
                  src={activeLightboxItem.url}
                  controls
                  controlsList="nofullscreen"
                  autoPlay
                  onDoubleClick={() => setLightboxMaximized((prev) => !prev)}
                  className={lightboxMaximized ? 'h-full w-full max-h-full object-contain' : 'max-h-[74vh] w-full object-contain'}
                />
              )}
            </div>
          </div>
        )}
      </dialog>

      {/* ── CREATE / RENAME COLLECTION MODAL ── */}
      {collectionDialog && (
        <div
          onClick={() => setCollectionDialog(null)}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-[2px]"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="flex w-full max-w-sm flex-col gap-3 rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] p-4 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-bold text-[var(--text-primary)]">
                {collectionDialog.mode === 'create'
                  ? tr('新建素材库', 'New Asset Collection')
                  : tr('重命名素材库', 'Rename Collection')}
              </span>
              <button
                type="button"
                onClick={() => setCollectionDialog(null)}
                className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <input
              type="text"
              autoFocus
              value={collectionDialog.name}
              onChange={(e) => setCollectionDialog({ ...collectionDialog, name: e.target.value, error: '' })}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault()
                  submitCollectionDialog()
                }
              }}
              placeholder={tr('例如：加菲猫短片、角色定妆照', 'e.g. Garfield & Husky Project')}
              className="h-9 rounded-xl border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
            />
            {collectionDialog.error && (
              <div className="text-xs text-[var(--danger)]">{collectionDialog.error}</div>
            )}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setCollectionDialog(null)}
                className="h-8 rounded-lg border border-[var(--border)] px-3 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
              >
                {tr('取消', 'Cancel')}
              </button>
              <button
                type="button"
                onClick={submitCollectionDialog}
                className="h-8 rounded-lg bg-[var(--accent)] px-4 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
              >
                {collectionDialog.mode === 'create' ? tr('创建', 'Create') : tr('保存', 'Save')}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── RENAME MEDIA MODAL ── */}
      {renameTarget && (
        <div
          onClick={() => setRenameTarget(null)}
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-[2px]"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="flex w-full max-w-md flex-col gap-3 rounded-2xl border border-[var(--border)] bg-[var(--bg-card)] p-4 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-bold text-[var(--text-primary)]">
                {tr('重命名作品文件', 'Rename Media File')}
              </span>
              <button
                type="button"
                onClick={() => setRenameTarget(null)}
                className="rounded-lg p-1 text-[var(--text-muted)] hover:bg-[var(--bg-hover)] cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <input
              type="text"
              autoFocus
              value={renameDraft}
              onChange={(e) => {
                setRenameDraft(e.target.value)
                if (renameError) setRenameError('')
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault()
                  submitRename()
                }
              }}
              placeholder={tr('输入新文件名（自动保留原扩展名）', 'Enter new filename')}
              className="h-9 rounded-xl border border-[var(--border)] bg-[var(--bg-input)] px-3 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
            />
            {renameError && <div className="text-xs text-[var(--danger)]">{renameError}</div>}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setRenameTarget(null)}
                className="h-8 rounded-lg border border-[var(--border)] px-3 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] cursor-pointer"
              >
                {tr('取消', 'Cancel')}
              </button>
              <button
                type="button"
                onClick={submitRename}
                className="h-8 rounded-lg bg-[var(--accent)] px-4 text-xs font-semibold text-white hover:bg-[var(--accent-hover)] cursor-pointer"
              >
                {tr('确认重命名', 'Save')}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
